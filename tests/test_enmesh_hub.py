"""Tests for the native Enmesh Hub revision ingest client."""

import hashlib
import io
import json
import tempfile
import unittest
from email.parser import BytesParser
from email.policy import default as email_default
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from workbench.enmesh_hub import EnmeshHub, EnmeshHubError, EnmeshHubRejected


def _parse_multipart(content_type: str, body: bytes) -> dict[str, tuple[str | None, bytes]]:
    raw = (
        f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8")
        + body
    )
    msg = BytesParser(policy=email_default).parsebytes(raw)
    parsed: dict[str, tuple[str | None, bytes]] = {}
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        filename = part.get_filename()
        payload = part.get_payload(decode=True) or b""
        if name:
            parsed[name] = (filename, payload)
    return parsed


class FakeResponse:
    def __init__(self, status: int, payload: dict):
        self.status = status
        self._body = json.dumps(payload).encode("utf-8")

    def read(self, size: int = -1) -> bytes:
        return self._body[:size] if size >= 0 else self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class EnmeshHubTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.token_file = self.root / "hub.token"
        self.token_file.write_text("enm_test_token_123\n", encoding="utf-8")

    def test_origin_and_token_validation(self):
        with self.assertRaises(ValueError):
            EnmeshHub("http://hub.example.com", str(self.token_file))
        with self.assertRaises(ValueError):
            EnmeshHub("https://hub.example.com/subpath", str(self.token_file))
        hub = EnmeshHub("http://127.0.0.1:3000", str(self.token_file), "https://hub.example.com")
        self.assertEqual(hub.origin, "http://127.0.0.1:3000")
        self.assertEqual(hub.public_origin, "https://hub.example.com")

        bad_token = self.root / "bad.token"
        bad_token.write_text("not-an-enm-token\n", encoding="utf-8")
        bad_hub = EnmeshHub("https://hub.example.com", str(bad_token))
        with self.assertRaisesRegex(EnmeshHubError, "credential is invalid"):
            bad_hub.save(
                project_id="a" * 32,
                project_name="Bracket",
                revision_id="b" * 32,
                parent_revision_id=None,
                files=[("model_sc", "model.sc", b"{}")],
            )

    def test_save_sends_multipart_bundle_and_idempotency_headers(self):
        seen_requests = []

        class FakeOpener:
            def open(self, request, timeout=30):
                seen_requests.append((request.full_url, dict(request.header_items()), request.data))
                return FakeResponse(
                    201,
                    {
                        "idempotencyKey": f"enmesh-rev:{'a' * 32}:{'b' * 32}",
                        "replayed": False,
                        "modelSetId": "123e4567-e89b-12d3-a456-426614174000",
                        "modelSetUrl": "http://127.0.0.1:3000/models/123e4567-e89b-12d3-a456-426614174000",
                        "files": [{"filename": "model.sc"}],
                    },
                )

        hub = EnmeshHub(
            "http://127.0.0.1:3000",
            str(self.token_file),
            public_origin="https://hub.example.com",
            opener=FakeOpener(),
        )
        pending_calls = []
        result = hub.save(
            project_id="a" * 32,
            project_name="Bracket",
            revision_id="b" * 32,
            parent_revision_id="c" * 32,
            files=[
                ("model_sc", "model.sc", b'{"solidcraft":1}'),
                ("model_step", "model.step", b"ISO-10303-21;"),
                ("model_stl", "model.stl", b"solid m\nendsolid m\n"),
                ("program_json", "program.json", b'{"steps":[]}'),
                ("gcode", "enmesh-rev.gcode", b"G1 X1 E1\n"),
            ],
            measurements=[{"name": "width_mm", "valueMm": 40.0}],
            checks=[{"kind": "extent", "passed": True}],
            dimensions_mm={"x": 40.0, "y": 20.0, "z": 10.0},
            title="Bracket v2",
            mark_pending=lambda: pending_calls.append(True),
        )

        self.assertEqual(pending_calls, [True])
        self.assertEqual(result["url"], "https://hub.example.com/models/123e4567-e89b-12d3-a456-426614174000")
        self.assertEqual(len(seen_requests), 1)
        url, headers, body = seen_requests[0]
        lower_headers = {k.lower(): v for k, v in headers.items()}
        self.assertEqual(url, "http://127.0.0.1:3000/api/v1/ingest/revisions")
        self.assertEqual(lower_headers["authorization"], "Bearer enm_test_token_123")
        self.assertEqual(lower_headers["idempotency-key"], f"enmesh-rev:{'a' * 32}:{'b' * 32}")

        parts = _parse_multipart(lower_headers["content-type"], body)
        self.assertEqual(parts["model_sc"], ("model.sc", b'{"solidcraft":1}'))
        self.assertEqual(parts["model_step"], ("model.step", b"ISO-10303-21;"))
        self.assertEqual(parts["model_stl"], ("model.stl", b"solid m\nendsolid m\n"))
        self.assertEqual(parts["program_json"], ("program.json", b'{"steps":[]}'))
        self.assertEqual(parts["gcode"], ("enmesh-rev.gcode", b"G1 X1 E1\n"))
        metadata = json.loads(parts["metadata"][1].decode("utf-8"))
        self.assertEqual(metadata["projectId"], "a" * 32)
        self.assertEqual(metadata["parentRevisionId"], "c" * 32)
        self.assertEqual(metadata["dimensionsMm"], {"x": 40.0, "y": 20.0, "z": 10.0})
        self.assertEqual(metadata["measurements"], [{"name": "width_mm", "valueMm": 40.0}])
        self.assertEqual(metadata["checks"], [{"kind": "extent", "passed": True}])

    def test_redirect_rejection_and_retry_with_identical_key(self):
        attempts = []

        class RedirectOpener:
            def open(self, request, timeout=30):
                raise HTTPError(request.full_url, 302, "Found", {"Location": "https://evil.example/"}, io.BytesIO(b""))

        redirect_hub = EnmeshHub("https://hub.example.com", str(self.token_file), opener=RedirectOpener())
        with self.assertRaisesRegex(EnmeshHubError, "disallowed redirect"):
            redirect_hub.save(
                project_id="a" * 32,
                project_name="Bracket",
                revision_id="b" * 32,
                parent_revision_id=None,
                files=[("model_sc", "model.sc", b"sc")],
                retry_delay_seconds=0,
            )

        class TimeoutThenReplayOpener:
            def open(self, request, timeout=30):
                headers = {k.lower(): v for k, v in request.header_items()}
                attempts.append((headers["idempotency-key"], hashlib.sha256(request.data).hexdigest()))
                if len(attempts) == 1:
                    raise URLError(TimeoutError("timed out"))
                if len(attempts) == 2:
                    raise HTTPError(request.full_url, 503, "Unavailable", {}, io.BytesIO(b""))
                return FakeResponse(
                    200,
                    {
                        "idempotencyKey": headers["idempotency-key"],
                        "replayed": True,
                        "modelSetId": "123e4567-e89b-12d3-a456-426614174000",
                        "modelSetUrl": "/models/123e4567-e89b-12d3-a456-426614174000",
                        "files": [{"filename": "model.sc"}],
                    },
                )

        retry_hub = EnmeshHub("https://hub.example.com", str(self.token_file), opener=TimeoutThenReplayOpener())
        with patch("workbench.enmesh_hub.time.sleep"):
            result = retry_hub.save(
                project_id="a" * 32,
                project_name="Bracket",
                revision_id="b" * 32,
                parent_revision_id=None,
                files=[("model_sc", "model.sc", b"sc")],
                retry_delay_seconds=0.1,
            )
        self.assertTrue(result["replayed"])
        self.assertEqual(len(attempts), 3)
        self.assertEqual(len(set(attempts)), 1)

        class BadRequestOpener:
            def open(self, request, timeout=30):
                raise HTTPError(request.full_url, 422, "Unprocessable", {}, io.BytesIO(b""))

        rejected_hub = EnmeshHub("https://hub.example.com", str(self.token_file), opener=BadRequestOpener())
        with self.assertRaises(EnmeshHubRejected):
            rejected_hub.save(
                project_id="a" * 32,
                project_name="Bracket",
                revision_id="b" * 32,
                parent_revision_id=None,
                files=[("model_sc", "model.sc", b"sc")],
                retry_delay_seconds=0,
            )
