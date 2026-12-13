"""Serve the local SolidCraft CAD worker as two stateless MCP tools over HTTPS."""

import argparse
import base64
import hmac
import json
import re
import socket
import ssl
import sys
import tempfile
import time
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .solidcraft import CadStepError
from . import CadWorkerError, MAX_DOCUMENT, MAX_REQUEST, SolidCraftWorker, SUPPORTED_DOCUMENT_SUFFIXES
from .mcp import TOOLS, VERSION, token

PARENT = {"type": ["string", "null"], "description": "Base64 SolidCraft (.sc) or STEP document"}
DESCRIPTIONS = {
    "build": "Run a SolidCraft JSON command program. Set selection to plate for a multi-body design.",
    "inspect": "List body IDs and measurements. Select a body ID or plate for an assembly mesh.",
}
SCHEMAS = {
    "build": {
        "required": ["parent", "program", "checks"],
        "properties": {
            "parent": PARENT,
            "parent_format": {"type": ["string", "null"], "enum": ["sc", "step", "stp", None]},
            "program": {"type": "string"},
            "checks": {"type": "array", "maxItems": 32, "items": {"type": "object"}},
            "selection": {"type": "string", "enum": ["plate"]},
        },
    },
    "inspect": {
        "required": ["parent"],
        "properties": {
            "selection": {"type": "string", "pattern": "^(plate|body:[1-9][0-9]{0,2})$"},
            "parent": {"type": "string", "description": "Base64 SolidCraft (.sc) or STEP document"},
            "parent_format": {"type": ["string", "null"], "enum": ["sc", "step", "stp", None]},
        },
    },
}


def _valid_args(op, args):
    schema = SCHEMAS[op]
    if not isinstance(args, dict) or not set(schema["required"]) <= set(args) <= set(schema["properties"]):
        return False
    if args.get("parent_format") not in (None, "sc", "step", "stp"):
        return False
    if not isinstance(args["parent"], str) and not (op == "build" and args["parent"] is None):
        return False
    if op == "build":
        return (isinstance(args["program"], str) and isinstance(args["checks"], list)
                and len(args["checks"]) <= 32 and all(isinstance(check, dict) and isinstance(check.get("axis", ""), str)
                                                   for check in args["checks"])
                and args.get("selection", "plate") == "plate")
    return ("selection" not in args or isinstance(args["selection"], str)
            and re.fullmatch(schema["properties"]["selection"]["pattern"], args["selection"]) is not None)


def _decode_parent(encoded: object, fmt: object) -> tuple[bytes, str]:
    if not isinstance(encoded, str) or not encoded:
        raise CadWorkerError("Document payload is required")
    try:
        raw = base64.b64decode(encoded, validate=True)
    except ValueError as error:
        raise CadWorkerError("Document encoding is invalid") from error
    if not 0 < len(raw) <= MAX_DOCUMENT:
        raise CadWorkerError("Document exceeds 32 MiB")
    ext = "." + str(fmt).lower().lstrip(".") if fmt else ".sc"
    if ext not in SUPPORTED_DOCUMENT_SUFFIXES:
        raise CadWorkerError("Unsupported document format")
    return raw, ext


