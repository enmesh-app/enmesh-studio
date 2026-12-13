![Enmesh Studio](docs/assets/logos/enmesh-studio.svg)

# Enmesh Studio

Sketch a part, edit its dimensions and choose where to slice it. The entire workflow runs locally without AI.

[Website](https://enmesh.app) · [Documentation](https://enmesh.app/docs/studio/) · [Enmesh Hub](https://github.com/enmesh-app/enmesh) · [Quick Start](#quick-start).

Start with a blank sketch, a template or an existing SolidCraft or STEP file. The optional assistant accepts descriptions in plain English.

## Highlights

- [Draw a part](docs/design-workspace.md) on three planes. Add or cut material and save editable revisions.
- Size a pocket from local hardware data. Print a fit test before you choose a clearance.
- With an assistant, describe parts and edits in plain English. The local SolidCraft runner executes JSON commands and exports editable `.sc`, `.step`, and `.stl` files.
- Studio identifies common SolidCraft errors locally. You can [enable Jev for unfamiliar failures](docs/configuration.md#optional-solidcraft-error-classification).
- Open any revision for desktop editing and sync child revisions back into the same project.
- Pick machines, nozzles, processes, and filaments from your local OrcaSlicer preset catalog or import custom JSON presets without altering desktop slicer files.
- Review tools and temperatures in G-code. Local jobs keep a copy of the profile.
- Run locally on loopback with zero external services, or place an HTTPS proxy in front with optional OIDC (`viewer` and `maker` group roles).
- Push `.sc`, `.step`, and `.stl` revisions to Enmesh Hub (or Manyfold), and send byte-matched G-code to external tools such as Printbuddy.

## How It Works

1. Open Sketch to create a part or import a SolidCraft or STEP file.
2. Review dimensions and revise the sketch or open the `.sc` document for local editing.
3. Choose a local profile or download the model for your desktop slicer.
4. Review the slice report, download G-code, save the revision to Enmesh Hub, or upload the slice to your library.

## Slicer compatibility

Studio can run a slicer on the server or exchange files with a desktop slicer.
For a built-in preset browser, we recommend OrcaSlicer.

| Slicer | Run from Studio | Use on the desktop |
| --- | --- | --- |
| OrcaSlicer | Yes, with browser or server profiles | Open STL |
| PrusaSlicer | Yes, with a server profile | Open STL |
| Bambu Studio, UltiMaker Cura, Anycubic Slicer Next | File exchange only | Open STL |
| Other slicers | File exchange only | Open a supported STL or STEP file |

We tested local slicing with OrcaSlicer 2.5.3 and PrusaSlicer 3.0.0-alpha11.
Desktop review needs plain text G-code.
Studio records the revision you select and the file hash.
Only you can establish which model an external slicer used.
See [desktop review](docs/design-workspace.md#use-a-desktop-slicer) and [local setup](docs/configuration.md#local-slicers).

## The Enmesh Suite

| | Component | Role | Status |
| :---: | :--- | :--- | :--- |
| <img src="docs/assets/logos/enmesh-hub.svg" alt="Enmesh Hub" width="28" height="28" /> | [Enmesh Hub](https://github.com/enmesh-app/enmesh) | Self-hosted 3D parts library, archive VFS, Three.js viewer, and Integration Hub | Milestone 1 Live |
| <img src="docs/assets/logos/enmesh-capture.svg" alt="Enmesh Capture" width="28" height="28" /> | Enmesh Capture | Browser extension for saving models, attributions, and Patreon or Tribes packs | In Progress |
| <img src="docs/assets/logos/enmesh-studio.svg" alt="Enmesh Studio" width="28" height="28" /> | Enmesh Studio (this repo) | Local CAD workbench with optional conversation and Enmesh Hub exports | Active |

Enmesh Studio connects with SolidCraft (`solidcore`), OrcaSlicer, PrusaSlicer, Manyfold, and Printbuddy over CLI commands and open HTTP APIs. Enmesh is independent and is not affiliated with or endorsed by those projects.

## Quick Start

Install Python 3.11 or later and `solidcraft-cli` (or `uvx solidcraft`). You can start Studio without a slicer.

```bash
git clone https://github.com/enmesh-app/enmesh-studio.git
cd enmesh-studio

# Start Enmesh Studio on loopback
python3 -m workbench \
  --data-dir /path/to/studio-data \
  --port 8765
```

Studio also supports Ollama, OpenRouter, other OpenAI-compatible servers, Anthropic, and Gemini. See [assistant configuration](docs/configuration.md#conversational-cad-assistant).
You only need a model provider for conversation.

If `solidcraft-cli` and `uvx` sit outside `PATH`, pass `--solidcraft /path/to/solidcraft-cli` or set `STUDIO_SOLIDCRAFT_BIN`.

Open `http://127.0.0.1:8765/`. Select Sketch and then Open workbench. Save a revision and select Prepare slice. See the [Documentation](#documentation) guides below for catalog, OIDC, desktop, and Hub steps.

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
│   ├── pipeline.py         # Mesh export and slice review
│   ├── slicers.py          # Local slicer commands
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
