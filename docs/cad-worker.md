# Operate the SolidCraft CAD worker

Enmesh Studio runs CAD builds and inspections through `workbench/cad_worker/solidcraft.py`. Each build checks a declarative JSON command list (`{"commands": [...]}`) and runs `solidcraft-cli` in an isolated temporary directory without Python code execution.

## How local resolution works

The worker looks for a SolidCraft executable in this order:

1. An explicit `--solidcraft` CLI argument or `STUDIO_SOLIDCRAFT_BIN` environment variable.
2. `solidcraft-cli` or `solidcraft` on `PATH`.
3. A cached CLI binary under `~/Library/Caches/solidcraft/cli/*/solidcraft-cli` or `~/.cache/solidcraft/cli/*/solidcraft-cli`.
4. `uvx solidcraft` on `PATH`.

Subprocess execution scrubs keys matching `KEY`, `SECRET`, `TOKEN`, or `PASSWORD` so `OPENAI_API_KEY` and `TYPESAFE_API_KEY` never reach the CAD process.

## CAD commands and solid measurements

Before spawning `solidcraft-cli`, `validate_program_json` enforces these rules:

- The script is a JSON object with only the `commands` key (`1` to `256` steps, `<= 64 KiB`).
- Every step has only `command` and `params`.
- Commands starting with `file.`, `app.`, `window.`, `ui.`, `plugin.`, `shell.`, `system.`, `os.`, or `mcp.` are rejected.

Each build writes `model.sc`, `model.stl`, and `model.step`.
Studio requires a closed solid with positive volume and valid bounds for each body.
Saved revisions require one solid.
An external client can explicitly build a plate with up to 256 bodies.
The worker measures the bounds and the sum of the volumes before it exports the plate.
The worker uses a fixed path for individual exports.
Clients cannot supply file commands.

Run the worker tests from the checkout root:

```sh
python3 -m unittest discover -s tests -p 'test_cad*.py'
```

## Connect to a hosted SolidCraft service

Enmesh Studio can send CAD builds to another host over HTTPS Model Context Protocol (MCP). Start the local worker on the CAD host and issue a TLS certificate. Mount a shared bearer token of at least 32 characters outside the repository:

```sh
STUDIO_CAD_MCP_TOKEN_FILE=/run/secrets/cad-token \
python3 -m workbench.cad_worker.mcp_server --listen 0.0.0.0 --port 8766 \
  --cert /run/tls/service.crt --key /run/tls/service.key
```

If the binary sits outside `PATH`, pass `--solidcraft /path/to/solidcraft-cli`. Set `STUDIO_CAD_MCP_URL` to the HTTPS `/mcp` URL and set `STUDIO_CAD_MCP_TOKEN_FILE` on the web server. If your server uses a private certificate authority, set `STUDIO_CAD_MCP_CA_FILE`.

In Settings, select Hosted SolidCraft over MCP.
Click Test and save.
Studio tests TLS, bearer authentication, the protocol version and both tools.

## Use an external MCP client

Use the HTTPS service above with a client that supports Streamable HTTP and structured results.
The service accepts POST requests at `/mcp` and uses protocol version `2025-06-18`.
It does not keep sessions or stream events.

1. Give the client a trusted certificate chain for the service.
2. Load the shared token from a secret file outside the repository.
3. Send `Authorization: Bearer <token>` on every request.
4. Send JSON with `Content-Type: application/json`.
5. Call `initialize`, send `notifications/initialized`, then call `tools/list`.
6. Send `MCP-Protocol-Version: 2025-06-18` after initialization.

The service rejects browser requests with an `Origin` header.
Anyone with the token can run CAD operations.
Restrict access to trusted clients.
If a token leaks, replace the file on both hosts and restart the service.
The service writes JSON audit events to standard error.
Each event includes the time, method, tool, HTTP status and outcome.
The log omits tokens, request IDs, arguments and model data.
The shared token cannot identify individual users.

Pass this example as the parameters for `tools/call` to build two bodies.

```json
{
  "name": "solidcraft_build_revision",
  "arguments": {
    "parent": null,
    "selection": "plate",
    "checks": [],
    "program": "{\"commands\":[{\"command\":\"solid.box\",\"params\":{\"length\":10,\"width\":10,\"height\":10}},{\"command\":\"solid.box\",\"params\":{\"length\":20,\"width\":10,\"height\":10,\"center\":[40,5,5]}}]}"
  }
}
```

Read `result.isError` before you use `result.structuredContent`.
A successful build returns a base64 document, mesh, inspection report and optional STEP file.
For an edit, pass the previous `document` as `parent`.
Set `parent_format` to `sc`, `step` or `stp` to match the input.

Call `solidcraft_inspect_document` with the base64 document as `parent`.
For an assembly, the first call returns `report.bodies` without a mesh.
Each entry includes an ID, name and measurements.
Use the same document for the next call.
Set `selection` to a returned ID such as `body:2` or to `plate` for all bodies.
Read the base64 STL from `mesh`.
After an edit, inspect the new document before you select a body.
