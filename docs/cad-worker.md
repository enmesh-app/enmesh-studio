# Operate the SolidCraft CAD worker

Enmesh Studio runs CAD builds and inspections through `workbench/cad_worker/solidcraft.py`. Each build checks a declarative JSON command list (`{"commands": [...]}`) and runs `solidcraft-cli` in an isolated temporary directory without Python code execution.

## How local resolution works

The worker looks for a SolidCraft executable in this order:

1. An explicit `--solidcraft` CLI argument or `STUDIO_SOLIDCRAFT_BIN` environment variable.
2. `solidcraft-cli` or `solidcraft` on `PATH`.
3. A cached CLI binary under `~/Library/Caches/solidcraft/cli/*/solidcraft-cli` or `~/.cache/solidcraft/cli/*/solidcraft-cli`.
4. `uvx solidcraft` on `PATH`.

Subprocess execution scrubs keys matching `KEY`, `SECRET`, `TOKEN`, or `PASSWORD` so `OPENAI_API_KEY` and `TYPESAFE_API_KEY` never reach the CAD process.

## Script screening, single-solid gate, and checks

Before spawning `solidcraft-cli`, `validate_program_json` enforces these rules:

- The script is a JSON object with only the `commands` key (`1` to `256` steps, `<= 64 KiB`).
- Every step has only `command` and `params`.
- Commands starting with `file.`, `app.`, `window.`, `ui.`, `plugin.`, `shell.`, `system.`, `os.`, or `mcp.` are rejected.

Each build writes `model.sc`, `model.stl`, and `model.step`. `solidcraft eval` runs afterward to check `body_count == 1`, `closed == true`, and `volume_mm3 > 0`. `workbench/cad_worker/measurements.py` evaluates `extent`, `feature_extent`, `material_span`, and `void_span` checks against the exported STL mesh and parameters.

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

In Settings, select **Hosted SolidCraft over MCP** and click **Test and save**. Studio checks TLS, bearer authentication, MCP version `2025-06-18`, and both tools (`solidcraft_build_revision` and `solidcraft_inspect_document`). Build accepts `program`, `checks`, and optional `parent` (`.sc`, `.step`, or `.stp`). Build returns base64 `.sc`, `.stl`, optional `.step`, and the inspection report.
