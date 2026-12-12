"""Unit and live headless integration checks for SolidCraftWorker."""

from __future__ import annotations

import json
import math
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from workbench.cad_worker import (
    CadWorkerError,
    SolidCraftWorker,
    resolve_solidcraft_command,
    validate_program_json,
)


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


if __name__ == "__main__":
    unittest.main()
