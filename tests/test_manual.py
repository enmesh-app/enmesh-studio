"""Deterministic CAD admission, geometry, persistence and failure recovery."""

import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from workbench.cad_worker.solidcraft import CadWorkerTimeout
from workbench.drafts import check_constraint, hole_centers
from workbench.manual import compile_design, inspect_features, FeatureError
from workbench.projects import ProjectRequestConflictError, ProjectStore


def example():
    base = dict(plane="XY", x=0, y=0, offset=0, depth="height", enabled=True)
    return {"version": 1, "name": "Test bracket", "variables": {"height": 6, "width": 44}, "features": [
        dict(base, shape="rectangle", width="width-4", height=30, operation="add"),
        dict(base, shape="circle", diameter=8, gap=0.15, operation="cut")]}


class DraftConstraintTests(unittest.TestCase):
    def test_spacing_uses_feature_numbers_and_resolved_coordinates(self):
        design = example()
        cut = design["features"][1]
        cut.update(plane="XZ", ref="F2", x=-5, y=2, offset="height")
        design["features"].extend([dict(cut, ref="F3", enabled=False),
                                   dict(cut, ref="F4", revolve="X"),
                                   dict(cut, ref="F5", operation="add"),
                                   dict(cut, ref="F6", x="F2.x+3", y="F2.y-4", offset=6)])
        self.assertEqual([hole["feature"] for hole in hole_centers(design)], [2, 6])
        target = dict(kind="spacing", first=2, second=6, target_mm=5)
        self.assertEqual(check_constraint(design, {}, target)["actual_mm"], 5)
        for second in (True, 0, 1, 2, 3, 4, 5, 6.0, 7, "6", None):
            with self.subTest(second=second), self.assertRaises(ValueError):
                check_constraint(design, {}, dict(target, second=second))
        for edit in (dict(plane="XY"), dict(offset=5), dict(x=-5, y=2)):
            with self.subTest(edit=edit), self.assertRaises(FeatureError):
                changed = copy.deepcopy(design)
                changed["features"][-1].update(edit)
                check_constraint(changed, {}, target)

    def test_overall_requires_one_bounded_axis_target_and_includes_the_tolerance_limit(self):
        target = dict(kind="overall", axis="Y", target_mm=80)
        measured = {"bbox_mm": [30, 80.001, 6]}
        self.assertEqual(check_constraint({}, measured, target)["actual_mm"], 80.001)
        for edit in (dict(axis="X"), dict(axis="y"), dict(axis="XY"), dict(kind="diameter"),
                     dict(actual_mm=80), dict(target_mm=79.999999), dict(target_mm=0),
                     dict(target_mm=1001), dict(target_mm=True), dict(target_mm=float("nan"))):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                check_constraint({}, measured, dict(target, **edit))


class LocalWorker:
    def __init__(self):
        self.calls = 0
        self.measurements = {"solid_count": 1, "closed": True, "volume_mm3": 6900}
        self.volumes = [7200, 6900]

    def build(self, program, parent, output, checks, *, inspect_results, interactive=False):
        self.calls += 1
        assert parent is None
        rows = []
        for volume in self.volumes:
            rows.extend([{}, {}, {}, {}, {"volume": volume, "bodies": [{}], "skipped": []}])
        inspect_results(rows)
        for suffix in ("sc", "step", "stl"):
            (output / f"model.{suffix}").write_bytes(program.encode() + suffix.encode())
        return {"measurements": self.measurements}


class ManualTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.worker = LocalWorker()
        self.store = ProjectStore(Path(directory.name), worker=self.worker)
        self.addCleanup(self.store.close)
        self.pid = self.store.create()["id"]

    def build(self, design, request="first", parent=None, head=None):
        return self.store.start_run(self.pid, "Local design", parent, request, wait=True,
                                    manual=design, expected_head=head)

    def test_parameters_and_fit_are_deterministic(self):
        design = example()
        program = compile_design(design)
        self.assertEqual(program, compile_design(json.loads(json.dumps(design))))
        commands = json.loads(program)["commands"]
        self.assertEqual(commands[1]["params"]["corner"], [20, 15])
        self.assertEqual(commands[3]["params"]["distance"], 6)
        self.assertEqual(commands[6]["params"]["radius"], 4.075)
        self.assertEqual(commands[8]["params"]["operation"], "cut")
        design["features"][1].update(gap=-0.1, plane="YZ", offset=-4)
        commands = json.loads(compile_design(design))["commands"]
        self.assertEqual(commands[6]["params"]["radius"], 3.95)
        self.assertEqual(commands[5]["params"]["offset"], -4)
        design["features"][1]["enabled"] = False
        self.assertEqual(len(json.loads(compile_design(design))["commands"]), 5)

    def test_polygon_is_closed_and_invalid_outlines_fail(self):
        design = example()
        f = design["features"][0]
        del f["width"], f["height"]
        f.update(shape="polygon", x=1, points=[[0, 0], ["width", 0], [10, 20]])
        step = json.loads(compile_design(design))["commands"][1]
        self.assertEqual(step["params"], {"points": [[1, 0], [45, 0], [11, 20]], "closed": True})
        for points in ([], [[0, 0], [1, 1], [2, 2]], [[0, 0], [0, 0], [5, 8]],
                       [[0, 0], [4, 4], [0, 4], [4, 0]], [[0, 0]] * 65):
            with self.subTest(points=points), self.assertRaises(ValueError):
                f["points"] = points
                compile_design(design)

    def test_rejects_commands_unbounded_input_and_invalid_references_before_admission(self):
        for change in ({"width": float("nan")}, {"x": 1001}, {"depth": False}, {"depth": -2},
                       {"width": "unknown"}, {"width": "width*height"}, {"shape": "file.export"},
                       {"operation": "cut"}, {"command": "shell.exec"}, {"enabled": False},
                       {"plane": []}, {"y": "width+9999"}):
            design = example()
            design["features"][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.build(design)
        design = example()
        design["features"] *= 17
        with self.assertRaises(ValueError):
            self.build(design)
        self.assertIsNone(self.store.latest_run(self.pid))
        self.assertEqual(self.worker.calls, 0)

    def test_local_build_never_calls_assistant_or_hosted_worker(self):
        design = example()
        with (patch.object(self.store, "_worker", None),
              patch.object(self.store.cad, "selected", side_effect=AssertionError),
              patch.object(self.store.cad, "worker", return_value=self.worker) as worker,
              patch.object(self.worker, "check_ready", create=True),
              patch("workbench.adviser.configure_status", side_effect=AssertionError),
              patch("workbench.adviser.run_design", side_effect=AssertionError)):
            result = self.build(design)
        self.assertEqual(worker.call_count, 2)
        self.assertTrue(all(call.args == ("local",) for call in worker.call_args_list))
        self.assertEqual(result["state"], "ready")
        self.assertEqual(self.build(design)["id"], result["id"])
        self.assertEqual(self.worker.calls, 1)
        rid = result["revision_id"]
        self.assertTrue(self.store.mesh_bytes(self.pid, rid).endswith(b"stl"))
        self.assertTrue(self.store.step_bytes(self.pid, rid).endswith(b"step"))
        self.assertEqual(self.store.list()[0]["preview"], design["name"])
        self.assertEqual(self.store.get(self.pid)["messages"], [])
        edited = copy.deepcopy(design)
        edited["variables"]["height"] = 8
        with self.assertRaises(ProjectRequestConflictError):
            self.build(edited)
        with self.assertRaises(ProjectRequestConflictError):
            self.build(edited, "stale")
        second = self.build(edited, "second", rid, rid)
        branch = self.build(design, "branch", rid, second["revision_id"])
        revisions = self.store.get(self.pid)["revisions"]
        self.assertEqual(self.worker.calls, 3)
        self.assertEqual(branch["state"], "ready")
        self.assertEqual([r["parent_id"] for r in revisions], [None, rid, rid])
        self.assertEqual([r["manual"] for r in revisions], [design, edited, design])

    def test_bad_solids_and_missed_cuts_preserve_the_previous_revision(self):
        first = self.build(example())["revision_id"]
        for field, value in (("closed", False), ("solid_count", 2), ("volume_mm3", 0), ("volume_mm3", float("nan"))):
            with self.subTest(field=field), patch.dict(self.worker.measurements, {field:value}):
                result = self.build(example(), field+str(self.worker.calls), first, first)
                self.assertEqual(result["state"], "failed")
        self.worker.volumes = [7200, 7200]
        missed = self.build(example(), "missed", first, first)
        self.assertEqual(missed["state"], "failed")
        self.assertIn("Cut 2", missed["message"])
        self.assertEqual(len(self.store.get(self.pid)["revisions"]), 1)
        self.assertTrue(self.store.model_bytes(self.pid, first))

    def test_build_timeout_preserves_revision_and_reports_timeout(self):
        first = self.build(example())["revision_id"]
        with patch.object(self.worker, "build", side_effect=CadWorkerTimeout("expired")):
            failed = self.build(example(), "again", first, first)
        self.assertEqual(failed["state"], "failed")
        self.assertIn("timed out", failed["message"])
        self.assertNotIn("closed part", failed["message"])
        self.assertEqual([r["id"] for r in self.store.get(self.pid)["revisions"]], [first])

    def test_probe_rejects_a_disconnected_feature(self):
        with self.assertRaises(FeatureError):
            inspect_features(example(), [{}]*4 + [{"volume": 3, "bodies": [{}, {}]}])

    def test_local_hardware_includes_only_positive_dimensions(self):
        path = Path(__file__).resolve().parents[1] / "workbench/static/hardware.json"
        rows = json.loads(path.read_text())
        self.assertEqual(len(rows), 81)
        self.assertTrue(all(name and min(x, y, z) > 0 for name, x, y, z in rows))


class MechanicalTests(unittest.TestCase):
    def test_edge_distance_and_shared_holes_survive_resize(self):
        design = example()
        base, hole = design['features']
        base.update(width="width")
        hole.update(ref="F4", x="margin-width/2", diameter="bolt")
        design["features"].append(dict(hole, ref="F7", x="-F4.x", y="F4.y", diameter="F4.diameter"))
        for width, bolt in [(44, 3), (82, 5)]:
            design['variables'].update(width=width, bolt=bolt, margin="(0.25 in + 2mm)*2 - 0.47cm")
            commands = json.loads(compile_design(design))['commands']
            for index, sign in [(6, -1), (11, 1)]:
                params = commands[index]['params']
                self.assertEqual(params['center'], [sign * (width/2 - 12), 0])
                self.assertEqual(params['radius'], (bolt + .15)/2)
        design['features'].reverse()
        design['features'][0]['operation'] = 'add'
        self.assertEqual(json.loads(compile_design(design))['commands'][1]['params']['center'], [29, 0])

    def test_cycles_missing_links_and_unsafe_arithmetic(self):
        d = example()
        d["features"][1].update(ref="F2")
        for value, error in [('height+width', 'cycle'), ('F9.x', 'Missing'), ('F2.depth', 'cycle'),
                             ('width/0', 'nonzero'), ('1/2mm', 'scalar'), ('3**4', 'Invalid'),
                             ('x'*129, 'Invalid'), ('2mm*2in', 'scalar'), ('1+'*27+'1','Invalid'),
                             ('__import__("os")','Invalid'), ('5e6', 'Invalid')]:
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, error):
                d["variables"]["height"] = value
                compile_design(d)
        d["variables"]["height"] = 6
        d["features"][0].update(ref="F1", x="F2.x")
        d["features"][1].update(enabled=False)
        with self.assertRaisesRegex(ValueError, 'suppressed'):
            compile_design(d)
        d["features"][1].update(ref="F1")
        with self.assertRaisesRegex(ValueError, 'Conflicting'):
            compile_design(d)

    def test_ops_and_counterbore_probe(self):
        d = example()
        base, hole = d['features']
        for edge in ("fillet", "chamfer"):
            base.update(edge=edge, corner="2 mm", wall=1)
            commands = json.loads(compile_design(d))["commands"]
            self.assertEqual([c['command'] for c in commands[4:6]], ['solid.'+edge, 'solid.shell'])
        base['corner'] = 25
        with self.assertRaisesRegex(ValueError, "corner"):
            compile_design(d)
        d = example()
        d['features'][1].update(seat=12, recess=2)
        rows = [{} for _ in range(15)]
        for i, volume in [(4, 7200), (9, 6900), (14, 6850)]:
            rows[i] = dict(volume=volume, bodies=[{}])
        inspect_features(d, rows)
        rows[-1]['volume'] = 6900
        with self.assertRaisesRegex(FeatureError, "removes no material"):
            inspect_features(d, rows)
        d['features'][1]['seat'] = 8
        with self.assertRaisesRegex(ValueError, 'counterbore'):
            compile_design(d)
        d['features'].pop()
        d['features'][0].update(revolve='y', x=25)
        self.assertEqual(json.loads(compile_design(d))['commands'][3]['command'], 'solid.revolve')

    def test_pattern_budget_counts_each_counterbore_before_build(self):
        d = example()
        base, hole = d["features"]
        hole.update(seat=12, recess=2)
        d["features"] = [base] + [dict(hole, x=n) for n in range(25)]
        self.assertEqual(len(json.loads(compile_design(d))["commands"]), 255)
        d["features"].append(dict(hole, x=26))
        with self.assertRaisesRegex(ValueError, "265 commands"):
            compile_design(d)
        d["features"][-1]["enabled"] = False
        self.assertEqual(len(json.loads(compile_design(d))["commands"]), 255)


