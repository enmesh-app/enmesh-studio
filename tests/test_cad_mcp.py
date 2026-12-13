import base64
import io
import json
import os
import shutil
import ssl
import subprocess
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock, patch

from workbench.cad_worker import CadWorkerError
from workbench.cad_worker.solidcraft import CadStepError
from workbench.cad_worker.mcp import HostedSolidCraft
from workbench.cad_worker.mcp_server import Handler
from workbench.projects import CadSettings


@unittest.skipUnless(shutil.which("openssl"), "OpenSSL is needed for the TLS test")
class HostedCADTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        cert, key = self.root / "cert", self.root / "key"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                        "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost",
                        "-keyout", str(key), "-out", str(cert)], check=True, capture_output=True)
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.worker = Mock()
        server.authorization = b"Bearer " + b"a" * 32
        server.slots = threading.BoundedSemaphore(1)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert, key)
        server.socket = ctx.wrap_socket(server.socket, server_side=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.worker = server.worker
        secret = self.root / "token"
        secret.write_text("a" * 32)
        env = patch.dict(os.environ, STUDIO_CAD_MCP_URL=f"https://localhost:{server.server_port}/mcp",
                         STUDIO_CAD_MCP_TOKEN_FILE=str(secret), STUDIO_CAD_MCP_CA_FILE=str(cert))
        env.start()
        self.addCleanup(env.stop)

    def test_settings_persist_only_after_success_and_artifacts_round_trip(self):
        settings = CadSettings(self.root)
        self.assertEqual(settings.selected(), "local")
        settings.select("hosted")
        client = CadSettings(self.root).worker()
        self.assertIsInstance(client, HostedSolidCraft)
        self.assertEqual(json.loads(settings.path.read_text()), {"backend": "hosted"})
        b64 = lambda value: base64.b64encode(value).decode()
        self.worker._request.return_value = {"ok": True, "mesh": b64(b"mesh"), "document": b64(b"model"),
                                             "step": b64(b"ISO-10303-21;"), "report": {"checks": []}}
        folder = self.root / "out"
        script = json.dumps({"commands": [{"command": "solid.box", "params": {"length": 10, "width": 10, "height": 5}}]})
        client.build(script, None, folder, [])
        self.assertEqual((folder / "model.sc").read_bytes(), b"model")
        self.assertEqual((folder / "model.step").read_bytes(), b"ISO-10303-21;")
        self.assertEqual(client.inspect(folder / "model.sc"), {"checks": []})
        client.export_mesh(folder / "model.sc", self.root / "export.stl")
        self.assertEqual((self.root / "export.stl").read_bytes(), b"mesh")
        self.assertEqual(self.worker._request.call_args.args[0],
                         {"operation": "inspect", "parent": b64(b"model"), "parent_format": "sc"})

    def test_hosted_build_keeps_structured_step_errors(self):
        self.worker._request.side_effect = CadStepError("solid.fillet", "invalid radius", 2)
        with self.assertRaises(CadStepError) as raised:
            HostedSolidCraft().build("{}", None, self.root / "failed", [])
        error = raised.exception
        self.assertEqual((error.command, error.error, error.step), ("solid.fillet", "invalid radius", 2))

    def test_assembly_and_audit_exclude_private_inputs(self):
        parent = self.root / "part.sc"
        parent.write_bytes(b"private model")
        client = HostedSolidCraft()
        output = self.root / "selected.stl"
        report = {"bodies": [{"id": "body:1"}, {"id": "body:2"}]}
        answer = {"ok": True, "report": report, "mesh": base64.b64encode(b"mesh").decode()}
        self.worker._request.return_value = answer
        with patch("sys.stderr", new_callable=io.StringIO) as audit:
            with self.assertRaisesRegex(CadWorkerError, "Choose a body"):
                client.export_mesh(parent, output)
            with self.assertRaisesRegex(CadWorkerError, "confirm"):
                client.export_mesh(parent, output, selection="body:2")
            self.assertFalse(output.exists())
            report["selection"] = "body:2"
            client.export_mesh(parent, output, selection="body:2")
            self.assertEqual(self.worker._request.call_args.args[0]["selection"], "body:2")
            self.assertEqual(output.read_bytes(), b"mesh")
            with self.assertRaises(CadWorkerError):
                client._rpc("tools/call", {"name": "solidcraft_inspect_document",
                                           "arguments": {"parent": "private model", "selection": ["body:1"]}})
            (self.root / "token").write_text("z" * 32)
            with self.assertRaises(CadWorkerError):
                client.check_ready()
        data = audit.getvalue()
        for secret in ("a" * 32, "z" * 32, "private model", base64.b64encode(parent.read_bytes()).decode()):
            self.assertNotIn(secret, data)
        events = [json.loads(line) for line in data.splitlines()]
        self.assertEqual(events[-1]["outcome"], "denied")
        self.assertEqual(events[-2]["outcome"], "error")
        self.assertTrue(any(e["tool"] == "solidcraft_inspect_document" and e["outcome"] == "ok" for e in events))

    def test_rejected_credential_keeps_previous_selection(self):
        (self.root / "token").write_text("z" * 32)
        settings = CadSettings(self.root)
        with self.assertRaisesRegex(CadWorkerError, "403"):
            settings.select("hosted")
        self.assertEqual(settings.selected(), "local")
        self.worker._request.assert_not_called()
