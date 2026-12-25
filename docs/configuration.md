# Configuration and Deployment

## Requirements

- Linux host with Docker Compose for the supported container install.
- [SolidCraft](cad-worker.md) on the host for builds and mesh export.
- A modern browser.

Studio does not bundle CAD tools, slicers, or stock presets. Browser file exchange works without a server slicer or desktop helper.

## Container Quick Start

Copy the repository [compose.yaml](../compose.yaml) to a private directory on the Linux host. Run:

```sh
docker compose up -d
curl --fail http://127.0.0.1:8765/health
```

The health endpoint returns `{"status": "ok"}`. Open `http://127.0.0.1:8765/` on the host. Compose runs the image `ghcr.io/enmesh-app/enmesh-studio:latest` with host networking. Studio binds only to `127.0.0.1` by default. The `studio-data` volume holds projects, profiles, revisions, and job data at `/data`. Back up this volume before upgrades. Pin `STUDIO_IMAGE` to a release tag for repeatable installs.

If the registry has no image for your release, use a checkout that includes the Dockerfile.
Run these commands from its root.

```sh
docker build -t enmesh-studio:local .
STUDIO_IMAGE=enmesh-studio:local docker compose up -d --wait
```

Keep `STUDIO_IMAGE=enmesh-studio:local` in your local `.env` for later Compose commands.

The Wolfi image keeps UID and GID `10001`. For upgrades from 0.1.5, reuse the same volume.
Update your Compose file to apply the new limits. Compose makes the root file system read-only.
It drops all Linux capabilities and blocks new privileges.
Studio can write to `/data` and to a temporary 512 MiB file system at `/tmp`.
Mount tools outside `/tmp`. The kernel blocks execution there.

The image includes the optional OIDC libraries, but sign-in stays off until you set the OIDC variables. The image has no SolidCraft or slicer binaries. Use a Compose override to mount trusted host binaries and preset files read-only. Set container paths in the environment:

```yaml
services:
  studio:
    environment:
      STUDIO_SOLIDCRAFT_BIN: /opt/bin/solidcraft-cli
      STUDIO_ORCA_CATALOG_ROOT: /opt/orca-catalog/resources/profiles
      STUDIO_ORCA_CATALOG_VERSION: v2.5.3
    volumes:
      - /usr/local/bin/solidcraft-cli:/opt/bin/solidcraft-cli:ro
      - /opt/orca-catalog:/opt/orca-catalog:ro
```

Mounting a binary does not guarantee that its host libraries work in the container. Test the exact tool version inside the image before using it. You can instead use browser file exchange with tools on your own computer. Before you publish a custom image that includes third-party tools, review their licenses.

### Remote browser access

Keep the loopback bind and put an HTTPS reverse proxy on the same Linux host. Set `STUDIO_PUBLIC_ORIGIN` to the exact browser origin, such as `https://studio.example.com`, and `STUDIO_TRUSTED_PROXY` to the proxy peer IP, usually `127.0.0.1`. Set both or neither. The proxy must preserve `Host` and `Origin` and send the expected forwarded headers. Studio rejects mismatched origins. If OIDC is off, make the proxy authenticate every user before it forwards requests. Studio grants the `maker` role to every accepted request without OIDC.