class VariantTests(unittest.TestCase):
    def test_independent_variants_use_the_exact_original_and_reject_cross_project_sources(self):
        with tempfile.TemporaryDirectory() as directory:
            worker = LocalWorker()
            store = ProjectStore(Path(directory), worker=worker)
            self.addCleanup(store.close)
            pid = store.create()["id"]
            first = store.start_run(pid, "Plate", None, "original", wait=True, manual=example())
            original = first["revision_id"]
            model = store.model_bytes(pid, original)
            source = store.get(pid)["revisions"][0]
            design = example()
            design["features"].pop(0)
            design["base"] = {"project": pid, "revision": original, "sha256": source["source_sha256"]}
            other = store.create()["id"]
            with self.assertRaisesRegex(ValueError, "this project"):
                store.start_run(other, "Other", None, "bad", manual=design)
            with self.assertRaisesRegex(ValueError, "differs"):
                store.design_base(dict(design, base=dict(design["base"], sha256="a"*64)))
            def adapt(program, parent, output, checks, *, inspect_results, interactive):
                self.assertEqual(parent.read_bytes(), model)
                inspect_results([{"volume": 100, "bodies": [{}]}]+[{}]*4+[{"volume": 90, "bodies": [{}]}])
                for ext in ("sc", "stl", "step"):
                    (output / ("model."+ext)).write_bytes(program.encode())
                return {"measurements": worker.measurements}
            worker.build = adapt
            head = original
            for name, size in (("Wide", 12), ("Narrow", 8)):
                design.update(variant=name)
                design["features"][0].update(diameter=size, basis="measured")
                run = store.start_run(pid, name, original, name, wait=True, manual=design, expected_head=head)
                self.assertEqual(run["state"], "ready")
                head = run["revision_id"]
            _, wide, narrow = store.get(pid)["revisions"]
            self.assertEqual([r["parent_id"] for r in (wide, narrow)], [original, original])
            self.assertNotEqual(wide["source_sha256"], narrow["source_sha256"])
            self.assertEqual(wide["manual"]["variant"], "Wide")
            self.assertEqual(narrow["manual"]["features"][0]["diameter"], 8)
            self.assertEqual(store.model_bytes(pid, original), model)

    def test_assistant_branches_from_an_import_exclude_sibling_messages(self):
        import hashlib
        histories = []
        def design(**kwargs):
            histories.append(kwargs["history"])
            for ext in ("sc", "stl"):
                (kwargs["output"] / ("model." + ext)).write_bytes(b"derived")
            return dict(state="ready", message="Ready", program="{}",
                        program_sha256=hashlib.sha256(b"{}").hexdigest(), report={})

        def imported(program, source, output, checks):
            for ext in ("sc", "stl", "step"):
                (output / ("model." + ext)).write_bytes(b"original")
            return {"measurements": worker.measurements}

        with tempfile.TemporaryDirectory() as folder:
            worker = LocalWorker()
            worker.build = imported
            store = ProjectStore(Path(folder), worker=worker, design_fn=design)
            self.addCleanup(store.close)
            source = Path(folder) / "example.sc"
            source.write_bytes(b"original")
            project = store.import_solid(source, source.name)
            for msg in ("wide", "narrow"):
                result = store.start_run(project["id"], msg, project["revisions"][0]["id"], msg, wait=True)
                self.assertEqual(result["state"], "ready")
            self.assertEqual(histories, [[], []])
