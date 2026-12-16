"""Publish a reviewed revision bundle natively to an Enmesh Hub workspace."""

from __future__ import annotations

import json
import re
import time
import uuid
from pathlib import Path
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
SAFE_FILENAME_RE = re.compile(r"[A-Za-z0-9._-]+")
IDEMPOTENCY_SEGMENT_RE = re.compile(r"[A-Za-z0-9._-]+")
MODEL_PATH_RE = re.compile(r"/models/[0-9a-fA-F-]+")
RETRYABLE_STATUS_CODES = frozenset({408, 429, 502, 503, 504})


class EnmeshHubError(RuntimeError):
    pass


class EnmeshHubRejected(EnmeshHubError):
    pass


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def hub_origin(value: str, *, allow_loopback: bool = True) -> str:
    parsed = urlsplit(value)
    loopback = allow_loopback and parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost")
    if (
        not (parsed.scheme == "https" or loopback)
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or any(c.isspace() or c == "\\" for c in value)
        or value != f"{parsed.scheme}://{parsed.netloc}"
    ):
        raise ValueError("Enmesh Hub needs an exact HTTPS origin or a local loopback origin.")
    return value


class EnmeshHub:
    def __init__(
        self,
        origin: str,
        token_file: str,
        public_origin: str | None = None,
        *,
        opener=None,
    ):
        self.origin = hub_origin(origin)
        self.public_origin = hub_origin(public_origin or origin)
        self.token_file = Path(token_file)
        self.opener = opener if opener is not None else build_opener(_NoRedirect())

    def _read_token(self) -> str:
        try:
            token = self.token_file.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeError):
            raise EnmeshHubError("The Enmesh Hub credential is unavailable.") from None
        if not re.fullmatch(r"enm_[A-Za-z0-9._~-]+", token):
            raise EnmeshHubError("The Enmesh Hub credential is invalid.")
        return token

    @staticmethod
    def build_idempotency_key(project_id: str, revision_id: str) -> str:
        for label, value in (("project_id", project_id), ("revision_id", revision_id)):
            if not isinstance(value, str) or ".." in value or not IDEMPOTENCY_SEGMENT_RE.fullmatch(value):
                raise ValueError(f"Invalid {label} for Enmesh Hub idempotency key.")
        return f"enmesh-rev:{project_id}:{revision_id}"

    @staticmethod
    def _build_multipart(metadata: dict[str, Any], files: list[tuple[str, str, bytes]]) -> tuple[str, bytes]:
        if not files or len(files) > 32:
            raise EnmeshHubError("Revision bundle must include between 1 and 32 files.")
        boundary = "enmesh-" + uuid.uuid4().hex
        parts: list[bytes] = []

        meta_bytes = json.dumps(metadata, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        parts.append(
            (
                f"--{boundary}\r\n"
                'Content-Disposition: form-data; name="metadata"\r\n'
                "Content-Type: application/json\r\n\r\n"
            ).encode("utf-8")
            + meta_bytes
            + b"\r\n"
        )

        seen_filenames: set[str] = set()
        for field_name, filename, content in files:
            if not SAFE_FILENAME_RE.fullmatch(field_name):
                raise EnmeshHubError("Invalid multipart field name for revision bundle.")
            if not filename or not SAFE_FILENAME_RE.fullmatch(filename) or filename.startswith(".") or ".." in filename:
                raise EnmeshHubError(f"Invalid revision artifact filename: {filename!r}")
            lower = filename.lower()
            if lower in seen_filenames:
                raise EnmeshHubError(f"Duplicate artifact filename: {filename}")
            seen_filenames.add(lower)
            if not isinstance(content, (bytes, bytearray)) or not 0 < len(content) <= MAX_FILE_BYTES:
                raise EnmeshHubError(f"Artifact {filename} is empty or exceeds 64 MiB.")

            content_type = "application/json" if lower.endswith(".json") else "application/octet-stream"
            parts.append(
                (
                    f"--{boundary}\r\n"
                    f'Content-Disposition: form-data; name="{field_name}"; filename="{filename}"\r\n'
                    f"Content-Type: {content_type}\r\n\r\n"
                ).encode("utf-8")
                + bytes(content)
                + b"\r\n"
            )

        parts.append(f"--{boundary}--\r\n".encode("utf-8"))
        return f"multipart/form-data; boundary={boundary}", b"".join(parts)

    def _resolve_model_url(self, raw_url: Any) -> str:
        if not isinstance(raw_url, str) or not raw_url:
            raise EnmeshHubError("Enmesh Hub returned an invalid Model Set URL.")
        parsed = urlsplit(raw_url)
        if parsed.scheme or parsed.netloc:
            origin_part = f"{parsed.scheme}://{parsed.netloc}"
            if origin_part not in (self.origin, self.public_origin):
                raise EnmeshHubError("Enmesh Hub returned an untrusted Model Set URL origin.")
        if not MODEL_PATH_RE.fullmatch(parsed.path):
            raise EnmeshHubError("Enmesh Hub returned an invalid Model Set path.")
        return f"{self.public_origin}{parsed.path}"

    def save(
        self,
        *,
        project_id: str,
        project_name: str,
        revision_id: str,
        parent_revision_id: str | None,
        files: list[tuple[str, str, bytes]],
        measurements: list[dict[str, Any]] | None = None,
        checks: list[dict[str, Any]] | None = None,
        dimensions_mm: dict[str, float] | None = None,
        title: str | None = None,
        description: str | None = None,
        tags: list[str] | None = None,
        mark_pending: Callable[[], None] | None = None,
        max_retries: int = 2,
        retry_delay_seconds: float = 0.5,
    ) -> dict[str, Any]:
        token = self._read_token()
        idempotency_key = self.build_idempotency_key(project_id, revision_id)

        metadata: dict[str, Any] = {
            "projectId": project_id,
            "projectName": project_name,
            "revisionId": revision_id,
            "parentRevisionId": parent_revision_id,
            "cadEngine": "solidcraft",
            "measurements": measurements or [],
            "checks": checks or [],
            "tags": tags if tags is not None else ["enmesh-studio"],
        }
        if title:
            metadata["title"] = title
        if description:
            metadata["description"] = description
        if dimensions_mm is not None:
            metadata["dimensionsMm"] = dimensions_mm

        content_type, body = self._build_multipart(metadata, files)
        headers = {
            "Authorization": f"Bearer {token}",
            "Idempotency-Key": idempotency_key,
            "Accept": "application/json",
            "Content-Type": content_type,
        }

        if mark_pending is not None:
            mark_pending()

        last_error: EnmeshHubError | None = None
        for attempt in range(max_retries + 1):
            request = Request(
                self.origin + "/api/v1/ingest/revisions",
                method="POST",
                data=body,
                headers=headers,
            )
            try:
                with self.opener.open(request, timeout=30) as response:
                    if response.status not in (200, 201):
                        raise EnmeshHubError(f"Enmesh Hub returned HTTP {response.status}.")
                    raw = response.read(MAX_RESPONSE_BYTES + 1)
                    if len(raw) > MAX_RESPONSE_BYTES:
                        raise EnmeshHubError("Enmesh Hub's response exceeds the expected size.")
                    return self._parse_response(raw, idempotency_key)
            except HTTPError as exc:
                code = exc.code
                exc.close()
                if 300 <= code < 400:
                    raise EnmeshHubError("Enmesh Hub attempted a disallowed redirect.") from None
                if code in RETRYABLE_STATUS_CODES:
                    last_error = EnmeshHubError(f"Enmesh Hub returned HTTP {code}.")
                elif 400 <= code < 500:
                    raise EnmeshHubRejected(f"Enmesh Hub returned HTTP {code}.") from None
                else:
                    raise EnmeshHubError(f"Enmesh Hub returned HTTP {code}.") from None
            except (OSError, URLError, TimeoutError):
                last_error = EnmeshHubError("Enmesh Hub did not respond.")

            if attempt < max_retries and retry_delay_seconds > 0:
                time.sleep(retry_delay_seconds * (2**attempt))

        assert last_error is not None
        raise last_error

    def _parse_response(self, raw: bytes, expected_idempotency_key: str) -> dict[str, Any]:
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise EnmeshHubError("Enmesh Hub returned invalid JSON.") from None
        if not isinstance(payload, dict):
            raise EnmeshHubError("Enmesh Hub returned an unexpected response.")
        model_set_id = payload.get("modelSetId")
        if not isinstance(model_set_id, str) or not re.fullmatch(r"[0-9a-fA-F-]+", model_set_id):
            raise EnmeshHubError("Enmesh Hub returned an invalid Model Set ID.")
        returned_key = payload.get("idempotencyKey")
        if returned_key != expected_idempotency_key:
            raise EnmeshHubError("Enmesh Hub returned a mismatched idempotency key.")
        files = payload.get("files")
        if not isinstance(files, list):
            raise EnmeshHubError("Enmesh Hub returned an invalid file list.")
        url = self._resolve_model_url(payload.get("modelSetUrl"))
        return {
            "model_set_id": model_set_id,
            "url": url,
            "idempotency_key": expected_idempotency_key,
            "replayed": bool(payload.get("replayed", False)),
            "files": files,
        }
