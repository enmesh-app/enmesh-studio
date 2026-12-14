# Configuration and Deployment

## Requirements

- Python 3.11 or later. OIDC sign-in also uses `requirements-oidc.txt`.
- [SolidCraft](cad-worker.md) for builds and mesh export.
- A modern browser.

Studio does not bundle CAD tools, slicers or stock presets.
For [desktop file exchange](design-workspace.md#use-a-desktop-slicer), start Studio without a slicer.

## Install from source

On the server, install Git and Python 3.11 or later.
Clone the repository and enter its directory.

```sh
git clone https://github.com/enmesh-app/enmesh-studio.git
cd enmesh-studio
```

## Server CLI and Profile Files

On the Studio host, run this command from the repository root.
Replace the data path with a private directory.

```bash
python3 -m workbench --data-dir /path/to/jobs --port 8765
```

Pass `--solidcraft /path/to/solidcraft-cli` or set `STUDIO_SOLIDCRAFT_BIN` to override CLI auto-discovery.

Keep `--data-dir` outside the repository and include it in backups. It stores saved printer profiles, revisions, and job snapshots. Requests to `/health` return service health.

## Local slicers

Add one or both slicers to the server command.
Use a separate profile ID for each printer and slicer combination.
Studio keeps existing OrcaSlicer jobs and profiles.
If you remove a slicer, restore it before you retry a job that needs it.

### OrcaSlicer

Add `--orca /path/to/OrcaSlicer` to the command.
Use Printer profiles in Studio or add `--profiles /path/to/profiles.json`.
A profile without an engine field uses OrcaSlicer.
This example uses three complete JSON presets.

```json
[
  {
    "id": "example-printer",
    "name": "Example printer",
    "machine": "/path/to/machine.json",
    "process": "/path/to/process.json",
    "filament": "/path/to/filament.json",
    "bed_type": "Textured PEI Plate"
  }
]
```

### PrusaSlicer

Install PrusaSlicer on the Studio host.
Use a trusted configuration for your printer, material and nozzle.
Remove post-processing scripts.
Keep profiles under operator control.
The browser preset editor accepts only OrcaSlicer presets.

With PrusaSlicer 3.0.0-alpha11, use `--save` to export JSON.
Supply the complete configuration for `--load`.
For INI files, your version must accept the file and the same command flags.
Studio uses `--datadir`, `--load`, `--no-binary-gcode`, `--export-gcode` and `--output`.
For other versions, use desktop file exchange.

Save this example as `profiles.json` with your own absolute path.
If you use both engines, add this entry to the same list as the OrcaSlicer profiles.

```json
[
  {
    "id": "prusa-pla",
    "name": "Prusa · PLA",
    "engine": "prusa",
    "config": "/path/to/printer.json"
  }
]
```

From the repository root, start Studio with your own paths.

```bash
python3 -m workbench --data-dir /path/to/jobs --prusa /path/to/prusa-slicer --profiles /path/to/profiles.json
```

For [an assembly](design.md#slice-an-assembly), select one body or the entire plate.

## OrcaSlicer Preset Catalog

Use the JSON catalog from the same release as your installed `OrcaSlicer` binary. Point `--catalog-root` at `resources/profiles` and set `--catalog-version` to that release tag or commit, or set `STUDIO_ORCA_CATALOG_ROOT` and `STUDIO_ORCA_CATALOG_VERSION`.

When an OrcaSlicer package ships compiled `.opc` archives, clone the matching JSON catalog and upstream notices separately (replace `v2.5.3` with your version):

```bash
git clone --depth 1 --branch v2.5.3 --filter=blob:none --no-checkout \
  https://github.com/OrcaSlicer/OrcaSlicer.git orca-catalog
git -C orca-catalog sparse-checkout set --no-cone \
  '/resources/profiles/**/*.json' '/resources/profiles/*.json' '/LICENSE.txt' '/README.md'
git -C orca-catalog checkout --detach v2.5.3

export STUDIO_ORCA_CATALOG_ROOT="$PWD/orca-catalog/resources/profiles"
export STUDIO_ORCA_CATALOG_VERSION=v2.5.3
```

Mount the catalog read-only inside containers. In Printer profiles -> Add profile, browse machines, nozzles, processes, and filaments, or import custom JSON presets.

## Network and Reverse-Proxy Access

By default, Enmesh Studio binds strictly to loopback (`http://127.0.0.1:8765/`). For network access, put an HTTPS reverse proxy in front of the server and set:

- `--listen`: private bind address
- `--public-origin`: public HTTPS browser origin
- `--trusted-proxy`: reverse proxy IP address

Preserve `Host` and `Origin` headers through the proxy.

If OIDC is disabled behind a proxy, the proxy must authenticate every user before forwarding. In non-OIDC mode, Enmesh Studio grants the `maker` role to every accepted request.

## OIDC Sign-In and Roles

Install the optional OIDC packages before enabling OIDC:

```bash
python3 -m pip install -r requirements-oidc.txt
```

Register `https://<your-origin>/auth/callback` with your identity provider (for example Authentik) and set these environment variables:

| Environment Variable | Value |
| :--- | :--- |
| `STUDIO_OIDC_ISSUER` | Provider issuer URL |
| `STUDIO_OIDC_CLIENT_ID` | Registered OIDC client ID |
| `STUDIO_OIDC_CLIENT_SECRET_FILE` | Path to a restricted file holding the client secret |
| `STUDIO_OIDC_VIEWER_GROUP` | Group allowed to read saved designs and jobs |
| `STUDIO_OIDC_MAKER_GROUP` | Group allowed to create designs, use the assistant, and slice |

The `maker` role includes `viewer` access, and users outside both groups cannot enter the studio. Sessions last one hour and inspect ID token group claims at `/auth/login` without storing provider tokens.

## Conversational CAD Assistant

File imports and slicing work without an AI provider. For conversational design, configure [SolidCraft](cad-worker.md) and select one provider on the Studio server.
Choose a model that accepts PNG images and returns JSON from a schema.
Set `STUDIO_AI_PROVIDER` and the matching variables before you start Studio.

| Provider value | Model | API key | API base URL |
| :--- | :--- | :--- | :--- |
| `openai` (default) | `OPENAI_MODEL` defaults to `gpt-6.2-sol` | `OPENAI_API_KEY` | OpenAI Responses |
| `ollama` | `OLLAMA_MODEL` | Optional `OLLAMA_API_KEY` | `OLLAMA_BASE_URL` defaults to `http://127.0.0.1:11434/v1` |
| `openai-compatible` | `OPENAI_COMPATIBLE_MODEL` | Optional `OPENAI_COMPATIBLE_API_KEY` | Set `OPENAI_COMPATIBLE_BASE_URL` |
| `openrouter` | `OPENROUTER_MODEL` | `OPENROUTER_API_KEY` | OpenRouter Chat Completions |
| `anthropic` | `ANTHROPIC_MODEL` | `ANTHROPIC_API_KEY` | Anthropic Messages |
| `gemini` | `GEMINI_MODEL` | `GEMINI_API_KEY` | Gemini generateContent |

Use the model ID without a `models/` prefix for Gemini.
For Ollama or a compatible server, include the API version in the base URL. Studio appends `/chat/completions`.
Use HTTPS for remote servers. Studio also accepts HTTP on loopback. In a container, loopback points to the container itself.

For example, start Ollama with a local vision model. In the terminal that starts Studio, set these variables.
Replace `your-model-tag` with the installed model tag.

```bash
export STUDIO_AI_PROVIDER=ollama
export OLLAMA_MODEL=your-model-tag
```

Studio uses only the selected provider and its key. It follows no redirects and never switches providers on failure.
The provider can receive recent messages, design briefs, earlier command drafts, repair feedback, and monochrome renders.
Studio excludes CAD files, slicer presets, and G-code from these requests.
Decision models have separate controls for visual review and error classification. See [conversational CAD](conversational-cad.md) for the design workflow.

### Initial visual review

For an initial review by a decision model, set these variables on the server.

- `TYPESAFE_API_KEY`: server API key for `https://api.typesafe.ai/v1/systemone` (disabled by default)
- `ENMESH_TYPESAFE_VISUAL_GATE=true`: sends rendered previews to TypeSafe for an initial review
- `TYPESAFE_MODEL`: optional model ID override (default `jev-latest`)

If the decision model accepts the previews, Studio skips the two additional image requests. Otherwise, Studio sends the previews to the selected model provider.

### Optional CAD error classification

Studio uses the failed command and its message to classify common errors locally. A failed measurement takes priority.

For unfamiliar solid operations, enable classification by a decision model. Set `TYPESAFE_API_KEY` and `ENMESH_TYPESAFE_FAILURE_CLASSIFIER=true` on the server.
The visual review uses a separate switch. Both features default to off.

Studio sends TypeSafe only terms from a fixed list, such as `wire` and `contour`. It omits the command, error text, and model files.
If no terms match, Studio skips the request.
At the INFO level, Studio logs the request body without the authorization header.

If the model cannot classify the failure or the probability falls below 0.65, Studio keeps the original category.
If the service fails, Studio logs a warning and continues with local repair guidance.

## Enmesh Hub Revision Sync and Docker Compose

To upload reviewed revisions natively to Enmesh Hub, set these environment variables on Enmesh Studio:

| Environment Variable | Value |
| :--- | :--- |
| `STUDIO_ENMESH_HUB_ORIGIN` | Enmesh Hub API origin (HTTPS or local loopback HTTP) |
| `STUDIO_ENMESH_HUB_PUBLIC_ORIGIN` | Optional browser-accessible Enmesh Hub origin (defaults to API origin) |
| `STUDIO_ENMESH_HUB_TOKEN_FILE` | Path to a restricted file holding an `enm_...` workspace API key |

Create the token file with mode `0600` before starting Studio. This example uses OrcaSlicer. Mount host-installed `solidcraft-cli` and `OrcaSlicer` binaries plus the matching JSON preset catalog into the container. Enmesh Studio does not bundle `solidcraft-cli` or `OrcaSlicer` binaries in its container image.

```yaml
services:
  enmesh-studio:
    image: ghcr.io/enmesh-app/enmesh-studio:latest
    ports:
      - "127.0.0.1:8765:8765"
    environment:
      STUDIO_SOLIDCRAFT_BIN: /opt/bin/solidcraft-cli
      STUDIO_ORCA_CATALOG_ROOT: /opt/orca-catalog/resources/profiles
      STUDIO_ORCA_CATALOG_VERSION: v2.5.3
      STUDIO_ENMESH_HUB_ORIGIN: https://hub.example.com
      STUDIO_ENMESH_HUB_TOKEN_FILE: /run/secrets/enmesh-hub-token.txt
    volumes:
      - ./studio-data:/data
      - /usr/local/bin/solidcraft-cli:/opt/bin/solidcraft-cli:ro
      - /opt/orcaslicer/OrcaSlicer:/opt/orca/OrcaSlicer:ro
      - ./orca-catalog:/opt/orca-catalog:ro
      - ./secrets/enmesh-hub-token.txt:/run/secrets/enmesh-hub-token.txt:ro
    command:
      - python3
      - -m
      - workbench
      - --data-dir
      - /data
      - --orca
      - /opt/orca/OrcaSlicer
      - --listen
      - 0.0.0.0
      - --port
      - "8765"
```

## Slice Review Reports

Local jobs record the selected profile, output, SHA-256 hashes, tools and temperatures. External reviews record the manual link to the source revision.

Always inspect output against your physical printer and material before printing. A slice report cannot predict physical printer behavior. Failed jobs stay in job history for retry with their saved snapshots.
