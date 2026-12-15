"""Unit and live headless integration checks for SolidCraftWorker."""

from __future__ import annotations

import json
import math
import os
import struct
import subprocess
import tempfile
import unittest
from contextlib import closing
from itertools import product
from pathlib import Path
from unittest.mock import patch

from workbench.cad_worker import (
    CadWorkerError,
    SolidCraftWorker,
    resolve_solidcraft_command,
    validate_program_json,
)
from workbench.cad_worker.measurements import _material_intervals
from workbench.cad_worker.solidcraft import _parse_stl_triangles
from workbench.drafts import check_constraint
from workbench.mechanical import TEMPLATES
from workbench.projects import ProjectStore


def _live_worker() -> SolidCraftWorker | None:
    worker = SolidCraftWorker.from_env()
    try:
        worker.check_ready()
        return worker
    except CadWorkerError:
        return None


LIVE_WORKER = _live_worker()


class ValidationTests(unittest.TestCase):
    def test_valid_program_json_is_accepted(self) -> None:
        script = json.dumps({
            "commands": [
                {"command": "parameters.add", "params": {"name": "W", "expression": "20 mm"}},
                {"command": "solid.box", "params": {"length": "W", "width": 10, "height": 5}},
            ]
        })
        parsed = validate_program_json(script)
        self.assertEqual(len(parsed["commands"]), 2)

    def test_forbidden_commands_and_malformed_scripts_rejected(self) -> None:
        invalid_scripts = [
            "not json",
            json.dumps({"other": []}),
            json.dumps({"commands": []}),
            json.dumps({"commands": [{"command": "file.export", "params": {"path": "/etc/passwd"}}]}),
            json.dumps({"commands": [{"command": "system.exec", "params": {}}]}),
            json.dumps({"commands": [{"command": "app.quit", "params": {}}]}),
            json.dumps({"commands": [{"command": "solid.box", "args": {"width": 10}}]}),
            json.dumps({"commands": [{"command": "BAD-NAME!", "params": {}}]}),
        ]
        for script in invalid_scripts:
            with self.subTest(script=script[:60]), self.assertRaises(CadWorkerError):
                validate_program_json(script)

    def test_command_resolution_supports_explicit_env_and_rejects_missing(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            exe = Path(temp) / "solidcraft-cli"
            exe.write_text("#!/bin/sh\necho solidcraft-cli 0.57.0\n", encoding="utf-8")
            exe.chmod(0o755)
            self.assertEqual(resolve_solidcraft_command(str(exe)), [str(exe)])
        with self.assertRaises(CadWorkerError):
            resolve_solidcraft_command("/definitely/missing/solidcraft-cli")

    def test_worker_scrubs_provider_secrets_from_subprocess_env(self) -> None:
        captured: dict = {}

        def fake_run(*args, **kwargs):
            captured["env"] = kwargs["env"]
            captured["cwd"] = kwargs["cwd"]
            return type("Completed", (), {"returncode": 0, "stdout": "solidcraft-cli 0.57.0\n", "stderr": ""})()

        with (
            patch.dict(os.environ, {"OPENAI_API_KEY": "sk-test", "TYPESAFE_API_KEY": "ts-test", "PATH": os.environ.get("PATH", "")}),
            patch("workbench.cad_worker.solidcraft.resolve_solidcraft_command", return_value=["/usr/bin/solidcraft"]),
            patch("workbench.cad_worker.solidcraft.subprocess.run", side_effect=fake_run),
        ):
            self.assertEqual(SolidCraftWorker().check_ready(), "solidcraft-cli 0.57.0")
        self.assertNotIn("OPENAI_API_KEY", captured["env"])
        self.assertNotIn("TYPESAFE_API_KEY", captured["env"])
        self.assertNotEqual(Path(captured["cwd"]).resolve(), Path.cwd().resolve())

    def test_assembly_inspection_and_selection_without_cli(self):
        box = {"closed": True, "volume_mm3": 1, "bbox": {"min": [0, 0, 0], "max": [1, 1, 1]}}
        bodies = [dict(box, name="Base"), dict(box, name="Lid", volume_mm3=2,
                                              bbox={"min": [5, 0, 0], "max": [7, 1, 1]})]
        worker = SolidCraftWorker()
        worker._version = "test"
        calls = []

        def run(args, *, cwd):
            if args[0] == "eval":
                return subprocess.CompletedProcess(args, 0, json.dumps({"body_count": 2, "bodies": bodies}))
            x = 0
            if "--out" in args:
                output = Path(args[args.index("--out") + 1])
            else:
                command, = json.loads(Path(args[1]).read_text())["commands"]
                calls.append(command)
                output = cwd / command["params"]["path"]
                x = 5
            output.write_bytes(struct.pack("<80sI12fH", b"", 1, 0, 0, 1, x, 0, 0, 7, 0, 0, 6, 1, 1, 0))
            return subprocess.CompletedProcess(args, 0)

        with tempfile.TemporaryDirectory() as tmp, patch.object(worker, "_run_cli", side_effect=run):
            source, mesh = Path(tmp) / "model.sc", Path(tmp) / "part.stl"
            source.write_bytes(b"fixture")
            report = worker.inspect(source)
            self.assertEqual([b["name"] for b in report["bodies"]], ["Base", "Lid"])
            self.assertEqual(report["bodies"][1]["measurements"]["width_mm"], 2)
            self.assertEqual(report["measurements"]["bbox_mm"], [7, 1, 1])
            for selection in (None, "body:3", "body:0", "Lid", ""):
                with self.subTest(selection=selection), self.assertRaises(CadWorkerError):
                    worker.export_mesh(source, mesh, selection=selection)
                self.assertFalse(mesh.exists())
            selected = worker.export_mesh(source, mesh, selection="body:2")
            self.assertEqual(calls, [{"command": "file.export", "params": {"path": "selected.stl", "bodies": ["Lid"]}}])
            self.assertEqual(selected["measurements"]["volume_mm3"], 2)
            self.assertEqual(struct.unpack_from("<f", mesh.read_bytes(), 96)[0], 5)
            plate = worker.export_mesh(source, mesh, selection="plate")
            self.assertEqual(plate["measurements"]["solid_count"], 2)
            self.assertEqual(struct.unpack_from("<f", mesh.read_bytes(), 96)[0], 0)
            for invalid in ({"name": "Base"}, {"closed": False}, {"volume_mm3": math.nan},
                            {"bbox": {"min": [0, 0, 0], "max": [1, 1, math.inf]}}):
                with self.subTest(invalid=invalid), patch.dict(bodies[1], invalid), self.assertRaises(CadWorkerError):
                    worker.export_mesh(source, mesh, selection="body:1")

    def test_interactive_mesh_retains_detail_without_a_second_cli_run(self) -> None:
        count = 3300
        tri = struct.pack("<12fH", 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0)
        mesh = bytes(80) + struct.pack("<I", count) + tri * count
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            worker = SolidCraftWorker()
            with patch.object(worker, "_run_cli", side_effect=AssertionError):
                preview = worker._build_preview(root / "fixture.sc", mesh, [0]*3, [1]*3, root, interactive=True)
        self.assertEqual(len(preview["faces"]), count)
        self.assertNotIn("simplified", preview)

    def test_saved_preview_reuses_the_full_mesh_without_a_second_export(self) -> None:
        tri = struct.pack("<12fH", 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0)
        mesh = bytes(80) + struct.pack("<I", 11470) + tri * 11470
        worker = SolidCraftWorker()
        with tempfile.TemporaryDirectory() as temp, patch.object(worker, "_run_cli", side_effect=AssertionError):
            root = Path(temp)
            preview = worker._build_preview(root / "tray.sc", mesh, [0]*3, [1]*3, root)
        self.assertTrue(preview["simplified"])
        self.assertTrue(0 < len(preview["faces"]) <= 2500)

    def test_optional_export_timeout_uses_validated_mesh_only(self) -> None:
        tri = struct.pack("<12fH", 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0)
        mesh = bytes(80) + struct.pack("<I", 25001) + tri * 25001
        with (
            tempfile.TemporaryDirectory() as temp,
            patch("workbench.cad_worker.solidcraft.subprocess.run",
                  side_effect=subprocess.TimeoutExpired("solidcraft", 3)) as run,
        ):
            root = Path(temp)
            worker = SolidCraftWorker()
            with patch.object(worker, "_command", return_value=["solidcraft"]):
                preview = worker._build_preview(root / "tray.sc", mesh, [0]*3, [1]*3, root, interactive=True)
                self.assertTrue(preview["simplified"])
                self.assertTrue(preview["faces"])
                run.assert_called_once()
                self.assertEqual(run.call_args.kwargs["timeout"], 3)
                with self.assertRaisesRegex(CadWorkerError, "exceeded"):
                    worker._run_cli(["run", "program.json"], cwd=root)
                with self.assertRaises(ValueError):
                    worker._build_preview(root / "tray.sc", b"invalid", [0]*3, [1]*3, root)

    def test_dense_stl_triggers_coarse_fallback_without_render_budget_error(self) -> None:
        header = b"\x00" * 80
        facet_count = 120_001
        tri = struct.pack("<12fH", 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0)
        dense_stl = header + struct.pack("<I", facet_count) + tri * facet_count
        coarse_stl = header + struct.pack("<I", 1) + tri

        with tempfile.TemporaryDirectory() as temp:
            temp_dir = Path(temp)
            doc_path = temp_dir / "dense.sc"
            doc_path.write_text("{}", encoding="utf-8")
            seen_calls: list[tuple[list[str], str | None]] = []

            def fake_run(cmd, *, cwd=None, **kwargs):
                seen_calls.append((cmd, cwd))
                out_idx = cmd.index("--out") + 1
                Path(cmd[out_idx]).write_bytes(coarse_stl)
                return type("Completed", (), {"returncode": 0, "stdout": "", "stderr": ""})()

            with (
                patch("workbench.cad_worker.solidcraft.resolve_solidcraft_command", return_value=["/usr/bin/solidcraft"]),
                patch("workbench.cad_worker.solidcraft.subprocess.run", side_effect=fake_run),
            ):
                preview = SolidCraftWorker()._build_preview(doc_path, dense_stl, [0.0, 0.0, 0.0], [10.0, 10.0, 10.0], temp_dir)

            self.assertEqual(len(preview["faces"]), 1)
            self.assertEqual(len(seen_calls), 1)
            self.assertIn("--chord", seen_calls[0][0])
            self.assertEqual(Path(seen_calls[0][1]).resolve(), temp_dir.resolve())


@unittest.skipIf(LIVE_WORKER is None, "solidcraft-cli runtime is unavailable")
class LiveSolidCraftWorkerTests(unittest.TestCase):
    def test_save_and_reopen_mechanical_templates_at_two_sizes(self) -> None:
        assert LIVE_WORKER is not None
        for key, edits, sizes in [
            ("window-v1", dict(SpacingX=76, SpacingY=36, Margin=10, Thickness=8), ([80, 44, 6], [96, 56, 8])),
            ("flange-v1", dict(Spacing=58, Hub=34, Bore=16), ([60, 60, 15], [72, 72, 15])),
            ("tray-v1", dict(SpacingX=84, SpacingY=46, Floor=3, Wall=4), ([84, 52, 20], [102, 64, 20])),
        ]:
            with self.subTest(key=key), tempfile.TemporaryDirectory() as temp:
                spec = TEMPLATES[key]
                defaults = {name: default for name, (_, default) in spec["inputs"].items()}
                with closing(ProjectStore(Path(temp), worker=LIVE_WORKER)) as store:
                    pid = store.create()["id"]
                    parent = None
                    for i, changes in enumerate(({}, edits)):
                        design = dict(version=1, name=spec["name"], template=key, features=spec["features"],
                                      variables={**defaults, **changes})
                        run = store.start_run(pid, key, parent, str(i), manual=design, expected_head=parent, wait=True)
                        self.assertEqual(run["state"], "ready", run["message"])
                        parent = run["revision_id"]
                with closing(ProjectStore(Path(temp), worker=LIVE_WORKER)) as store:
                    original, resized = store.get(pid)["revisions"]
                    self.assertEqual(resized["parent_id"], original["id"])
                    for revision, expected in zip((original, resized), sizes):
                        rid = revision["id"]
                        self.assertTrue(store.model_bytes(pid, rid))
                        self.assertTrue(store.step_bytes(pid, rid))
                        measured = revision["measurements"]
                        self.assertEqual(measured["bbox_mm"], expected)
                        self.assertTrue(measured["closed"])
                        self.assertEqual(measured["solid_count"], 1)
                        self.check_template_geometry(revision, _parse_stl_triangles(store.mesh_bytes(pid, rid)))

    def check_template_geometry(self, revision, triangles):
        def material(x, y, *expected):
            spans = _material_intervals(triangles, 2, [x, y, 0])
            self.assertEqual([round(z, 3) for pair in spans for z in pair], list(expected))

        design = revision["manual"]
        v, measured = design["variables"], revision["measurements"]
        w, h, d = measured["bbox_mm"]
        if design["template"] == "flange-v1":
            r, hub, bore = w/2, v["Hub"]/2, v["Bore"]/2
            volume = math.pi * (r*r*5 + hub*hub*10 - bore*bore*15 - 4*2.5**2*5)
            material(bore-0.2, 0)
            material(bore+0.2, 0, 0, 15)
            material(hub+0.2, 0, 0, 5)
            for p in (7-r, r-7):
                material(p, 2.3)
                material(p, 2.7, 0, 5)
                material(2.3, p)
                material(2.7, p, 0, 5)
            pair = (6, 7, w - 14)
        elif design["template"] == "window-v1":
            volume = (w*h - 28*16)*d - 4*math.pi*(2**2*d + (4**2 - 2**2)*2)
            material(13.8, 0)
            material(14.2, 0, 0, d)
            x, y = w/2-v["Margin"], h/2-v["Margin"]
            for a, b in product((-x, x), (-y, y)):
                material(a+1.8, b)
                material(a+2.2, b, 0, d-2)
                material(a+4.2, b, 0, d)
            pair = (4, 6, 2*x)
        else:
            wall, floor = v["Wall"], v["Floor"]
            shell = w*h*20 - (w-2*wall)*(h-2*wall)*(20-floor) - 14*wall*10
            volume = shell + 4*math.pi*(4**2 - 1.5**2)*6
            material(0, 0, 0, floor)
            material(0, (wall-h)/2, 0, 10)
            material(7.2, (wall-h)/2, 0, 20)
            for a, b in product((9-w/2, w/2-9), (9-h/2, h/2-9)):
                material(a+1.3, b, 0, floor)
                material(a+1.7, b, 0, floor+6)
                material(a+4.2, b, 0, floor)
            pair = (8, 10, w-18)
        self.assertAlmostEqual(measured["volume_mm3"], volume, delta=0.01)
        target = dict(kind="spacing", first=pair[0], second=pair[1], target_mm=pair[2])
        self.assertEqual(check_constraint(design, measured, target)["actual_mm"], pair[2])

    def test_build_edit_loft_step_roundtrip_and_failure_diagnostics(self) -> None:
        assert LIVE_WORKER is not None
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            plate_out = root / "plate"
            plate_script = {
                "commands": [
                    {"command": "parameters.add", "params": {"name": "L", "expression": "60 mm"}},
                    {"command": "parameters.add", "params": {"name": "W", "expression": "30 mm"}},
                    {"command": "parameters.add", "params": {"name": "T", "expression": "4 mm"}},
                    {"command": "parameters.add", "params": {"name": "D", "expression": "5 mm"}},
                    {"command": "parameters.add", "params": {"name": "S", "expression": "36 mm"}},
                    {"command": "sketch.create", "params": {"plane": "XY", "name": "PlateSketch"}},
                    {"command": "sketch.draw.dimensioned", "params": {
                        "command": "sketch.rectangle.center",
                        "params": {"center": [0, 0], "corner": [30, 15]},
                        "dimensions": {"width": "L", "height": "W"},
                    }},
                    {"command": "sketch.finish", "params": {}},
                    {"command": "solid.extrude", "params": {"distance": "T", "name": "Plate"}},
                    {"command": "solid.hole", "params": {"position": ["-S / 2", "0", "T"], "diameter": "D", "name": "HoleLeft"}},
                    {"command": "solid.hole", "params": {"position": ["S / 2", "0", "T"], "diameter": "D", "name": "HoleRight"}},
                ]
            }
            checks = [
                {"name": "plate length", "kind": "extent", "axis": "x", "feature_name": "",
                 "origin_mm": [0, 0, 0], "anchor_mm": 0, "target_mm": 60, "tolerance_mm": 0.05},
                {"name": "left bore", "kind": "void_span", "axis": "x", "feature_name": "",
                 "origin_mm": [-18, 0, 2], "anchor_mm": -18, "target_mm": 5, "tolerance_mm": 0.1},
            ]
            report = LIVE_WORKER.build(json.dumps(plate_script), None, plate_out, checks)
            expected_plate_volume = 60 * 30 * 4 - 2 * math.pi * (2.5 ** 2) * 4
            self.assertAlmostEqual(report["measurements"]["volume_mm3"], expected_plate_volume, places=2)
            self.assertTrue(all(item["passed"] for item in report["checks"]))
            self.assertTrue((plate_out / "model.sc").is_file())
            self.assertTrue((plate_out / "model.stl").is_file())
            self.assertTrue((plate_out / "model.step").is_file())

            # STEP round-trip inspection & mesh export
            step_report = LIVE_WORKER.inspect(plate_out / "model.step")
            self.assertAlmostEqual(step_report["measurements"]["volume_mm3"], expected_plate_volume, places=2)
            step_mesh = root / "from_step.stl"
            LIVE_WORKER.export_mesh(plate_out / "model.step", step_mesh)
            self.assertGreater(step_mesh.stat().st_size, 1000)

            # Parent edit preserving parameters
            plate_edit_out = root / "plate_edit"
            edit_script = {
                "commands": [
                    {"command": "parameters.change", "params": {"name": "T", "expression": "8 mm"}},
                ]
            }
            edited = LIVE_WORKER.build(json.dumps(edit_script), plate_out / "model.sc", plate_edit_out, [])
            self.assertEqual(edited["measurements"]["height_mm"], 8.0)

            # Loft + join + hole + fillet stress test with bounded preview (<= 2500 faces)
            loft_out = root / "loft"
            loft_script = {
                "commands": [
                    {"command": "sketch.create", "params": {"plane": "XY", "name": "Sec1"}},
                    {"command": "sketch.circle.center", "params": {"center": [0, 0], "radius": 18}},
                    {"command": "sketch.finish", "params": {}},
                    {"command": "sketch.create", "params": {"plane": "XY", "offset": 25, "name": "Sec2"}},
                    {"command": "sketch.circle.center", "params": {"center": [0, 0], "radius": 12}},
                    {"command": "sketch.finish", "params": {}},
                    {"command": "sketch.create", "params": {"plane": "XY", "offset": 50, "name": "Sec3"}},
                    {"command": "sketch.circle.center", "params": {"center": [0, 0], "radius": 20}},
                    {"command": "sketch.finish", "params": {}},
                    {"command": "solid.loft", "params": {"sections": [{"sketch": "Sec1"}, {"sketch": "Sec2"}, {"sketch": "Sec3"}], "name": "WaistLoft"}},
                    {"command": "solid.box", "params": {"length": 50, "width": 50, "height": 6, "center": [0, 0, 3], "operation": "join", "name": "BaseFlange"}},
                    {"command": "solid.hole", "params": {"position": [0, 0, 50], "diameter": 10, "name": "CenterBore"}},
                    {"command": "solid.fillet", "params": {"edges": [[16.2, 0, 6]], "radius": 1, "name": "JunctionFillet"}},
                ]
            }
            loft_report = LIVE_WORKER.build(json.dumps(loft_script), None, loft_out, [])
            self.assertEqual(loft_report["measurements"]["solid_count"], 1)
            self.assertLessEqual(len(loft_report["preview"]["faces"]), 2500)
            self.assertLessEqual(len(loft_report["preview"]["points"]), 7500)

            # Oversized fillet gives sanitized bounded error
            bad_out = root / "bad"
            bad_script = {
                "commands": [
                    {"command": "solid.box", "params": {"length": 40, "width": 20, "height": 4, "name": "Box"}},
                    {"command": "solid.fillet", "params": {"edges": [[20, 10, 2]], "radius": 100, "name": "BadFillet"}},
                ]
            }
            with self.assertRaisesRegex(CadWorkerError, "at step 2") as failure:
                LIVE_WORKER.build(json.dumps(bad_script), None, bad_out, [])
            self.assertEqual(failure.exception.command, "solid.fillet")
            self.assertTrue(failure.exception.error)

            # Multi-body unjoined model is rejected cleanly
            multi_out = root / "multi"
            multi_script = {
                "commands": [
                    {"command": "solid.box", "params": {"length": 10, "width": 10, "height": 10, "name": "Box1"}},
                    {"command": "solid.box", "params": {"length": 10, "width": 10, "height": 10, "center": [40, 0, 0], "name": "Box2"}},
                ]
            }
            with self.assertRaisesRegex(CadWorkerError, "Expected one final solid, found 2"):
                LIVE_WORKER.build(json.dumps(multi_script), None, multi_out, [])
            LIVE_WORKER.build(json.dumps(multi_script), None, multi_out, [], selection="plate")
            model, mesh = multi_out / "model.sc", multi_out / "selected.stl"
            report = LIVE_WORKER.inspect(model)
            self.assertEqual(len(report["bodies"]), 2)
            with self.assertRaises(CadWorkerError):
                LIVE_WORKER.export_mesh(model, mesh)
            self.assertFalse(mesh.exists())
            for selection, expected_min in (("body:2", 35), ("plate", 0)):
                LIVE_WORKER.export_mesh(model, mesh, selection=selection)
                vertices = [x[i] for x in struct.iter_unpack("<12fH", mesh.read_bytes()[84:]) for i in (3, 6, 9)]
                self.assertEqual((min(vertices), max(vertices)), (expected_min, 45))


if __name__ == "__main__":
    unittest.main()
