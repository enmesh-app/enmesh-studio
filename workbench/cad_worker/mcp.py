"""Stateless MCP client for an operator-configured SolidCraft CAD service."""

import base64
import http.client
import json
import os
import ssl
from pathlib import Path
from urllib.parse import urlsplit

from .solidcraft import CadStepError
from . import MAX_DOCUMENT, MAX_PROGRAM, MAX_REPLY, MAX_REQUEST, SUPPORTED_DOCUMENT_SUFFIXES, CadWorkerError, SolidCraftWorker

VERSION = "2025-06-18"
TOOLS = {"build": "solidcraft_build_revision", "inspect": "solidcraft_inspect_document"}


def token():
    path = os.environ.get("STUDIO_CAD_MCP_TOKEN_FILE")
    if not path:
        raise CadWorkerError("Configure the SolidCraft MCP token file.")
    try:
        value = Path(path).read_text().strip()
    except OSError:
        raise CadWorkerError("Cannot read the SolidCraft MCP token file.") from None
    if not 32 <= len(value) <= 4096 or not value.isascii() or not all(
            c.isalnum() or c in "-._~+/=" for c in value):
        raise CadWorkerError("The SolidCraft MCP token file must contain a bearer token of at least 32 characters.")
    return value


class HostedSolidCraft(SolidCraftWorker):
    def __init__(self):
        super().__init__()
        self.endpoint = urlsplit(os.environ.get("STUDIO_CAD_MCP_URL", ""))
        if (self.endpoint.scheme != "https" or not self.endpoint.hostname or self.endpoint.username is not None
                or self.endpoint.password is not None or self.endpoint.query or self.endpoint.fragment):
            raise CadWorkerError("Configure an HTTPS SolidCraft MCP URL on the server.")

    def _rpc(self, method, params, request_id=1):
        body = {"jsonrpc": "2.0", "method": method, "params": params}
        if request_id is not None:
            body["id"] = request_id
        raw = json.dumps(body, separators=(",", ":")).encode()
        if len(raw) > MAX_REQUEST:
            raise CadWorkerError("CAD request exceeds the limit")
        try:
            context = ssl.create_default_context(cafile=os.environ.get("STUDIO_CAD_MCP_CA_FILE"))
            conn = http.client.HTTPSConnection(self.endpoint.hostname, self.endpoint.port, context=context,
                                               timeout=320 if method == "tools/call" else 8)
            try:
                conn.request("POST", self.endpoint.path or "/", raw, headers={
                    "Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                    "MCP-Protocol-Version": VERSION, "Authorization": "Bearer " + token()})
                response = conn.getresponse()
                if request_id is None and response.status == 202:
                    return None
                if response.status != 200:
                    raise CadWorkerError(f"SolidCraft MCP returned HTTP {response.status}.")
                data = response.read(MAX_REPLY + 1)
            finally:
                conn.close()
            if len(data) > MAX_REPLY:
                raise CadWorkerError("SolidCraft MCP response exceeds the limit.")
            result = json.loads(data)
            if not isinstance(result, dict) or result.get("jsonrpc") != "2.0" or result.get("id") != request_id or not isinstance(result.get("result"), dict):
                raise CadWorkerError("SolidCraft MCP returned an invalid response.")
            return result["result"]
        except (OSError, http.client.HTTPException, ValueError):
            raise CadWorkerError("Cannot connect to the configured SolidCraft MCP service.") from None

    def _initialize(self):
        hello = self._rpc("initialize", {"protocolVersion": VERSION, "capabilities": {},
                                         "clientInfo": {"name": "enmesh-studio", "version": "1"}})
        if hello.get("protocolVersion") != VERSION or "tools" not in hello.get("capabilities", {}):
            raise CadWorkerError("The SolidCraft MCP service uses an incompatible protocol.")
        self._rpc("notifications/initialized", {}, None)

    def check_ready(self):
        self._initialize()
        tools = self._rpc("tools/list", {}).get("tools", [])
        if not set(TOOLS.values()) <= {tool.get("name") for tool in tools if isinstance(tool, dict)}:
            raise CadWorkerError("The MCP service needs the SolidCraft build and inspection tools.")
        return "hosted-mcp"

    @staticmethod
    def _parent_payload(parent: Path | None) -> tuple[str | None, str | None]:
        if parent is None:
            return None, None
        doc = Path(parent)
        if doc.is_symlink() or not doc.is_file():
            raise CadWorkerError("Parent SolidCraft document is unavailable")
        suffix = doc.suffix.lower()
        if suffix not in SUPPORTED_DOCUMENT_SUFFIXES:
            raise CadWorkerError("Unsupported CAD document format.")
        data = doc.read_bytes()
        if not 0 < len(data) <= MAX_DOCUMENT:
            raise CadWorkerError("Parent SolidCraft document exceeds 32 MiB")
        return base64.b64encode(data).decode("ascii"), suffix.lstrip(".")

    def _request(self, payload):
        self._initialize()
        arguments = dict(payload)
        name = TOOLS[arguments.pop("operation")]
        result = self._rpc("tools/call", {"name": name, "arguments": arguments})
        answer = result.get("structuredContent")
        if result.get("isError") or not isinstance(answer, dict) or not answer.get("ok"):
            message = answer.get("error") if isinstance(answer, dict) else None
            if name == TOOLS["build"] and isinstance(answer, dict):
                detail = answer.get("step_error", message)
                if isinstance(detail, dict):
                    raise CadStepError.from_detail(detail)
            raise CadWorkerError(str(message or "Hosted SolidCraft could not finish the CAD operation.")[:500])
        return answer

    def inspect(self, parent: Path) -> dict:
        encoded, fmt = self._parent_payload(parent)
        return self._request({"operation": "inspect", "parent": encoded, "parent_format": fmt})["report"]

    def export_mesh(self, parent: Path, output: Path, *, selection: str | None = None) -> dict:
        encoded, fmt = self._parent_payload(parent)
        payload = {"operation": "inspect", "parent": encoded, "parent_format": fmt}
        if selection is not None:
            payload["selection"] = selection
        answer = self._request(payload)
        report = answer.get("report")
        if not isinstance(report, dict) or report.get("selection") != selection:
            raise CadWorkerError("Hosted CAD did not confirm the selected body or plate.")
        if selection is None and len(report.get("bodies", [])) > 1:
            raise CadWorkerError("Choose a body or plate before slicing an assembly.")
        try:
            mesh = base64.b64decode(answer["mesh"], validate=True)
        except (KeyError, ValueError) as error:
            raise CadWorkerError("CAD inspector returned an invalid mesh") from error
        if not mesh or len(mesh) > MAX_DOCUMENT:
            raise CadWorkerError("CAD inspector mesh exceeds 32 MiB")
        target = Path(output)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_symlink():
            raise CadWorkerError("CAD mesh path is a symlink")
        target.write_bytes(mesh)
        return answer["report"]

    def build(self, program: str, parent: Path | None, output: Path, checks: list) -> dict:
        encoded_program = program.encode("utf-8")
        if not encoded_program or len(encoded_program) > MAX_PROGRAM:
            raise CadWorkerError("CAD program must be between 1 byte and 64 KiB")
        if not isinstance(checks, list) or len(checks) > 32:
            raise CadWorkerError("Too many dimension checks")
        parent_b64, parent_fmt = self._parent_payload(parent)
        payload = {"operation": "build", "program": program, "parent": parent_b64, "checks": checks}
        if parent_fmt is not None:
            payload["parent_format"] = parent_fmt
        answer = self._request(payload)
        folder = Path(output)
        folder.mkdir(parents=True, exist_ok=True)
        for field, filename in (("document", "model.sc"), ("mesh", "model.stl")):
            try:
                raw = base64.b64decode(answer[field], validate=True)
            except (KeyError, ValueError) as error:
                raise CadWorkerError("CAD worker returned an invalid artifact") from error
            if len(raw) > MAX_DOCUMENT:
                raise CadWorkerError("CAD worker artifact exceeds 32 MiB")
            target = folder / filename
            if target.is_symlink():
                raise CadWorkerError("CAD output path is a symlink")
            target.write_bytes(raw)
        if isinstance(answer.get("step"), str):
            try:
                step_raw = base64.b64decode(answer["step"], validate=True)
            except ValueError as error:
                raise CadWorkerError("CAD worker returned an invalid STEP artifact") from error
            if 0 < len(step_raw) <= MAX_DOCUMENT:
                step_target = folder / "model.step"
                if step_target.is_symlink():
                    raise CadWorkerError("CAD output path is a symlink")
                step_target.write_bytes(step_raw)
        return answer["report"]


HostedFreeCAD = HostedSolidCraft
