"""Focused checks for offline artifact identity and G-code evidence."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from workbench.cad_worker import CadWorkerError, SolidCraftWorker
from workbench.design import build_revision
from workbench.pipeline import PipelineError, inspect_gcode, inspect_model, run_job


def _live_available() -> bool:
    try:
        SolidCraftWorker.from_env().check_ready()
        return True
    except CadWorkerError:
        return False


SOLIDCRAFT_AVAILABLE = _live_available()


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.job = self.root / "job"
        self.job.mkdir()
        self.source = self.job / "source.sc"
        self.source.write_bytes(b"SolidCraft input bytes")
        self.profile = {"id": "test", "name": "Test profile"}
        for name in ("machine", "process", "filament"):
            path = self.root / f"{name}.json"
            path.write_text("{}", encoding="utf-8")
            self.profile[name] = str(path)
        self.orca = self.root / "orca"
        self.orca.write_text(
            "#!/usr/bin/env python3\nimport sys\nfrom pathlib import Path\n"
            "dest=Path(sys.argv[sys.argv.index('--outputdir')+1])\n"
            "(dest/'plate.gcode').write_text('; T9 comment\\nT0\\nM104 S210\\nG1 X1 E0.2\\n',encoding='utf-8')\n",
            encoding="utf-8",
        )
        self.orca.chmod(0o755)

    def run_pipeline(self):
        with patch("workbench.pipeline.export_stl",
                   side_effect=lambda src, stl, sc=None: stl.write_bytes(b"solid sample\nendsolid sample\n")):
            return run_job(self.job, self.source, self.profile, solidcraft="solidcraft", orca=str(self.orca))

    def test_orca_fractional_axis_without_leading_zero(self):
        path = self.root / "fractional.gcode"
        path.write_text("G1 X-.5 Y1.2 E.00125\n", encoding="ascii")
        self.assertEqual(inspect_gcode(path)["extrusion_move_count"], 1)

    def test_complete_job_preserves_source_and_reports_executable_commands(self):
        original = self.source.read_bytes()
        self.profile["provenance"] = {"catalog_version": "test-release"}
        result = self.run_pipeline()
        self.assertEqual(result["profile"]["provenance"], self.profile["provenance"])
        self.assertEqual(original, self.source.read_bytes())
        self.assertEqual(result["status"], "review_ready")
        self.assertEqual(result["review"]["tools"], [{"tool": 0, "first_line": 2}])
        self.assertEqual(result["review"]["temperatures"][0]["celsius"], 210)
        self.assertEqual(result, json.loads((self.job / "review.json").read_text()))
        self.assertTrue((self.job / "output.gcode").is_file())
        with self.assertRaisesRegex(PipelineError, "completed result"):
            self.run_pipeline()

    def test_inspected_mesh_slices_without_reopening_generated_document(self):
        mesh = self.job / "source.stl"
        mesh.write_bytes(b"solid inspected\nendsolid inspected\n")
        digest = hashlib.sha256(mesh.read_bytes()).hexdigest()
        with patch("workbench.pipeline.export_stl", side_effect=AssertionError("should not export")):
            result = run_job(self.job, self.source, self.profile, solidcraft="solidcraft", orca=str(self.orca),
                             inspected_mesh=mesh, expected_mesh_sha256=digest)
        self.assertEqual(result["mesh"]["sha256"], digest)
        self.assertTrue((self.job / "output.gcode").is_file())

    def test_inspected_mesh_digest_mismatch_blocks_slice(self):
        mesh = self.job / "source.stl"
        mesh.write_bytes(b"different mesh")
        with self.assertRaisesRegex(PipelineError, "changed before slicing"):
            run_job(self.job, self.source, self.profile, solidcraft="solidcraft", orca=str(self.orca),
                    inspected_mesh=mesh, expected_mesh_sha256="0" * 64)
        self.assertFalse((self.job / "output.gcode").exists())

    def test_ambiguous_slicer_output_does_not_publish_result(self):
        self.orca.write_text(
            self.orca.read_text() + "(dest/'other.gcode').write_text('T1\\n')\n",
            encoding="utf-8",
        )
        with self.assertRaisesRegex(PipelineError, "2 G-code files"):
            self.run_pipeline()
        self.assertFalse((self.job / "output.gcode").exists())
        self.assertFalse((self.job / "review.json").exists())

    def test_review_reports_unknown_tool_and_temperature(self):
        path = self.root / "plain.gcode"
        path.write_text(";T1\nG1 X1 E0.2\n", encoding="utf-8")
        review = inspect_gcode(path)
        self.assertEqual(review["tools"], [])
        self.assertEqual(review["temperatures"], [])
        self.assertEqual(review["findings"][0]["level"], "unknown")

    def test_non_printing_gcode_is_rejected(self):
        path = self.root / "nonprinting.gcode"
        path.write_text(";G1 X1 E1\nM104 S210\nT0\nG1 X1\n", encoding="utf-8")
        with self.assertRaisesRegex(PipelineError, "no coordinated move"):
            inspect_gcode(path)

    def test_firmware_specific_temperature_is_identified_from_command(self):
        path = self.root / "firmware.gcode"
        path.write_text("; G9111 bedTemp=999\nG9111 bedTemp=55 extruderTemp=215\nT2 ; select tool\nG1 X1 E0.2\n", encoding="utf-8")
        review = inspect_gcode(path)
        self.assertEqual([item["celsius"] for item in review["temperatures"]], [55, 215])
        self.assertEqual(review["tools"], [{"tool": 2, "first_line": 3}])

    @unittest.skipUnless(SOLIDCRAFT_AVAILABLE, "solidcraft-cli is unavailable")
    def test_real_solidcraft_cup_and_step_roundtrip_inspect(self):
        cup_dir = self.root / "cup_build"
        build_revision(
            cup_dir,
            {"shape": "cup", "outer_diameter_mm": 36, "height_mm": 24,
             "wall_thickness_mm": 2, "base_thickness_mm": 3},
        )
        for source in (cup_dir / "model.sc", cup_dir / "model.step"):
            result = inspect_model(source)
            self.assertEqual(result["measurements"]["width_mm"], 36)
            self.assertEqual(result["measurements"]["height_mm"], 24)
            self.assertGreater(len(result["preview"]["faces"]), 0)
            self.assertEqual(len(result["source_sha256"]), 64)


if __name__ == "__main__":
    unittest.main()
