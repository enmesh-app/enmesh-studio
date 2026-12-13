"""Synthetic geometry and revision-bound review evidence."""

import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from workbench.readiness import _wall, inspect_pair, preflight, reviewed_slice


def slab():
    for i in range(3):
        for side in (0, 1):
            a = [0, 0, 0]
            a[i] = side
            b, c, d = a.copy(), a.copy(), a.copy()
            b[(i+1)%3] = d[(i+1)%3] = 1
            c[(i+2)%3] = d[(i+2)%3] = 1
            for triangle in ((a,b,d), (a,c,d)):
                yield [(x*5, y*10, z*.6) for x,y,z in triangle]


class ReadinessTests(unittest.TestCase):
    def test_samples_and_incomplete_intersections(self):
        low, high = [0]*3, [5,10,.6]
        self.assertEqual(_wall(list(slab()), low, high), (.6, False))
        self.assertTrue(_wall(list(slab())[:-2], low, high)[1])
        self.assertIsNone(_wall([], low, high)[0])

    def test_pair_separation_and_uncertainty(self):
        a = {"min": [0]*3, "max": [10]*3}
        b = {"min": [2]*3, "max": [8]*3}
        self.assertIn("Possible", inspect_pair(a, b, .25)["finding"])
        b.update(min=[2,2,10.1], max=[8,8,11])
        self.assertIn("less", inspect_pair(a,b,.25)["finding"])
        b.update(min=[2,2,10.25])
        self.assertEqual(inspect_pair(a,b,.25)["clearance"], .25)

    def test_does_not_report_unknown_walls_as_success(self):
        projects = Mock()
        projects.revision.return_value = ({"source_sha256": "a"*64, "measurements": {
            "bbox_min_mm":[0]*3, "bbox_max_mm":[10]*3, "solid_count":1, "closed":True}}, None)
        projects.mesh_bytes.return_value = None
        row = dict(project="a"*32,revision="b"*32,position=[0]*3)
        request = dict(parts=[row],bed=[9,10,10],nozzle=.4,material="PLA",printer="Example",clearance=.25)
        part = preflight(projects, request)["parts"][0]
        self.assertEqual(len(part["issues"]), 2)
        self.assertIsNone(part["wall"])
        for changes in (dict(parts=[]), dict(nozzle=float("nan")), dict(bed=[-1]*3),
                        dict(material=""), dict(parts=[row]*3),dict(parts=[dict(row,position=[False,1,1])])):
            with self.assertRaises(ValueError):
                preflight(projects, {**request, **changes})

    def test_export_rejects_replaced_revision_or_gcode(self):
        with tempfile.TemporaryDirectory() as folder:
            store, projects = Mock(), Mock()
            store.job_path.return_value = Path(folder)
            path = Path(folder)/"output.gcode"
            path.write_bytes(b"example")
            job = dict(status="ready", source_revision=dict(project_id="a"*32, revision_id="b"*32),
                       source_sha256="c"*64, profile_name="Example",
                       review=dict(artifact=dict(size=7,sha256=hashlib.sha256(b"example").hexdigest()),review={}))
            store.get.return_value = job
            projects.revision.return_value = (dict(source_sha256="c"*64,manual=dict(variant="Tall")), None)
            request = dict(job="d"*32, decision="revise")
            self.assertEqual(reviewed_slice(store,projects,request)["variant"], "Tall")
            path.write_bytes(b"altered")
            with self.assertRaises(ValueError):
                reviewed_slice(store,projects,request)
            path.write_bytes(b"example")
            job.update(source_sha256="f"*64)
            with self.assertRaises(ValueError):
                reviewed_slice(store,projects,request)
