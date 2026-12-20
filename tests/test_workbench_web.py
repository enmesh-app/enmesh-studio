"""Integration checks for local upload, job persistence and origin checks."""

import hashlib
import http.client
import io
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from workbench.web import JobStore, LocalHandler, LocalServer, _load_profiles


class WebMilestoneTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.profile_files = {}
        for name in ("machine", "process", "filament"):
            path = self.root / f"{name}.json"
            path.write_text('{"name":"example"}', encoding="utf-8")
            self.profile_files[name] = str(path)
        self.profile_path = self.root / "profiles.json"
        profile = {"id": "example", "name": "Example printer", **self.profile_files}
        self.profile_path.write_text(json.dumps([profile]), encoding="utf-8")
        worker_patch = patch("workbench.cad_worker.SolidCraftWorker.from_env")
        self.worker = worker_patch.start().return_value
        self.addCleanup(worker_patch.stop)
        self.worker.export_mesh.side_effect = lambda source, mesh: mesh.write_bytes(b"inspected STL")
        self.store = JobStore(self.root / "jobs", _load_profiles(self.profile_path), "solidcraft", "orca")
        self.server = LocalServer(("127.0.0.1", 0), self.store)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.store.close)

    def request(self, method, path, *, body=None, headers=None):
        headers = headers or {}
        headers.setdefault("Host", f"127.0.0.1:{self.server.server_port}")
        if method == "POST":
            headers.setdefault("Origin", f"http://127.0.0.1:{self.server.server_port}")
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        connection.request(method, path, body=body, headers=headers)
        result = connection.getresponse()
        payload = result.read()
        status = result.status
        connection.close()
        if result.getheader("Content-Type", "").startswith("application/json"):
            return status, json.loads(payload)
        return status, payload

    def wait_for_status(self, identifier, status):
        for _ in range(100):
            _, job = self.request("GET", f"/api/jobs/{identifier}")
            if job["status"] == status:
                return job
            time.sleep(0.01)
        self.fail(f"Job did not reach {status}")

    def test_hub_navigation_uses_only_the_public_address_and_needs_no_upload_key(self):
        env = {"STUDIO_ENMESH_HUB_PUBLIC_ORIGIN": "https://hub.example.org",
               "STUDIO_ENMESH_HUB_ORIGIN": "", "STUDIO_ENMESH_HUB_TOKEN_FILE": ""}
        with patch.dict(os.environ, env), LocalServer(("127.0.0.1", 0), self.store) as configured:
            self.server.hub_public_origin = configured.hub_public_origin
        self.server.review_origin = "https://internal.example.org"
        for role in ("maker", "viewer"):
            with patch.object(LocalHandler, "_role", return_value=role):
                session = self.request("GET", "/api/session")[1]
                self.assertEqual(session["hub_public_origin"], "https://hub.example.org")
                self.assertNotIn("enmesh_hub", session)
                if role == "viewer":
                    self.assertNotIn("review_origin", session)
        self.server.hub_public_origin = None
        self.assertNotIn("hub_public_origin", self.request("GET", "/api/session")[1])

    def test_review_handoff_keeps_file_export_and_detects_changed_gcode(self):
        env = {"STUDIO_ENMESH_HUB_PUBLIC_ORIGIN": "https://hub.example.org",
               "STUDIO_ENMESH_HUB_ORIGIN": "", "STUDIO_ENMESH_HUB_TOKEN_FILE": ""}
        with patch.dict(os.environ, env), LocalServer(("127.0.0.1", 0), self.store) as configured:
            self.assertIsNone(configured.enmesh_hub)
            self.server.review_origin = configured.review_origin
        self.assertEqual(self.request("GET", "/api/session")[1]["review_origin"], env["STUDIO_ENMESH_HUB_PUBLIC_ORIGIN"])
        project, revision = "a"*32, "b"*32
        source, code = b"test part", b";sample\nM104 S202\nG1 X2 E0.5\n"
        job = self.store.import_gcode(io.BytesIO(code), len(code), "UltiMaker Cura", source,
                                     {"project_id": project, "revision_id": revision})
        data = {"job": job["id"], "decision": "reviewed"}

        def send(**extra):
            return self.request("POST", "/api/review-export", body=json.dumps({**data, **extra}),
                                headers={"Content-Type": "application/json"})

        with patch.object(LocalHandler, "_role", return_value="viewer"):
            self.assertNotIn("review_origin", self.request("GET", "/api/session")[1])
            self.assertEqual(send(handoff=True)[0], 403)
        saved = {"source_sha256": hashlib.sha256(source).hexdigest(), "original_name": "Foot"}
        with patch.object(self.server.projects, "revision", return_value=(saved, None)), \
                patch.object(self.server.projects, "model_bytes", return_value=source), \
                patch.object(self.server.projects, "get", return_value={"revisions": [{"id": "c"*32}]}):
            status, record = send()
            self.assertEqual(status, 200)
            self.assertEqual(set(record), {"format", "project", "revision", "job", "name", "variant",
                                          "sha256", "gcode", "profile", "decision", "findings"})
            self.assertEqual(record["revision"], revision)
            self.assertEqual(record["gcode"], hashlib.sha256(code).hexdigest())
            self.assertEqual(send(handoff=True), (200, {"manual": True, "latest": "c"*32, "review": record}))
            self.server.review_origin = None
            self.assertEqual(send(handoff=True)[0], 400)
            self.assertEqual(send(), (200, record))
            self.server.review_origin = "https://hub.example.org"
            (self.store.job_path(job["id"]) / "output.gcode").write_bytes(b"changed")
            self.assertEqual(send(handoff=True)[0], 400)

    def test_external_review_without_a_local_slicer(self):
        self.store.orca = None
        settings = self.request("GET", "/api/settings/profiles")[1]
        self.assertEqual(settings["engines"], [])
        self.assertIn("UltiMaker Cura", settings["external"])
        with self.assertRaisesRegex(ValueError, "unavailable"):
            self.store.create("part.sc", b"part", "example")
        project, revision = "1"*32, "2"*32
        route = f"/api/projects/{project}/revisions/{revision}/gcode"
        source = b"saved part"
        headers = {"Content-Type": "application/octet-stream", "X-Slicer": "UltiMaker Cura",
                   "X-Source-SHA256": hashlib.sha256(source).hexdigest()}
        gcode = b";text\nM104 S202\nG1 X2 E0.5\n"
        with patch.object(self.server.projects, "model_bytes", return_value=source) as model, \
                patch("workbench.web.run_job") as local:
            with patch.object(LocalHandler, "_role", return_value="viewer"):
                self.assertEqual(self.request("POST", route, body=gcode, headers=headers)[0], 403)
            model.assert_not_called()
            for bad in (b"", b"GCDE"+gcode, b"PK\x03\x04"+gcode, b"\x00"+gcode, b"\xff"+gcode,
                        b"G1 X2 ; E2", b";"+b"a"*65536+b"\n"+gcode):
                self.assertEqual(self.request("POST", route, body=bad, headers=headers)[0], 400)
            for key, value in (("X-Slicer", "unlisted"), ("X-Source-SHA256", "0"*64),
                               ("Content-Length", str(256*1024*1024 + 1))):
                self.assertEqual(self.request("POST", route, body=gcode, headers={**headers, key: value})[0], 400)
            self.assertEqual(self.store.list(), [])
            with self.server.preview_slot:
                status, job = self.request("POST", route, body=gcode, headers=headers)
            model.assert_called_with(project, revision)
            local.assert_not_called()
        self.assertEqual(status, 201)
        self.assertEqual(job["source_revision"], {"project_id": project, "revision_id": revision})
        self.assertEqual(job["source_sha256"], headers["X-Source-SHA256"])
        self.assertEqual(job["engine"], "external")
        self.assertIn("manual link", job["profile_name"])
        self.assertEqual(job["review"]["artifact"]["sha256"], hashlib.sha256(gcode).hexdigest())
        self.assertEqual(job["review"]["review"]["temperatures"][0]["celsius"], 202)
        self.assertEqual(self.request("GET", f"/api/jobs/{job['id']}/gcode"), (200, gcode))
        self.assertFalse(list(self.store.data_dir.glob(".review-*")))

    def test_prusa_job_keeps_snapshot_and_uses_no_orca_arguments(self):
        config = self.root / "printer.json"
        original = b'{"configuration":{"layer_height":0.2}}'
        config.write_bytes(original)
        profile = {"id": "p", "name": "Local", "engine": "prusa", "config": str(config)}
        self.profile_path.write_text(json.dumps([profile]))
        self.store.profiles.update(_load_profiles(self.profile_path))
        self.store.orca, self.store.prusa = None, "prusa-cli"

        def slice_mesh(args, *, timeout):
            self.assertEqual(args[0], "prusa-cli")
            self.assertNotIn("--load-settings", args)
            self.assertIn("--no-binary-gcode", args)
            self.assertTrue(Path(args[args.index("--datadir")+1]).is_dir())
            self.assertEqual(Path(args[args.index("--load")+1]).read_bytes(), original)
            self.assertEqual(Path(args[-1]).read_bytes(), b"inspected STL")
            Path(args[args.index("--output")+1]).write_bytes(b"G1 X2 E1\n")

        with patch("workbench.pipeline._run", side_effect=RuntimeError("interrupted")):
            job = self.store.create("part.sc", b"part", "p")
            self.wait_for_status(job["id"], "failed")
        config.write_text('{"configuration":{"post_process":["script"]}}')
        with self.assertRaisesRegex(ValueError, "scripts"):
            _load_profiles(self.profile_path)
        with patch("workbench.pipeline._run", side_effect=slice_mesh):
            self.store.retry(job["id"])
            ready = self.wait_for_status(job["id"], "ready")
        self.assertEqual(ready["engine"], "prusa")
        self.assertEqual(ready["review"]["profile"]["settings"]["config"]["sha256"],
                         hashlib.sha256(original).hexdigest())

    def test_mesh_exchange_binds_selection_to_preview(self):
        content = b"assembly"
        headers = {"Content-Type": "application/octet-stream", "X-File-Name": "part.step",
                   "X-Source-SHA256": hashlib.sha256(content).hexdigest(), "X-CAD-Selection": "body:1"}
        def export(model, target, *, selection):
            self.assertEqual(selection, "body:1")
            self.assertEqual(model.read_bytes(), content)
            target.write_bytes(b"one body")
        self.worker.export_mesh.side_effect = export
        route = "/api/models/mesh"
        self.assertEqual(self.request("POST", route, headers=headers, body=b"other")[0], 422)
        self.assertEqual(self.request("POST", route, headers={**headers, "X-CAD-Selection": "all"},
                                      body=content)[0], 422)
        self.worker.export_mesh.assert_not_called()
        self.assertEqual(self.request("POST", route, headers=headers, body=content), (200, b"one body"))
        self.assertEqual(self.store.list(), [])

    def draft_fixture(self, *, holes=False):
        store = self.server.projects
        project = store.create()["id"]
        design = {"version": 1, "name": "Private project", "variables": {"BlockLength": 20, "Height": 3},
                  "features": [dict(shape="rectangle", operation="add", plane="XY", enabled=True,
                                    width="BlockLength", height=10, depth="Height", x=0, y=0, offset=0)]}
        if holes:
            for x in ("8-BlockLength/2", "BlockLength/2-8"):
                design["features"].append(dict(shape="circle", operation="cut", plane="XY", enabled=True,
                                               diameter=2, gap=0, depth="Height", x=x, y=0, offset=0))

        def build(program, parent, output, checks, *, inspect_results, interactive=False):
            commands = json.loads(program)["commands"]
            length = commands[1]["params"]["corner"][0] * 2
            volumes = [length * 30 - 9 * i for i in range(len(design["features"]))]
            probes = iter(volumes)
            inspect_results([{"volume": next(probes), "bodies": [{}]}
                             if cmd["command"] == "inspect.center_of_mass" else {} for cmd in commands])
            volume = volumes[-1]
            for ext in ("sc", "stl", "step"):
                (output / f"model.{ext}").write_bytes(program.encode())
            return {"measurements": {"volume_mm3": volume, "closed": True, "solid_count": 1,
                                      "bbox_mm": [length, 10, 3]}}

        self.worker.build.side_effect = build
        run = store.start_run(project, "Block", None, "first", manual=design, wait=True)
        rid = run["revision_id"]

        def post(route="drafts/review", **body):
            return self.request("POST", f"/api/projects/{project}/{route}", headers={"Content-Type": "application/json"},
                                body=json.dumps({"revision_id": rid, **body}).encode())

        status, payload = post(dimension="BlockLength")
        self.assertEqual(status, 200)
        for private in (project, rid, "Private project", "Height", "commands", "sha256"):
            self.assertNotIn(private, payload["prompt"])
        draft = json.loads(payload["prompt"].split("Current values: ")[1])
        self.assertEqual(draft["size_mm"], [20, 10, 3])
        draft.update(value_mm=25, size_mm=[25, 10, 3])
        return project, rid, post, draft

    def test_draft_checks_linked_holes_and_binds_the_target_to_approval(self):
        project, rid, post, draft = self.draft_fixture(holes=True)
        before = self.server.projects.get(project)
        prompt = post(dimension="BlockLength")[1]
        self.assertEqual([(h["feature"], h["x"]) for h in prompt["holes"]], [(2, -2), (3, 2)])
        self.assertNotIn("holes", prompt["prompt"])
        target = dict(kind="spacing", first=2, second=3, target_mm=80)
        wrong = json.dumps(dict(draft, value_mm=104, size_mm=[104, 10, 3]))
        status, result = post(draft=wrong, constraint=target)
        self.assertEqual(status, 400)
        self.assertIn("88 mm", result["error"])
        self.assertIn("80 mm", result["error"])
        self.assertNotIn("review_token", result)
        text = json.dumps(dict(draft, value_mm=96, size_mm=[96, 10, 3]))
        status, review = post(draft=text, constraint=target)
        self.assertEqual(status, 200)
        self.assertEqual(review["constraint_result"]["actual_mm"], 80)
        approval = dict(approve_draft=text, request_id="plate", review_token=review["review_token"])
        self.assertEqual(post("runs", **approval)[0], 400)
        for changed in (dict(target, target_mm=88), dict(target, first=3, second=2), None):
            self.assertEqual(post("runs", **approval, constraint=changed)[0], 400)
        self.assertEqual(self.server.projects.get(project), before)
        status, run = post("runs", **approval, constraint=target)
        self.assertEqual(status, 202)
        self.assertEqual(self.wait_for_design(project, run["id"])["state"], "ready")
        self.assertEqual(post("runs", **approval, constraint=target)[1]["id"], run["id"])
        original, saved = self.server.projects.get(project)["revisions"]
        self.assertEqual(original, before["revisions"][0])
        self.assertEqual(saved["parent_id"], rid)
        self.assertEqual(saved["reviewed_change"]["constraint"], target)
        self.assertEqual(saved["reviewed_change"]["constraint_result"], review["constraint_result"])
        self.assertEqual(self.store.list(), [])

    def test_draft_checks_the_independent_size_again_on_save(self):
        project, rid, post, draft = self.draft_fixture()
        text = json.dumps(draft)
        target = dict(kind="overall", axis="X", target_mm=24.9995)
        self.assertEqual(post(draft=text, constraint=dict(target, target_mm=20))[0], 400)
        self.assertEqual(post(draft=json.dumps(dict(draft, constraint=target)))[0], 400)
        self.assertEqual(post(draft=text, constraint=None)[0], 400)
        status, review = post(draft=text, constraint=target)
        self.assertEqual(status, 200)
        self.assertEqual(review["constraint_result"]["actual_mm"], 25)
        build = self.worker.build.side_effect

        def shifted(*args, **kwargs):
            report = build(*args, **kwargs)
            # Still within 0.001 mm of the reply, but outside the maker's target.
            report["measurements"]["bbox_mm"][0] = 25.0008
            return report

        self.worker.build.side_effect = shifted
        status, run = post("runs", approve_draft=text, request_id="shift", constraint=target,
                           review_token=review["review_token"])
        self.assertEqual(status, 202)
        failed = self.wait_for_design(project, run["id"])
        self.assertEqual(failed["state"], "failed")
        self.assertIn("24.9995 mm", failed["message"])
        self.assertEqual([r["id"] for r in self.server.projects.get(project)["revisions"]], [rid])
        self.assertEqual(self.store.list(), [])

    def test_draft_requires_review_then_saves_one_measured_revision(self):
        project, rid, post, draft = self.draft_fixture()
        store = self.server.projects
        before = store.get(project)
        text = json.dumps(draft)
        status, review = post(draft=text)
        self.assertEqual(status, 200)
        self.assertEqual([review["before_mm"], review["value_mm"], review["volume_mm3"]], [20, 25, 750])
        self.assertFalse(self.worker.build.call_args.args[2].exists())
        self.assertEqual(store.get(project), before)
        approval = dict(approve_draft=text, request_id="accept", review_token=review["review_token"])
        changed = json.dumps(dict(draft, value_mm=26, size_mm=[26, 10, 3]))
        self.assertEqual(post("runs", **{**approval, "approve_draft": changed})[0], 400)
        with patch("workbench.drafts._REVIEW_KEY", b"restart"):
            self.assertEqual(post("runs", **approval)[0], 400)
        self.assertEqual(store.get(project), before)
        status, run = post("runs", **approval)
        self.assertEqual(status, 202)
        self.assertEqual(self.wait_for_design(project, run["id"])["state"], "ready")
        self.assertEqual(post("runs", **approval)[1]["id"], run["id"])
        first, second = store.get(project)["revisions"]
        self.assertEqual(first, before["revisions"][0])
        self.assertEqual(second["parent_id"], rid)
        self.assertEqual(second["manual"]["variables"], {"BlockLength": 25, "Height": 3})
        self.assertEqual(second["measurements"]["bbox_mm"], [25, 10, 3])
        self.assertEqual(self.store.list(), [])
        self.assertNotIn("review_token", json.dumps(store.get(project)))

    def wait_for_design(self, project, run_id):
        for _ in range(200):
            run = self.server.projects.run(project, run_id)
            if run["state"] not in ("queued", "working"):
                return run
            time.sleep(0.01)
        self.fail("Design did not finish")

    def test_draft_releases_preview_slot_before_writing_success_or_error(self):
        _, _, post, draft = self.draft_fixture()
        writes = []
        send = LocalHandler._json

        def observe(handler, status, value):
            writes.append((status, handler.server.preview_slot.locked()))
            send(handler, status, value)

        with patch.object(LocalHandler, "_json", observe):
            post(draft=json.dumps(draft))
            post(draft="not JSON")
        self.assertEqual(writes, [(200, False), (400, False)])
        with self.server.preview_slot:
            self.assertEqual(post(dimension="BlockLength")[0], 200)
            self.assertEqual(post(draft=json.dumps(draft))[0], 409)

    def test_bad_drafts_never_submit_commands_or_create_runs(self):
        project, rid, post, draft = self.draft_fixture()
        store = self.server.projects
        before = store.get(project)
        for raw in ("not JSON", "[]" * 600, "[]", None, draft,
                    json.dumps(draft).replace("{", '{"value_mm": 28,', 1),
                    *(json.dumps({**draft, **change}) for change in (
                        {"commands": [{"command": "file.export"}]}, {"ref": "old"}, {"dimension": "Height"},
                        {"value_mm": True}, {"value_mm": 20}, {"value_mm": 1001}, {"value_mm": "25 + 2"},
                        {"value_mm": float("nan")}, {"size_mm": [25, 10]}, {"size_mm": [25, False, 3]}))):
            with self.subTest(raw=raw):
                self.assertEqual(post(draft=raw)[0], 400)
        self.assertEqual(self.worker.build.call_count, 1)
        self.assertEqual(post(draft=json.dumps(dict(draft, size_mm=[26, 10, 3])))[0], 400)
        self.assertEqual(store.latest_run(project)["revision_id"], rid)
        self.assertEqual(store.get(project), before)

    def test_new_head_blocks_draft_and_save_rechecks_geometry(self):
        project, rid, post, draft = self.draft_fixture()
        store = self.server.projects
        original = store.get(project)
        text = json.dumps(draft)
        token = post(draft=text)[1]["review_token"]
        build = self.worker.build.side_effect

        def wrong_size(*args, **kwargs):
            result = build(*args, **kwargs)
            result["measurements"]["bbox_mm"][1] = 11
            return result

        self.worker.build.side_effect = wrong_size
        _, run = post("runs", approve_draft=text, review_token=token, request_id="wrong-size")
        self.assertEqual(self.wait_for_design(project, run["id"])["state"], "failed")
        self.assertEqual(store.get(project), original)
        self.worker.build.side_effect = build
        store.start_run(project, "Manual", rid, "other", manual=original["revisions"][0]["manual"],
                        expected_head=rid, wait=True)
        self.assertEqual(post(draft=text)[0], 409)
        self.assertEqual(post("runs", approve_draft=text, review_token=token, request_id="late")[0], 409)
        self.assertEqual(len(store.get(project)["revisions"]), 2)

    def test_mechanical_catalog_rejects_invalid_sketch_before_preview_or_save(self):
        status, catalog = self.request("GET", "/api/manual/templates")
        self.assertEqual(status, 200)
        self.assertEqual(set(catalog), {"flange-v1", "window-v1", "tray-v1"})
        spec = catalog["tray-v1"]
        values = {key: default for key, (_, default) in spec["inputs"].items()}
        design = dict(version=1, template="tray-v1", name=spec["name"], features=spec["features"],
                      variables=dict(values, Bore=values["Post"]))
        headers = {"Content-Type": "application/json"}
        with patch.object(self.server.projects.cad, "worker", return_value=self.worker):
            status, result = self.request("POST", "/api/manual/preview", headers=headers, body=json.dumps(design).encode())
        self.assertEqual(status, 200)
        self.assertIn("smaller than the post", result["error"])
        self.assertTrue(result["invalid"])
        pid = self.server.projects.create()["id"]
        body = dict(request_id="bad-post", revision_id=None, expected_head=None, manual=design)
        status, result = self.request("POST", f"/api/projects/{pid}/runs", headers=headers,
                                      body=json.dumps(body).encode())
        self.assertEqual(status, 400)
        self.assertIn("smaller than the post", result["error"])
        self.assertIsNone(self.server.projects.latest_run(pid))
        self.worker.build.assert_not_called()

    def test_suggestions_create_no_project_and_limit_only_remote_requests(self):
        def post(**body):
            return self.request("POST", "/api/manual/suggestions", headers={"Content-Type": "application/json"},
                                body=json.dumps(body).encode())

        detail = dict(template="window-v1", note="Spacing X 80 mm")
        with self.server.suggestion_slot:
            self.assertEqual(post(mode="ask", **detail)[0], 409)
            status, data = post(mode="prompt", **detail)
            self.assertEqual(status, 200)
        reply = json.loads(data["prompt"].rsplit("other fields: ", 1)[1])
        reply["fields"] = ["SpacingX"]
        catalog = self.request("GET", "/api/manual/templates")[1]
        inputs = {key: v[1] for key, v in catalog["window-v1"]["inputs"].items()}
        self.assertEqual(post(mode="ask", **detail)[0], 400)
        self.assertFalse(self.server.suggestion_slot.locked())
        status, data = post(mode="review", inputs=inputs, reply=json.dumps(reply), **detail)
        self.assertEqual(status, 200)
        self.assertEqual(data["size_mm"], [96, 44, 6])
        self.worker.build.assert_not_called()
        self.assertEqual(self.server.projects.list(), [])

    def test_manual_preview_uses_only_local_geometry_and_creates_no_project(self):
        route = "/api/manual/preview"
        headers = {"Content-Type": "application/json"}
        design = {"version": 1, "name": "Plate", "variables": {}, "features": [
            dict(shape="rectangle", operation="add", plane="XY", enabled=True,
                 width=30, height=20, depth=4, x=0, y=0, offset=0)]}
        source = json.dumps(design).encode()
        mesh = {"points": [[0, 0, 0], [30, 0, 0], [0, 20, 0]], "faces": [[0, 1, 2]]}
        measurements = {"volume_mm3": 2400, "closed": True, "solid_count": 1, "bbox_mm": [30, 20, 4]}
        self.worker.build.return_value = {"measurements": measurements, "preview": {**mesh, "home_png": "omit"}}
        with patch.object(self.server.projects.cad, "worker", return_value=self.worker) as local:
            self.assertEqual(self.request("POST", route, headers=headers, body=source),
                             (200, {"mesh": mesh, "measurements": measurements}))
        local.assert_called_once_with("local")
        self.assertFalse(self.worker.build.call_args.args[2].exists())
        with self.server.preview_slot:
            self.assertEqual(self.request("POST", route, headers=headers, body=source), (200, {"busy": True}))
        bad = json.dumps({"commands": [{"command": "file.export"}]}).encode()
        self.assertIn("error", self.request("POST", route, headers=headers, body=bad)[1])
        self.worker.build.assert_called_once()
        self.worker.build.side_effect = OSError("/private/path")
        error = self.request("POST", route, headers=headers, body=source)[1]
        self.assertIn("error", error)
        self.assertNotIn("/private", error["error"])
        self.assertFalse(self.server.preview_slot.locked())
        self.assertEqual(self.server.projects.list(), [])

    def test_import_is_a_new_project_only_after_a_valid_build(self):
        headers = {"Content-Type": "application/octet-stream", "X-File-Name": "case.stp",
                   "X-Source-SHA256": hashlib.sha256(b"cad").hexdigest()}
        def build(program, source, output, checks):
            self.assertEqual(source.read_bytes(), b"cad")
            for ext in ("sc", "step", "stl"):
                (output / ("model." + ext)).write_bytes(ext.encode())
            return {"measurements": {"volume_mm3": 100, "closed": True, "solid_count": 1}}
        route = "/api/models/adapt"
        with patch.object(self.server.projects.cad, "worker", return_value=self.worker):
            self.assertEqual(self.request("POST", route, body=b"other", headers=headers)[0], 422)
            self.worker.build.return_value = {"measurements": {"solid_count": 2}}
            self.assertEqual(self.request("POST", route, body=b"cad", headers=headers)[0], 422)
            self.assertFalse(self.server.projects.list())
            self.worker.build.side_effect = build
            status, project = self.request("POST", route, body=b"cad", headers=headers)
        self.assertEqual(status, 201)
        rid = project["revisions"][0]["id"]
        path = f"/api/projects/{project['id']}/revisions/{rid}/"
        self.assertEqual(self.request("GET", path+"original"), (200, b"cad"))
        self.assertEqual(self.request("GET", path+"model"), (200, b"sc"))
        _, model = self.server.projects.revision(project["id"], rid)
        model.with_name("original.step").write_bytes(b"altered")
        self.assertEqual(self.request("GET", path+"original")[0], 409)

    def test_import_preview_requires_maker_and_returns_measured_mesh(self):
        report = {"source_sha256": hashlib.sha256(b"cad").hexdigest(), "measurements": {"width_mm": 36},
                  "preview": {"points": [[0, 0, 0]], "faces": []}}
        with patch.object(self.worker, "inspect", return_value=report) as inspect:
            status, result = self.request("POST", "/api/models/preview", body=b"cad",
                                          headers={"Content-Type": "application/octet-stream",
                                                   "X-File-Name": "cup.sc"})
        self.assertEqual((status, result), (200, report))
        inspect.assert_called_once()
        with patch.object(self.worker, "inspect", return_value=report):
            status, _ = self.request("POST", "/api/models/preview", body=b"step",
                                     headers={"Content-Type": "application/octet-stream",
                                              "X-File-Name": "bracket.step"})
            self.assertEqual(status, 200)
        status, _ = self.request("POST", "/api/models/preview", body=b"cad",
                                 headers={"Content-Type": "application/octet-stream",
                                          "X-File-Name": "../cup.sc"})
        self.assertEqual(status, 400)

    def test_slice_selection_is_bound_to_preview_and_preserved_for_retry(self):
        headers = {"Content-Type": "application/octet-stream", "X-File-Name": "plate.sc",
                   "X-Profile-Id": "example", "X-CAD-Selection": "body:2",
                   "X-Source-SHA256": hashlib.sha256(b"model").hexdigest()}
        for content, selection in ((b"changed", "body:2"), (b"model", "all")):
            status, _ = self.request("POST", "/api/jobs", body=content,
                                     headers={**headers, "X-CAD-Selection": selection})
            self.assertEqual(status, 400)

        def export(source, mesh, *, selection):
            self.assertEqual(selection, "body:2")
            mesh.write_bytes(b"only lid")
            return {"bodies": [{"id": "body:2", "name": "Lid"}]}

        self.worker.export_mesh.side_effect = export
        with patch("workbench.web.run_job", side_effect=RuntimeError("Orca unavailable")) as run:
            status, job = self.request("POST", "/api/jobs", body=b"model", headers=headers)
            self.assertEqual(status, 202)
            self.wait_for_status(job["id"], "failed")
            self.store.retry(job["id"])
            saved = self.wait_for_status(job["id"], "failed")
            self.assertEqual((saved["selection"], saved["selection_name"]), ("body:2", "Lid"))
            self.worker.export_mesh.assert_called_once()
            self.assertEqual(run.call_count, 2)
            self.assertEqual(run.call_args.kwargs["expected_mesh_sha256"], hashlib.sha256(b"only lid").hexdigest())

    def test_upload_review_download_and_profile_snapshot(self):
        def fake_run(job_dir, source, profile, *, solidcraft, orca, prusa, inspected_mesh, expected_mesh_sha256):
            self.assertEqual(source.read_bytes(), b"model")
            self.assertEqual(Path(profile["machine"]).read_text(), '{"name":"example"}')
            (job_dir / "output.gcode").write_text("G1 X1\nT0\n", encoding="utf-8")
            return {
                "status": "review_ready",
                "source": {"sha256": "source-digest"},
                "artifact": {"size": 9, "sha256": "output-digest"},
                "review": {"tools": [{"tool": 0, "first_line": 2}], "temperatures": [], "findings": []},
            }
        with patch("workbench.web.run_job", side_effect=fake_run):
            status, submitted = self.request("POST", "/api/jobs", body=b"model", headers={
                "Content-Type": "application/octet-stream", "X-File-Name": "example.sc", "X-Profile-Id": "example",
            })
            self.assertEqual(status, 202)
            job = self.wait_for_status(submitted["id"], "ready")
        self.assertEqual(job["source_name"], "example.sc")
        self.assertEqual(job["review"]["review"]["tools"][0]["tool"], 0)
        self.assertEqual(self.request("GET", f"/api/jobs/{job['id']}/gcode"), (200, b"G1 X1\nT0\n"))
        self.assertEqual((self.root / "jobs" / job["id"] / "profile.json").is_file(), True)
        self.assertEqual(self.request("GET", "/api/jobs")[1][0]["id"], job["id"])

    def test_manyfold_save_reuses_revision_receipt(self):
        project_id, revision_id = "a" * 32, "b" * 32
        source = self.root / "model.sc"
        source.write_bytes(b"editable")
        self.server.projects = Mock()
        self.server.projects.revision.return_value = ({"id": revision_id}, source)
        self.server.projects.model_bytes.return_value = b"editable"
        self.server.projects.step_bytes.return_value = b"step-data"
        self.server.projects.mesh_bytes.return_value = b"mesh"
        url = "https://models.example.test/models/result"

        def publish(name, files, mark_pending):
            self.assertEqual([item.read_bytes() for item in files], [b"editable", b"step-data", b"mesh"])
            mark_pending()
            self.assertTrue(json.loads(source.with_name("manyfold.json").read_text())["pending"])
            return url

        self.server.manyfold = Mock()
        self.server.manyfold.save.side_effect = publish
        route = f"/api/projects/{project_id}/revisions/{revision_id}/manyfold"
        with patch("workbench.web.export_stl", side_effect=AssertionError("Use the inspected mesh")):
            for _ in range(2):
                self.assertEqual(self.request("POST", route, body=b"{}", headers={"Content-Type": "application/json"}),
                                 (200, {"url": url}))
        self.server.manyfold.save.assert_called_once()

    def test_enmesh_hub_save_exports_bundle_and_recovers_pending_receipt(self):
        project_id, revision_id = "d" * 32, "e" * 32
        source = self.root / "hub-model.sc"
        source.write_bytes(b"editable-sc")
        self.server.projects = Mock()
        self.server.projects.get.return_value = {"id": project_id, "name": "Sensor Mount"}
        self.server.projects.revision.return_value = (
            {
                "id": revision_id,
                "parent_id": "f" * 32,
                "measurements": {"width_mm": 40.0, "depth_mm": 25.0, "height_mm": 12.0},
                "checks": [{"kind": "extent", "passed": True}],
                "design_brief": "Mounting bracket v2",
            },
            source,
        )
        self.server.projects.model_bytes.return_value = b"editable-sc"
        self.server.projects.step_bytes.return_value = b"step-data"
        self.server.projects.mesh_bytes.return_value = b"mesh-data"
        self.server.projects.program_bytes.return_value = b'{"steps":["pad"]}'
        expected = {
            "model_set_id": "123e4567-e89b-12d3-a456-426614174000",
            "url": "https://hub.example.test/models/123e4567-e89b-12d3-a456-426614174000",
            "idempotency_key": f"enmesh-rev:{project_id}:{revision_id}",
            "replayed": False,
            "files": [{"filename": "model.sc"}],
        }

        def publish(**kwargs):
            self.assertEqual(
                kwargs["files"],
                [
                    ("model_sc", "model.sc", b"editable-sc"),
                    ("model_step", "model.step", b"step-data"),
                    ("model_stl", "model.stl", b"mesh-data"),
                    ("program_json", "program.json", b'{"steps":["pad"]}'),
                ],
            )
            self.assertEqual(kwargs["dimensions_mm"], {"x": 40.0, "y": 25.0, "z": 12.0})
            self.assertEqual(kwargs["checks"], [{"kind": "extent", "passed": True}])
            kwargs["mark_pending"]()
            self.assertTrue(json.loads(source.with_name("enmesh_hub.json").read_text())["pending"])
            return expected

        self.server.enmesh_hub = Mock(origin="https://hub.example.test")
        self.server.enmesh_hub.save.side_effect = publish
        self.assertEqual(self.request("GET", "/api/session")[1]["enmesh_hub"], True)
        route = f"/api/projects/{project_id}/revisions/{revision_id}/enmesh-hub"
        with patch("workbench.web.export_stl", side_effect=AssertionError("Use the inspected mesh")):
            for _ in range(2):
                self.assertEqual(
                    self.request("POST", route, body=b"{}", headers={"Content-Type": "application/json"}),
                    (200, expected),
                )
        self.server.enmesh_hub.save.assert_called_once()

        # Pending receipt from an interrupted call replays safely through idempotency key
        source.with_name("enmesh_hub.json").write_text(
            json.dumps({"pending": True, "origin": "https://hub.example.test", "job_id": None}),
            encoding="utf-8",
        )
        replayed = {**expected, "replayed": True}
        self.server.enmesh_hub.save.side_effect = lambda **kwargs: replayed
        self.assertEqual(
            self.request("POST", route, body=b"{}", headers={"Content-Type": "application/json"}),
            (200, replayed),
        )
        self.assertEqual(self.server.enmesh_hub.save.call_count, 2)

    def test_printbuddy_save_requires_maker_and_keeps_verified_receipt(self):
        identifier = "a" * 32
        folder = self.store.data_dir / identifier
        folder.mkdir()
        content = b"; G-code\nG1 X1\n"
        digest = hashlib.sha256(content).hexdigest()
        (folder / "output.gcode").write_bytes(content)
        (folder / "job.json").write_text(json.dumps({"id": identifier, "status": "ready", "source_name": "Fit coupon.sc",
            "review": {"artifact": {"size": len(content), "sha256": digest}}}))
        origin = "http://127.0.0.1:18080"
        result = {"id": 42, "url": origin + "/gcode-viewer?library_file=42"}
        self.store.printbuddy_origin = origin
        self.store.printbuddy_public_origin = origin
        self.server.printbuddy = Mock(origin=origin)
        def save(filename, data, sha, mark_pending, mark_uploaded, mark_rejected, *, reconcile_only):
            self.assertEqual((filename, data, sha), (f"enmesh-Fit-coupon-{identifier}.gcode", content, digest))
            self.assertFalse(reconcile_only)
            mark_pending()
            mark_uploaded(42)
            return result
        self.server.printbuddy.save.side_effect = save
        self.server.printbuddy.verify.return_value = result
        self.server.auth = Mock()
        self.server.auth.role.side_effect = lambda value: {"viewer": "viewer", "maker": "maker"}.get(value)
        route = f"/api/jobs/{identifier}/printbuddy"
        data = {"Content-Type": "application/json"}
        self.assertEqual(self.request("POST", route, body=b"{}", headers=data)[0], 401)
        viewer = {**data, "Cookie": "__Host-enmesh-session=viewer"}
        self.assertEqual(self.request("POST", route, body=b"{}", headers=viewer)[0], 403)
        maker = {**data, "Cookie": "__Host-enmesh-session=maker"}
        self.assertEqual(self.request("GET", "/api/session", headers=maker)[1]["printbuddy"], True)
        self.assertEqual(self.request("POST", route, body=b"{}", headers=maker), (200, result))
        self.assertEqual(self.request("GET", f"/api/jobs/{identifier}", headers=maker)[1]["printbuddy"], result)
        self.assertEqual(self.request("POST", route, body=b"{}", headers=maker), (200, result))
        self.server.printbuddy.save.assert_called_once()
        self.server.printbuddy.verify.assert_called_once_with(42, digest, len(content))
        (folder / "output.gcode").write_bytes(b"changed")
        self.assertEqual(self.request("POST", route, body=b"{}", headers=maker)[0], 409)

    def test_printbuddy_pending_id_is_verified_before_it_appears_in_job(self):
        identifier = "c" * 32
        folder = self.store.data_dir / identifier
        folder.mkdir()
        content = b"G1 X1\n"
        digest = hashlib.sha256(content).hexdigest()
        (folder / "output.gcode").write_bytes(content)
        (folder / "job.json").write_text(json.dumps({"id": identifier, "status": "ready",
            "review": {"artifact": {"size": len(content), "sha256": digest}}}))
        origin = "http://127.0.0.1:18080"
        self.store.printbuddy_origin = origin
        self.store.printbuddy_public_origin = origin
        (folder / "printbuddy.json").write_text(json.dumps({"origin": origin, "sha256": digest,
            "id": 19, "pending": True}))
        self.server.printbuddy = Mock(origin=origin)
        result = {"id": 19, "url": origin + "/gcode-viewer?library_file=19"}
        self.server.printbuddy.verify.return_value = result
        self.assertNotIn("printbuddy", self.request("GET", f"/api/jobs/{identifier}")[1])
        self.assertEqual(self.request("POST", f"/api/jobs/{identifier}/printbuddy", body=b"{}",
                                      headers={"Content-Type": "application/json"}), (200, result))
        self.assertEqual(self.request("GET", f"/api/jobs/{identifier}")[1]["printbuddy"], result)
        self.server.printbuddy.save.assert_not_called()

    def test_printbuddy_save_rejects_pending_job(self):
        identifier = "b" * 32
        folder = self.store.data_dir / identifier
        folder.mkdir()
        (folder / "job.json").write_text(json.dumps({"id": identifier, "status": "processing"}))
        self.server.printbuddy = Mock(origin="http://127.0.0.1:18080")
        self.assertEqual(self.request("POST", f"/api/jobs/{identifier}/printbuddy", body=b"{}",
                                      headers={"Content-Type": "application/json"})[0], 409)
        self.server.printbuddy.save.assert_not_called()

    def test_failed_job_can_retry_with_original_profile(self):
        attempts = [RuntimeError("temporary failure"), {"status": "review_ready", "review": {}}]
        def fake_run(job_dir, source, profile, *, solidcraft, orca, prusa, inspected_mesh, expected_mesh_sha256):
            outcome = attempts.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            self.assertEqual(Path(profile["machine"]).read_text(), '{"name":"example"}')
            (job_dir / "output.gcode").write_text("T0\n", encoding="utf-8")
            return outcome
        with patch("workbench.web.run_job", side_effect=fake_run):
            status, submitted = self.request("POST", "/api/jobs", body=b"model", headers={
                "Content-Type": "application/octet-stream", "X-File-Name": "example.sc", "X-Profile-Id": "example",
            })
            self.assertEqual(status, 202)
            self.wait_for_status(submitted["id"], "failed")
            Path(self.profile_files["machine"]).write_text('{"name":"changed"}', encoding="utf-8")
            self.assertEqual(self.request("POST", f"/api/jobs/{submitted['id']}/retry")[0], 202)
            self.wait_for_status(submitted["id"], "ready")
        self.assertEqual(self.request("POST", f"/api/jobs/{submitted['id']}/retry")[0], 409)

    def test_second_server_cannot_recover_an_active_job_directory(self):
        with self.assertRaisesRegex(RuntimeError, "already in use"):
            JobStore(self.root / "jobs", _load_profiles(self.profile_path), "solidcraft", "orca")

    def test_restart_recovers_published_slice_and_retries_partial_slice(self):
        import hashlib
        completed = self.root / "jobs" / ("a" * 32)
        completed.mkdir()
        output = b"T0\n"
        (completed / "output.gcode").write_bytes(output)
        review = {"artifact": {"sha256": hashlib.sha256(output).hexdigest()}, "review": {"tools": []}}
        (completed / "review.json").write_text(json.dumps(review))
        (completed / "job.json").write_text(json.dumps({"id": "a" * 32, "status": "processing", "created_at": "2026-01-01"}))
        partial = self.root / "jobs" / ("b" * 32)
        partial.mkdir()
        (partial / "output.gcode").write_bytes(b"partial")
        (partial / "source.sc").write_bytes(b"model")
        (partial / "profile.json").write_text(json.dumps({"id": "example", "name": "Example printer", **self.profile_files}))
        (partial / "job.json").write_text(json.dumps({"id": "b" * 32, "status": "processing", "created_at": "2026-01-01"}))
        corrupt = self.root / "jobs" / ("c" * 32)
        corrupt.mkdir()
        (corrupt / "output.gcode").write_bytes(b"partial")
        (corrupt / "review.json").write_text("{broken")
        (corrupt / "job.json").write_text(json.dumps({"id": "c" * 32, "status": "processing", "created_at": "2026-01-01"}))
        self.server.shutdown()
        self.server.server_close()
        self.store.close()
        recovered = JobStore(self.root / "jobs", _load_profiles(self.profile_path), "solidcraft", "orca")
        try:
            self.assertEqual(recovered.get("a" * 32)["status"], "ready")
            self.assertEqual(recovered.get("b" * 32)["status"], "interrupted")
            self.assertEqual(recovered.get("c" * 32)["status"], "interrupted")
            def repaired(job_dir, source, profile, **kwargs):
                (job_dir / "output.gcode").write_bytes(b"new")
                return {"review": {}}
            with patch("workbench.web.run_job", side_effect=repaired):
                recovered.retry("b" * 32)
                recovered.executor.shutdown(wait=True)
            self.assertEqual(recovered.get("b" * 32)["status"], "ready")
            self.assertEqual((partial / "output.gcode").read_bytes(), b"new")
        finally:
            recovered.close()

    def test_setup_reports_missing_tools_without_exposing_paths(self):
        self.store.orca = self.store.prusa = None
        self.store.solidcraft = "/missing/private/cad"
        code, data = self.request("GET", "/api/settings/profiles")
        self.assertEqual(code, 200)
        self.assertEqual(data["solidcraft"], "missing")
        self.assertEqual(data["engines"], [])
        self.assertIn("Other", data["external"])
        self.assertNotIn("/missing/private", str(data))

    def test_sketch_keys_follow_the_maker_and_workspace_across_sessions(self):
        from workbench.web import _recovery_seed
        def session():
            return self.request("GET", "/api/session")[1]

        local = session()["sketch_key"]
        self.assertEqual(len(local), 64)
        self.assertEqual(_recovery_seed(self.store.data_dir), self.server.recovery_seed)
        self.assertEqual((self.store.data_dir / ".sketch-recovery").stat().st_mode & 0o777, 0o600)
        self.server.auth = auth = Mock(issuer="https://issuer.example", client_id="studio")
        auth.role.return_value = "maker"
        auth.subject.return_value = "one"
        first = session()["sketch_key"]
        self.assertNotEqual(first, local)
        auth.subject.return_value = "two"
        self.assertNotEqual(first, session()["sketch_key"])
        auth.subject.return_value = "one"
        self.assertEqual(first, session()["sketch_key"])
        auth.issuer = "https://another.example"
        self.assertNotEqual(first, session()["sketch_key"])
        auth.issuer = "https://issuer.example"
        self.server.recovery_seed = _recovery_seed(self.root)
        self.assertNotEqual(first, session()["sketch_key"])
        auth.role.return_value = "viewer"
        self.assertNotIn("sketch_key", session())
        auth.role.return_value = "maker"
        self.server.recovery_seed = None
        self.assertIsNone(session()["sketch_key"])

    def test_browser_revision_edit_is_available_to_each_maker(self):
        self.assertEqual(self.request("GET", "/api/session")[1]["desktop"], "local")
        self.assertEqual(self.request("GET", "/api/desktop-sessions/active"), (200, {"edit": None}))
        self.server.auth = Mock()
        self.server.desktop_subject = None
        for subject in ("first", "second"):
            self.server.auth.role.return_value = "maker"
            self.server.auth.subject.return_value = subject
            self.assertEqual(self.request("GET", "/api/session")[1]["desktop"], "local")
            self.assertEqual(self.request("GET", "/api/desktop-sessions/active")[0], 200)
        self.server.auth.role.return_value = "viewer"
        self.assertNotIn("desktop", self.request("GET", "/api/session")[1])
        self.assertEqual(self.request("GET", "/api/desktop-sessions/active")[0], 403)

    def test_shared_external_exchange_requires_an_enrolled_subject(self):
        settings = {
            "STUDIO_OIDC_ISSUER": "https://login.example", "STUDIO_OIDC_CLIENT_ID": "studio",
            "STUDIO_OIDC_CLIENT_SECRET_FILE": str(self.root / "oidc-secret"),
            "STUDIO_OIDC_VIEWER_GROUP": "viewers", "STUDIO_OIDC_MAKER_GROUP": "makers",
            "ENMESH_DESKTOP_EXCHANGE": str(self.root / "shared-exchange"),
            "ENMESH_DESKTOP_URL": "https://cad.example", "ENMESH_DESKTOP_SUBJECT": "",
        }
        with patch.dict("os.environ", settings), patch("workbench.web.OIDCAuth"):
            with self.assertRaisesRegex(ValueError, "enroll one OIDC subject"):
                LocalServer(("127.0.0.1", 0), self.store, public_origin="https://studio.example",
                            trusted_proxy="127.0.0.1")

    def test_external_exchange_without_enrollment_denies_makers(self):
        self.server.desktop_url = "https://cad.example"
        self.server.desktop_subject = None
        self.server.auth = Mock()
        self.server.auth.role.return_value = "maker"
        self.server.auth.subject.return_value = "unenrolled"
        self.assertNotIn("desktop", self.request("GET", "/api/session")[1])
        self.assertEqual(self.request("GET", "/api/desktop-sessions/active")[0], 403)

    def test_desktop_sessions_require_the_enrolled_maker(self):
        project, revision, edit = "1" * 32, "2" * 32, "3" * 32
        open_url = f"/api/projects/{project}/revisions/{revision}/desktop"
        status_url = f"/api/desktop-sessions/{edit}"
        self.server.desktop = Mock()
        self.server.desktop.open.return_value = {"id": edit}
        self.server.desktop.status.return_value = {"id": edit, "state": "open"}
        self.server.desktop_url = "https://cad.example"
        self.server.desktop_subject = "enrolled"
        self.server.auth = Mock()
        for role, subject, denied in ((None, None, 401), ("viewer", "enrolled", 403),
                                      ("maker", "other", 403)):
            self.server.auth.role.return_value = role
            self.server.auth.subject.return_value = subject
            self.assertEqual(self.request("POST", open_url, body=b"{}",
                                         headers={"Content-Type": "application/json"})[0], denied)
            self.assertEqual(self.request("GET", status_url)[0], denied)
            self.assertEqual(self.request("GET", "/api/desktop-sessions/active")[0], denied)
            self.assertEqual(self.request("POST", status_url+"/save", body=b"edited")[0], denied)
            self.assertEqual(self.request("POST", status_url+"/close", body=b"{}")[0], denied)
            self.assertNotIn("desktop", self.request("GET", "/api/session")[1])
        self.server.desktop.open.assert_not_called()
        self.server.auth.role.return_value = "maker"
        self.server.auth.subject.return_value = "enrolled"
        self.assertEqual(self.request("GET", "/api/session")[1]["desktop"], "https://cad.example")
        self.assertEqual(self.request("POST", open_url, body=b"{}",
                                     headers={"Content-Type": "application/json"})[0], 201)
        self.server.desktop.open.assert_called_once_with(project, revision, "enrolled")
        self.assertEqual(self.request("GET", status_url)[1]["state"], "open")
        self.server.desktop.status.assert_called_once_with(edit, "enrolled")
        self.server.desktop.submit.return_value = {"state": "saved"}
        self.server.desktop.finish.return_value = {"state": "closed"}
        self.assertEqual(self.request("POST", status_url+"/save", body=b"edited",
                                      headers={"X-Parent": revision})[1]["state"], "saved")
        self.server.desktop.submit.assert_called_once_with(edit, "enrolled", revision, b"edited")
        self.assertEqual(self.request("POST", status_url+"/close", body=b"{}",
                                      headers={"Content-Type": "application/json"})[1]["state"], "closed")
        self.server.desktop.finish.assert_called_once_with(edit, "enrolled")

    def test_proxy_requires_matching_peer_host_and_origin(self):
        self.server.public_origin = "https://studio.example"
        headers = {"Host": "studio.example", "Origin": "https://studio.example", "Content-Type": "application/json"}
        self.server.trusted_proxy = "192.0.2.1"
        self.assertEqual(self.request("GET", "/api/projects", headers=headers)[0], 403)
        self.server.trusted_proxy = "127.0.0.1"
        self.assertEqual(self.request("POST", "/api/projects", body=b"{}", headers=headers)[0], 201)
        self.assertEqual(self.request("POST", "/api/projects", body=b"{}", headers={**headers, "Origin": "https://other.example"})[0], 403)

    def test_origin_host_and_upload_limits(self):
        self.assertEqual(self.request("GET", "/api/profiles")[0], 200)
        self.assertEqual(self.request("GET", "/", headers={"Host": "external.example"})[0], 403)
        common = {"Content-Type": "application/octet-stream", "X-File-Name": "example.sc", "X-Profile-Id": "example"}
        self.assertEqual(self.request("POST", "/api/jobs", body=b"model", headers={**common, "Origin": "https://external.example"})[0], 403)
        self.assertEqual(self.request("POST", "/api/jobs", body=b"model", headers={**common, "X-File-Name": "../example.sc"})[0], 400)
        self.assertEqual(self.request("POST", "/api/jobs", body=b"model", headers={**common, "X-Profile-Id": "unknown"})[0], 400)

    def test_oidc_session_enforces_viewer_and_maker_roles(self):
        class Auth:
            def __init__(self):
                self.logged_out = []

            def role(self, session):
                return {"viewer": "viewer", "maker": "maker"}.get(session)

            def logout(self, session):
                self.logged_out.append(session)

        auth = Auth()
        self.server.auth = auth
        headers = {"Cookie": "__Host-enmesh-session=viewer"}
        self.assertEqual(self.request("GET", "/api/session")[0], 401)
        self.assertEqual(self.request("GET", "/api/profiles")[0], 401)
        self.assertEqual(self.request("GET", "/api/jobs")[0], 401)
        self.assertEqual(self.request("GET", "/api/projects")[0], 401)
        self.assertEqual(self.request("GET", "/api/assistant")[0], 401)
        self.assertEqual(self.request("GET", "/api/session", headers=headers),
                         (200, {"role": "viewer", "oidc": True}))
        self.assertEqual(self.request("GET", "/api/profiles", headers=headers)[0], 200)
        self.assertEqual(self.request("POST", "/api/projects", body=b"{}", headers={**headers, "Content-Type": "application/json"})[0], 403)
        maker = {"Cookie": "__Host-enmesh-session=maker", "Content-Type": "application/json"}
        self.assertEqual(self.request("POST", "/api/projects", body=b"{}", headers=maker)[0], 201)
        project_id = self.server.projects.create()["id"]
        runs = f"/api/projects/{project_id}/runs"
        self.assertEqual(self.request("GET", runs + "/latest")[0], 401)
        self.assertEqual(self.request("GET", runs + "/latest", headers=headers), (200, None))
        self.assertEqual(self.request("POST", runs, headers=headers, body=b"{}")[0], 403)
        self.assertEqual(self.request("POST", "/api/manual/preview", headers=headers, body=b"{}")[0], 403)
        self.assertEqual(self.request("POST", "/api/manual/preview", body=b"{}")[0], 401)
        self.assertEqual(self.request("POST", "/api/manual/suggestions", headers=headers, body=b"{}")[0], 403)
        self.assertEqual(self.request("POST", "/api/manual/suggestions", body=b"{}")[0], 401)
        drafts = f"/api/projects/{project_id}/drafts/review"
        self.assertEqual(self.request("POST", drafts, headers=headers, body=b"{}")[0], 403)
        self.assertEqual(self.request("POST", drafts, body=b"{}")[0], 401)
        manual = json.dumps({"request_id": "sketch", "revision_id": None, "expected_head": None,
                             "manual": {"version": 1, "name": "Plate", "variables": {}, "features": []}}).encode()
        self.assertEqual(self.request("POST", runs, headers={**headers, "Content-Type": "application/json"},
                                      body=manual)[0], 403)
        self.assertEqual(self.request("POST", runs, headers=maker, body=manual)[0], 400)
        with patch.dict("os.environ", {"STUDIO_SOLIDCRAFT_BIN": "/definitely/missing/solidcraft-cli"}):
            self.assertEqual(self.request("POST", runs, headers=maker,
                             body=json.dumps({"request_id": "qa", "revision_id": None, "message": "A part"}).encode())[0], 503)
        self.assertEqual(self.request("POST", "/auth/logout", headers=maker), (200, {"ok": True}))
        self.assertEqual(auth.logged_out, ["maker"])

    def test_access_log_removes_callback_query(self):
        handler = object.__new__(LocalHandler)
        handler.command = "GET"
        handler.path = "/auth/callback?code=private-code&state=private-state"
        handler.log_message = Mock()
        handler.log_request(302)
        logged = str(handler.log_message.call_args)
        self.assertIn("/auth/callback", logged)
        self.assertNotIn("private-code", logged)
        self.assertNotIn("private-state", logged)


if __name__ == "__main__":
    unittest.main()