def _execute_local(worker: SolidCraftWorker, op: str, args: dict) -> dict:
    with tempfile.TemporaryDirectory(prefix="enmesh-mcp-") as temp:
        root = Path(temp)
        parent_path = None
        if args.get("parent") is not None:
            raw, ext = _decode_parent(args["parent"], args.get("parent_format"))
            parent_path = root / ("parent" + ext)
            parent_path.write_bytes(raw)
        if op == "inspect":
            if parent_path is None:
                raise CadWorkerError("Inspection needs a document")
            mesh_path = root / "model.stl"
            if "selection" not in args:
                report = worker.inspect_document(parent_path, single_mesh=mesh_path)
                if len(report["bodies"]) > 1:
                    return {"ok": True, "report": report}
            else:
                report = worker.export_mesh(parent_path, mesh_path, selection=args["selection"])
            return {
                "ok": True,
                "report": report,
                "mesh": base64.b64encode(mesh_path.read_bytes()).decode("ascii"),
            }
        out_dir = root / "out"
        report = worker.build(args["program"], parent_path, out_dir, args["checks"], selection=args.get("selection"))
        response = {
            "ok": True,
            "report": report,
            "document": base64.b64encode((out_dir / "model.sc").read_bytes()).decode("ascii"),
            "mesh": base64.b64encode((out_dir / "model.stl").read_bytes()).decode("ascii"),
        }
        step_file = out_dir / "model.step"
        if step_file.is_file():
            response["step"] = base64.b64encode(step_file.read_bytes()).decode("ascii")
        return response


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(30)

    def log_message(self, *args):
        # The default access log includes untrusted paths and query strings.
        pass

    def do_GET(self):
        self.respond(405 if self.path == "/mcp" else 404)

    def respond(self, status, body=None):
        failed = body and ("error" in body or body.get("result", {}).get("isError"))
        event = {"event": "cad_mcp", "time": int(time.time()), "status": status,
                 "method": getattr(self, "method", "unknown"), "tool": getattr(self, "tool", None),
                 "outcome": "denied" if status == 403 else "error" if status >= 400 or failed else "ok"}
        print(json.dumps(event), file=sys.stderr, flush=True)
        data = json.dumps(body, separators=(",", ":")).encode() if body is not None else b""
        self.send_response(status)
        if status == 405:
            self.send_header("Allow", "POST")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if self.path != "/mcp":
            return self.respond(404)
        auth = self.headers.get("Authorization", "")
        if ("Origin" in self.headers or len(self.headers.get_all("Authorization", [])) != 1
                or not hmac.compare_digest(auth.encode(), self.server.authorization)):
            return self.respond(403)
        if "Transfer-Encoding" in self.headers or len(self.headers.get_all("Content-Length", [])) != 1:
            return self.respond(400)
        if self.headers.get_content_type() != "application/json":
            return self.respond(415)
        if self.headers.get("MCP-Protocol-Version", VERSION) != VERSION:
            return self.respond(400)
        if not self.server.slots.acquire(blocking=False):
            return self.respond(503)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_REQUEST:
                return self.respond(413)
            raw = self.rfile.read(length)
            if len(raw) != length:
                return self.respond(400)
            packet = json.loads(raw)
            if not isinstance(packet, dict) or packet.get("jsonrpc") != "2.0":
                return self.respond(400)
            method = packet.get("method")
            if method in ("initialize", "notifications/initialized", "ping", "tools/list", "tools/call"):
                self.method = method
            if method == "notifications/initialized" and "id" not in packet:
                return self.respond(202)
            rid = packet.get("id")
            if type(rid) not in (str, int):
                return self.respond(400)
            reply = {"jsonrpc": "2.0", "id": rid}
            if method == "initialize":
                reply["result"] = {"protocolVersion": VERSION, "capabilities": {"tools": {}},
                                   "serverInfo": {"name": "enmesh-solidcraft", "version": "1"}}
            elif method == "ping":
                reply["result"] = {}
            elif method == "tools/list":
                self.server.worker.check_ready()
                reply["result"] = {"tools": [
                    {"name": name, "description": DESCRIPTIONS[op], "inputSchema": {"type": "object", "properties": SCHEMAS[op]["properties"],
                     "required": SCHEMAS[op]["required"], "additionalProperties": False}}
                    for op, name in TOOLS.items()]}
            elif method == "tools/call":
                params = packet.get("params")
                if not isinstance(params, dict):
                    return self.respond(400)
                op = next((op for op, name in TOOLS.items() if name == params.get("name")), None)
                args = params.get("arguments")
                self.tool = TOOLS.get(op)
                if not op or not _valid_args(op, args):
                    reply["error"] = {"code": -32602, "message": "Invalid CAD tool or arguments"}
                else:
                    try:
                        if hasattr(self.server.worker, "_request"):
                            value = self.server.worker._request({"operation": op, **args})
                        else:
                            value = _execute_local(self.server.worker, op, args)
                    except CadWorkerError as exc:
                        value = {"ok": False, "error": str(exc)[:500]}
                        if isinstance(exc, CadStepError):
                            value["step_error"] = {"command": exc.command, "error": exc.error, "step": exc.step}
                    reply["result"] = {"content": [{"type": "text", "text": "CAD operation finished."}],
                                       "structuredContent": value, "isError": not value["ok"]}
            else:
                reply["error"] = {"code": -32601, "message": "Method not found"}
            self.respond(200, reply)
        except (ValueError, RecursionError, OverflowError, socket.timeout):
            self.respond(400)
        except CadWorkerError:
            self.respond(503)
        finally:
            self.server.slots.release()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--listen", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--cert", required=True)
    parser.add_argument("--key", required=True)
    parser.add_argument("--solidcraft", help="Path or command for solidcraft-cli")
    args = parser.parse_args()
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(args.cert, args.key)
    with ThreadingHTTPServer((args.listen, args.port), Handler) as server:
        server.authorization = ("Bearer " + token()).encode()
        server.worker = SolidCraftWorker.from_env(args.solidcraft)
        server.slots = threading.BoundedSemaphore(2)
        server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
        server.serve_forever()


if __name__ == "__main__":
    main()
