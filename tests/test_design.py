"""Real SolidCraft checks for the editable plate and cup generators."""

from __future__ import annotations

import math
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from workbench.cad_worker import CadWorkerError, SolidCraftWorker
from workbench.design import DesignError, build_revision, validate_parameters


def _live_available() -> bool:
    try:
        SolidCraftWorker.from_env().check_ready()
        return True
    except CadWorkerError:
        return False


SOLIDCRAFT_AVAILABLE = _live_available()


def params(**changes: float) -> dict:
    values = {
        "length_mm": 60,
        "width_mm": 24,
        "thickness_mm": 4,
        "hole_count": 2,
        "hole_diameter_mm": 4,
        "hole_spacing_mm": 40,
    }
    values.update(changes)
    return values


def inspect_document(path: Path) -> None:
    report = SolidCraftWorker.from_env().inspect(path)
    assert report["measurements"]["solid_count"] == 1
    assert report["measurements"]["volume_mm3"] > 0
    assert any(item["type"] == "Sketch" for item in report["features"])


class PlateDesignTests(unittest.TestCase):
    def test_invalid_geometry(self) -> None:
        invalid = (
            {"length_mm": float("nan")},
            {"thickness_mm": 0},
            {"hole_count": 1},
            {"hole_count": True},
            {"hole_spacing_mm": 3},
            {"hole_spacing_mm": 55},
            {"hole_diameter_mm": 21},
            {"hole_count": 0},
        )
        for changes in invalid:
            with self.subTest(changes=changes), self.assertRaises(DesignError):
                validate_parameters(params(**changes))

    def test_builder_does_not_receive_provider_key(self) -> None:
        def inspect_run(*args: object, **kwargs: object) -> None:
            self.assertNotIn("OPENAI_API_KEY", kwargs["env"])
            raise OSError("intentionally stopped")

        with (
            tempfile.TemporaryDirectory() as directory,
            patch.dict(os.environ, {"OPENAI_API_KEY": "test-only-key"}),
            patch("workbench.cad_worker.solidcraft.resolve_solidcraft_command", return_value=["solidcraft-cli"]),
            patch("workbench.cad_worker.solidcraft.subprocess.run", side_effect=inspect_run),
            self.assertRaisesRegex(DesignError, "intentionally stopped"),
        ):
            build_revision(Path(directory), params(), solidcraft="solidcraft-cli")

    @unittest.skipUnless(SOLIDCRAFT_AVAILABLE, "solidcraft-cli is unavailable")
    def test_real_solidcraft_two_hole_revision(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            measured = build_revision(folder, params())
            self.assertTrue(measured["valid_solid"])
            self.assertEqual(measured["hole_count"], 2)
            self.assertEqual(measured["centers_mm"], [[10.0, 12.0], [50.0, 12.0]])
            self.assertEqual(measured["hole_diameter_mm"], 4)
            self.assertEqual(measured["hole_spacing_mm"], 40)
            self.assertAlmostEqual(measured["volume_mm3"], 60 * 24 * 4 - 2 * math.pi * 2**2 * 4, places=2)
            inspect_document(folder / "model.sc")

    @unittest.skipUnless(SOLIDCRAFT_AVAILABLE, "solidcraft-cli is unavailable")
    def test_real_solidcraft_no_holes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            measured = build_revision(folder, params(hole_count=0, hole_diameter_mm=0, hole_spacing_mm=0))
            self.assertEqual(measured["centers_mm"], [])
            self.assertAlmostEqual(measured["volume_mm3"], 60 * 24 * 4, places=2)
            inspect_document(folder / "model.sc")


class CupDesignTests(unittest.TestCase):
    def test_cup_dimensions_reject_unprintable_geometry(self) -> None:
        cup = {"shape": "cup", "outer_diameter_mm": 36, "height_mm": 24,
               "wall_thickness_mm": 2, "base_thickness_mm": 3}
        for edit in ({"wall_thickness_mm": 17}, {"base_thickness_mm": 24},
                     {"height_mm": 0}, {"outer_diameter_mm": float("nan")}):
            with self.subTest(edit=edit), self.assertRaises(DesignError):
                validate_parameters({**cup, **edit})

    @unittest.skipUnless(SOLIDCRAFT_AVAILABLE, "solidcraft-cli is unavailable")
    def test_real_editable_cup_and_height_revision(self) -> None:
        for height in (24, 30):
            cup = {"shape": "cup", "outer_diameter_mm": 36, "height_mm": height,
                   "wall_thickness_mm": 2, "base_thickness_mm": 3}
            with tempfile.TemporaryDirectory() as directory:
                folder = Path(directory)
                measured = build_revision(folder, cup)
                self.assertEqual(measured["inner_diameter_mm"], 32)
                self.assertEqual(measured["inner_depth_mm"], height - 3)
                self.assertAlmostEqual(measured["volume_mm3"],
                                       math.pi * (18**2 * height - 16**2 * (height - 3)), places=2)
                report = SolidCraftWorker.from_env().inspect(folder / "model.sc")
                self.assertEqual([item["name"] for item in report["features"]],
                                 ["OuterProfile", "OverallHeight", "CavityProfile", "OpenCavity"])


if __name__ == "__main__":
    unittest.main()