The Compose quick start uses Linux host networking, so it has no published ports and must run on Linux. For another network mode, follow [network and reverse-proxy access](#network-and-reverse-proxy-access). Do not bind Studio to a public interface without its HTTPS origin and trusted proxy values.

### Move data from the old launcher

Keep your old release package until the new install works. Stop the launcher, then back up its private `~/.enmesh-studio` directory. Copy its contents into the new Studio volume while Studio is stopped. Use an empty volume. Start the container and inspect your projects before deleting any old copy. For example, from the directory holding `compose.yaml`:

```sh
docker compose down
tar -C "$HOME/.enmesh-studio" -cf - . | docker compose run --rm -T --entrypoint tar studio -xf - -C /data
docker compose up -d
```

Your account reads the old files. Studio writes the copies as UID `10001`.
Keep the original directory until you check the copy.
Do not run `docker compose down --volumes` against a volume with project data.

## Install from source

For development, install Git and Python 3.11 or later on the server.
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

Protect the hidden `.sketch-recovery` file in this directory. Studio uses it to derive a separate browser encryption key for each maker.
Keep this file in private backups. If you lose it or change the login issuer or client ID, existing [sketch drafts](design-workspace.md#recover-a-sketch-draft) become unreadable.
The drafts themselves stay in the browser. Server backups contain saved revisions.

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

[Match measurements](design-workspace.md#match-measurements) needs only text and a JSON schema.
When a maker selects **Ask assistant**, Studio sends the note and template fields. It excludes the sketch, renders and message history.
For a compatible server that accepts `chat_template_kwargs.enable_thinking`, set `OPENAI_COMPATIBLE_DISABLE_THINKING=1` to turn off thinking for these requests.
Leave this variable unset for other servers. You can also copy a prompt to your own app without a server key.

For example, start Ollama with a local vision model. In the terminal that starts Studio, set these variables.
Replace `your-model-tag` with the installed model tag.

```bash
export STUDIO_AI_PROVIDER=ollama
export OLLAMA_MODEL=your-model-tag
```

Studio uses only the selected provider and its key. It follows no redirects and never switches providers on failure.
The provider can receive recent messages, design briefs, earlier command drafts, repair feedback, measured dimensions and monochrome renders.
Studio excludes CAD files, slicer presets, and G-code from these requests.
Decision models have separate controls for visual review and error classification. See [conversational CAD](conversational-cad.md) for the design workflow.

### Check an API key with a sample edit

Select **New design** to start a disposable design. Ask the assistant to change one dimension.
Open the new revision and compare its measurements with the original.
The provider can charge for API requests. A chat subscription does not configure a Studio API key.

For a repeatable test from the source checkout, use a temporary key and a model that accepts images.
Use a local SolidCraft worker or add `--hosted` to use the configured HTTPS worker.
Run one command at a time. Load the matching key from your secret manager before each run.

```sh
# OPENAI_API_KEY
PYTHONPATH=. OPENAI_MODEL=gpt-4.1-mini python3 tests/live_provider_edit.py --live openai

# GEMINI_API_KEY
PYTHONPATH=. GEMINI_MODEL=gemini-3.1-flash-lite python3 tests/live_provider_edit.py --live gemini
```

The test builds a temporary 20 × 10 × 3 mm block and changes its length to 25 mm.
It allows one plan, one image assessment and one visual review. It stops before a repair request.
It checks the original file, the final dimensions and the volume of the closed solid.
The test never opens an existing project or contacts a printer.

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

## Enmesh Hub Revision Sync

To upload reviewed revisions natively to Enmesh Hub, set these environment variables on Enmesh Studio:

| Environment Variable | Value |
| :--- | :--- |
| `STUDIO_ENMESH_HUB_ORIGIN` | Enmesh Hub API origin (HTTPS or local loopback HTTP) |
| `STUDIO_ENMESH_HUB_PUBLIC_ORIGIN` | Optional browser-accessible Enmesh Hub origin (defaults to API origin) |
| `STUDIO_ENMESH_HUB_TOKEN_FILE` | Path to a restricted file holding an `enm_...` workspace API key |

Create the token file with mode `0600` before starting Studio. Mount it read-only and set the container path in `STUDIO_ENMESH_HUB_TOKEN_FILE`. If the registry has no image for your release, use a checkout that includes the Dockerfile.
Run these commands from its root.

```sh
docker build -t enmesh-studio:local .
STUDIO_IMAGE=enmesh-studio:local docker compose up -d --wait
```

Keep `STUDIO_IMAGE=enmesh-studio:local` in your local `.env` for later Compose commands.

The container runs as UID `10001`, so that account must be able to read the file. Keep the key outside the repository. For the rest of the container setup, see [container quick start](#container-quick-start).


## Slice Review Reports

Local jobs record the selected profile, output, SHA-256 hashes, tools and temperatures. External reviews record the manual link to the source revision.

Always inspect output against your physical printer and material before printing. A slice report cannot predict physical printer behavior. Failed jobs stay in job history for retry with their saved snapshots.
