"""Geometric checks using SolidCraftWorker and pure-Python STL ray probes."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from workbench.cad_worker import CadWorkerError, SolidCraftWorker
from workbench.cad_worker.measurements import check_dimensions
from workbench.visual_views import _triangles


def _live_worker() -> SolidCraftWorker | None:
    worker = SolidCraftWorker.from_env()
    try:
        worker.check_ready()
        return worker
    except CadWorkerError:
        return None


LIVE_WORKER = _live_worker()


class GeometricMeasurementTests(unittest.TestCase):
    @unittest.skipIf(LIVE_WORKER is None, "solidcraft-cli runtime is unavailable")
    def test_saved_cup_and_bore_witnesses(self) -> None:
        assert LIVE_WORKER is not None

        def check(name: str, kind: str, axis: str, origin: list[float], anchor: float, target: float, feature: str = "") -> dict:
            return dict(
                name=name, kind=kind, axis=axis, feature_name=feature,
                origin_mm=origin, anchor_mm=anchor, target_mm=target, tolerance_mm=0.1,
            )

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            cup_script = {
                "commands": [
                    {"command": "parameters.add", "params": {"name": "CupW", "expression": "20 mm"}},
                    {"command": "parameters.add", "params": {"name": "FloorT", "expression": "2 mm"}},
                    {"command": "sketch.create", "params": {"plane": "XY", "name": "OuterSketch"}},
                    {"command": "sketch.rectangle.center", "params": {"center": [10, 10], "corner": [20, 20]}},
                    {"command": "sketch.finish", "params": {}},
                    {"command": "solid.extrude", "params": {"distance": 10, "name": "Outer"}},
                    {"command": "sketch.create", "params": {"plane": "XY", "offset": 2, "name": "CavitySketch"}},
                    {"command": "sketch.rectangle.center", "params": {"center": [10, 10], "corner": [18, 18]}},
                    {"command": "sketch.finish", "params": {}},
                    {"command": "solid.extrude", "params": {"distance": 8, "operation": "cut", "name": "Cavity"}},
                ]
            }
            cup_out = root / "cup"
            cup_report = LIVE_WORKER.build(json.dumps(cup_script), None, cup_out, [
                check("outer width", "extent", "x", [0, 0, 0], 0, 20),
                check("floor", "material_span", "z", [10, 10, 1], 1, 2),
                check("left wall", "material_span", "x", [1, 10, 5], 1, 2),
                check("opening", "void_span", "x", [10, 10, 5], 10, 16),
                check("wrong face", "void_span", "x", [10, 1, 5], 10, 16),
                check("cup parameter", "feature_extent", "x", [0, 0, 0], 0, 20, feature="CupW"),
                check("unknown parameter", "feature_extent", "x", [0, 0, 0], 0, 20, feature="NoSuchFeature"),
            ])
            cup_checks = cup_report["checks"]
            self.assertEqual([item["passed"] for item in cup_checks],
                             [True, True, True, True, False, False, False])
            self.assertEqual(cup_checks[1]["witness"]["from_mm"], 0.0)
            self.assertEqual(cup_checks[3]["witness"]["material_intervals_mm"], [[0.0, 2.0], [18.0, 20.0]])
            self.assertIn("bounded void", cup_checks[4]["reason"])
            self.assertIn("unavailable", cup_checks[5]["reason"])
            self.assertEqual(cup_checks[0]["scope"], "final_solid")
            self.assertIn("unavailable", cup_checks[6]["reason"])

            bore_script = {
                "commands": [
                    {"command": "sketch.create", "params": {"plane": "XY", "name": "PlateSketch"}},
                    {"command": "sketch.rectangle.center", "params": {"center": [10, 10], "corner": [20, 20]}},
                    {"command": "sketch.finish", "params": {}},
                    {"command": "solid.extrude", "params": {"distance": 5, "name": "Plate"}},
                    {"command": "solid.hole", "params": {"position": [10, 10, 5], "diameter": 6, "name": "CenterBore"}},
                ]
            }
            bore_out = root / "bore"
            bore_report = LIVE_WORKER.build(json.dumps(bore_script), None, bore_out, [
                check("bore diameter", "void_span", "x", [10, 10, 2.5], 10, 6),
                check("unrelated face", "void_span", "x", [10, 2, 2.5], 10, 6),
            ])
            bore_checks = bore_report["checks"]
            self.assertEqual([item["passed"] for item in bore_checks], [True, False])
            self.assertAlmostEqual(bore_checks[0]["measured_mm"], 6.0, places=1)

            # Direct pure-Python check_dimensions call on exported STL triangles
            tris = list(_triangles((bore_out / "model.stl").read_bytes()))
            direct = check_dimensions(
                bore_report["measurements"]["bbox_min_mm"],
                bore_report["measurements"]["bbox_max_mm"],
                tris,
                [check("bore diameter y", "void_span", "y", [10, 10, 2.5], 10, 6)],
            )
            self.assertTrue(direct[0]["passed"])
            self.assertAlmostEqual(direct[0]["measured_mm"], 6.0, places=1)

    def test_feature_extent_requires_geometry_not_parameters(self) -> None:
        features = [
            {"name": "MainPad", "type": "Extrude", "suppressed": False,
             "bbox_min": [0.0, 0.0, 0.0], "bbox_max": [10.0, 10.0, 4.0]},
            {"name": "SuppressedPad", "type": "Extrude", "suppressed": True,
             "bbox_min": [0.0, 0.0, 0.0], "bbox_max": [100.0, 10.0, 4.0]},
        ]
        parameters = [{"name": "W", "value": 100.0, "unit": "mm"}]
        results = check_dimensions(
            [0.0, 0.0, 0.0],
            [10.0, 10.0, 4.0],
            [],
            [
                {"name": "pad width", "kind": "feature_extent", "axis": "x", "feature_name": "MainPad",
                 "origin_mm": [0, 0, 0], "anchor_mm": 0, "target_mm": 10.0, "tolerance_mm": 0.1},
                {"name": "unused param", "kind": "feature_extent", "axis": "x", "feature_name": "W",
                 "origin_mm": [0, 0, 0], "anchor_mm": 0, "target_mm": 100.0, "tolerance_mm": 0.1},
                {"name": "suppressed pad", "kind": "feature_extent", "axis": "x", "feature_name": "SuppressedPad",
                 "origin_mm": [0, 0, 0], "anchor_mm": 0, "target_mm": 100.0, "tolerance_mm": 0.1},
            ],
            parameters=parameters,
            features=features,
        )
        self.assertEqual([item["passed"] for item in results], [True, False, False])
        self.assertEqual(results[0]["scope"], "contributing_feature")
        self.assertEqual(results[0]["witness"]["object_name"], "MainPad")
        self.assertIn("unavailable", results[1]["reason"])
        self.assertIn("unavailable", results[2]["reason"])


if __name__ == "__main__":
    unittest.main()
