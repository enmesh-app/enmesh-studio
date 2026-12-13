![Enmesh Studio](docs/assets/logos/enmesh-studio.svg)

# Enmesh Studio

Turn a part description into an editable SolidCraft (`solidcore`) model, inspect it in your browser, and slice with OrcaSlicer.

[Website](https://enmesh.app) · [Documentation](https://enmesh.app/docs/studio/) · [Enmesh Hub](https://github.com/enmesh-app/enmesh) · [Quick Start](#quick-start).

Describe a functional part in plain English or import a `.sc` or `.step` file. Edit features in the browser or desktop editor, inspect the measured shape, and generate OrcaSlicer G-code with a review report.

## Highlights

- Describe parts and edits in plain English. The local SolidCraft runner executes JSON commands and exports editable `.sc`, `.step`, and `.stl` files.
- Studio identifies common SolidCraft errors locally. You can [enable Jev for unfamiliar failures](docs/configuration.md#optional-solidcraft-error-classification).
- Open any revision for desktop editing and sync child revisions back into the same project.
- Pick machines, nozzles, processes, and filaments from your local OrcaSlicer preset catalog or import custom JSON presets without altering desktop slicer files.
- Save a full review report with each slice recording source revision, preset snapshots, parsed G-code data, and SHA-256 checksums.
- Run locally on loopback with zero external services, or place an HTTPS proxy in front with optional OIDC (`viewer` and `maker` group roles).
- Push `.sc`, `.step`, and `.stl` revisions to Enmesh Hub (or Manyfold), and send byte-matched G-code to external tools such as Printbuddy.

## How It Works

1. Chat through a single-solid part with the CAD assistant, or upload a `.sc` or `.step` model.
2. Inspect measured dimensions and renders, ask for feature edits, or open the `.sc` document for local editing.
3. Select a saved OrcaSlicer profile in the browser and slice G-code with a snapshot of all preset files.
4. Review the slice report, download G-code, save the revision to Enmesh Hub, or upload the slice to your library.

## The Enmesh Suite

| | Component | Role | Status |
| :---: | :--- | :--- | :--- |
| <img src="docs/assets/logos/enmesh-hub.svg" alt="Enmesh Hub" width="28" height="28" /> | [Enmesh Hub](https://github.com/enmesh-app/enmesh) | Self-hosted 3D parts library, archive VFS, Three.js viewer, and Integration Hub | Milestone 1 Live |
| <img src="docs/assets/logos/enmesh-capture.svg" alt="Enmesh Capture" width="28" height="28" /> | Enmesh Capture | Browser extension for saving models, attributions, and Patreon or Tribes packs | In Progress |
| <img src="docs/assets/logos/enmesh-studio.svg" alt="Enmesh Studio" width="28" height="28" /> | Enmesh Studio (this repo) | Conversational SolidCraft and OrcaSlicer workbench pushing revisions to Enmesh Hub | Active |

Enmesh Studio connects with SolidCraft (`solidcore`), OrcaSlicer, Manyfold, and Printbuddy over CLI commands and open HTTP APIs. Enmesh is independent and is not affiliated with or endorsed by those projects.

## Quick Start

Prerequisites: Python 3.11+, `solidcraft-cli` (or `uvx solidcraft`), and an installed `OrcaSlicer` binary. SolidCraft and OrcaSlicer remain separate external programs under their own licenses.

```bash
git clone https://github.com/enmesh-app/enmesh-studio.git
cd enmesh-studio

# Optional: enable conversational CAD assistant
export OPENAI_API_KEY="sk-..."

# Start Enmesh Studio on loopback
python3 -m workbench \
  --data-dir /path/to/studio-data \
  --orca /path/to/OrcaSlicer \
  --port 8765
```

Studio also supports Ollama, OpenRouter, other OpenAI-compatible servers, Anthropic, and Gemini. See [assistant configuration](docs/configuration.md#conversational-cad-assistant).
You can import and slice models without an AI provider.

If `solidcraft-cli` and `uvx` sit outside `PATH`, pass `--solidcraft /path/to/solidcraft-cli` or set `STUDIO_SOLIDCRAFT_BIN`.

Open `http://127.0.0.1:8765/`, save a slicing profile under Printer profiles, and start describing or importing a part. See the [Documentation](#documentation) guides below for catalog, OIDC, desktop, and Hub steps.

## Documentation

| Guide | Covers |
| :--- | :--- |
| [Configuration and Deployment](docs/configuration.md) | CLI flags, OrcaSlicer catalog, reverse proxy, OIDC roles, assistant setup, and slice reports |
| [Desktop Editing and Integrations](docs/integrations.md) | Desktop sync (`ENMESH_DESKTOP_*`), Enmesh Hub uploads, and Printbuddy handoffs |
| [CAD Worker and Hosted MCP](docs/cad-worker.md) | SolidCraft CLI runner setup, single-solid validation, STL ray checks, and hosted MCP mode |
| [Conversational CAD](docs/conversational-cad.md) | Modeling assistant workflow, JSON command scripts, and revision history |
| [Design Workspace](docs/design-workspace.md) | Browser workspace layout, previews, and revision history |
| [Desktop Companion](desktop/README.md) | Configuring shared desktop `.sc` exchange sessions |

## Local Development

```bash
# Install optional OIDC dependencies (for full test coverage)
python3 -m pip install -r requirements-oidc.txt

# Run the unit and live SolidCraft test suite
python3 -m unittest discover -s tests

# Optional mobile UI regression (requires Playwright for Python + WebKit)
python3 tests/ui_browser.py
```

```text
enmesh-studio/
├── workbench/
│   ├── cad_worker/         # SolidCraft CLI runner, STL ray checks, & hosted MCP client
│   ├── static/             # Browser UI (SPA)
│   ├── adviser.py          # Conversational CAD assistant
│   ├── auth.py             # OIDC & reverse-proxy authentication
│   ├── desktop_exchange.py # Desktop .sc round-trip exchange
│   ├── manyfold.py         # Enmesh Hub / Manyfold v0 upload client
│   ├── orca_catalog.py     # Offline OrcaSlicer preset catalog
│   ├── pipeline.py         # SolidCraft -> OrcaSlicer slice pipeline & review report
│   ├── printbuddy.py       # Byte-verified Printbuddy G-code handoff client
│   └── web.py              # HTTP server & API routes
├── desktop/                # Desktop companion exchange documentation
├── tests/                  # Python unittest suite & UI regression
└── docs/                   # Configuration, integrations, CAD worker, and style guides
```

## Contributing and Security

Read [CONTRIBUTING.md](CONTRIBUTING.md), [AI_POLICY.md](AI_POLICY.md), [docs/style-guide.md](docs/style-guide.md), and [AGENTS.md](AGENTS.md) before opening a pull request. Report security issues privately under [SECURITY.md](SECURITY.md).

## License and Attribution

Licensed under the [MIT License](LICENSE). Enmesh Studio builds on [the original Hermes workflow](https://github.com/PermissionWest9850/hermes-kobra-s1) by PermissionWest9850, and the original MIT notice remains in [LICENSE](LICENSE). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for external tool notices.
