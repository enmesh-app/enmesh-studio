<div align="center">

<img src="docs/assets/logos/enmesh-studio.svg" alt="Enmesh Studio" width="64" height="64" />

# Enmesh Studio

**Turn a part description into an editable FreeCAD model, review it in your browser, and slice with OrcaSlicer.**

[Website](https://enmesh.app) · [Documentation](https://enmesh.app/docs/studio/) · [Enmesh Hub](https://github.com/enmesh-app/enmesh) · [Quick Start](#quick-start)

</div>

---

Describe a functional part in plain English—or import an existing FreeCAD file—refine editable features in the browser or desktop FreeCAD, inspect the measured geometry, and generate verified OrcaSlicer G-code with a full review report. Built as the CAD & slicing companion in the **Enmesh** workshop suite.

---

## Highlights

- **Conversational Parametric CAD:** Describe a part's purpose and key dimensions in natural language; an isolated FreeCAD worker builds editable single-solid `.FCStd` revisions with measured previews and visual renders.
- **Seamless FreeCAD Desktop Round-Tripping:** Click **Open in FreeCAD** on any revision to edit locally—saving automatically imports a child revision back into your project thread.
- **Browser-Based OrcaSlicer Profiles:** Pick machines, nozzles, processes, and filaments from your local OrcaSlicer preset catalog or import custom JSON presets without touching your desktop slicer config.
- **Auditable Slice Review Reports:** Every job records the exact source revision, preset snapshots, parsed G-code settings, and SHA-256 checksums—with one-click retry on transient failures.
- **Self-Hosted & Access-Controlled:** Runs locally on loopback with zero external dependencies, or behind an HTTPS reverse proxy with optional OIDC (`viewer` and `maker` group roles).
- **Ready for Your 3D Library & Print Fleet:** Push editable `.FCStd` + `.stl` revisions directly to **Enmesh Hub** (or Manyfold) and hand off SHA-256 verified G-code to external tools like Printbuddy.

---

## How It Works

1. **Describe or import** — Chat through a new single-solid part with the CAD assistant, or upload an existing `.FCStd` model.
2. **Inspect & iterate** — Review measured dimensions and renders, tweak features conversationally, or click **Open in FreeCAD** to refine geometry locally.
3. **Choose a profile & slice** — Pick a saved OrcaSlicer profile in the browser and generate G-code with a full settings snapshot.
4. **Review & hand off** — Verify the slice report, download G-code, save the revision to Enmesh Hub, or push the slice to your printer queue.

---

## The Enmesh Suite

| | Component | Role | Status |
| :---: | :--- | :--- | :--- |
| <img src="docs/assets/logos/enmesh-hub.svg" alt="Enmesh Hub" width="28" height="28" /> | **[Enmesh Hub](https://github.com/enmesh-app/enmesh)** | Self-hosted 3D parts library, archive browser, Three.js viewer, Rights & Licensing, and Integration Hub | **Milestone 1 Live** |
| <img src="docs/assets/logos/enmesh-capture.svg" alt="Enmesh Capture" width="28" height="28" /> | **Enmesh Capture** | Browser extension for saving models, creator attributions, and Patreon/Tribes packs | In Progress |
| <img src="docs/assets/logos/enmesh-studio.svg" alt="Enmesh Studio" width="28" height="28" /> | **Enmesh Studio** *(this repo)* | Conversational FreeCAD + OrcaSlicer CAD workbench pushing revisions and sliced G-code to Enmesh Hub | **Active** |

Enmesh Studio integrates with independent external tools—including FreeCAD, OrcaSlicer, Manyfold, and Printbuddy—over local CLI interfaces and open HTTP APIs. Enmesh is an independent project and is not affiliated with or endorsed by those projects.

---

## Quick Start

**Prerequisites:** Python 3.11+, an isolated [CAD worker](docs/cad-worker.md), and an installed `OrcaSlicer` binary. *(FreeCAD and OrcaSlicer are installed separately under their own licenses; this repo does not bundle their binaries.)*

```bash
git clone https://github.com/enmesh-app/enmesh-studio.git
cd enmesh-studio

# Optional: enable conversational CAD assistant
export OPENAI_API_KEY="sk-..."

# Start Enmesh Studio on loopback
python3 -m workbench \
  --data-dir /path/to/studio-data \
  --freecad /path/to/FreeCAD \
  --orca /path/to/OrcaSlicer \
  --port 8765
```

Open **http://127.0.0.1:8765/**, add a slicing profile in **Settings → Printer profiles**, and start describing or importing a part.

For OrcaSlicer preset catalogs, reverse-proxy networking, OIDC roles, desktop round-tripping, and Enmesh Hub / Printbuddy setup, see the [Documentation](#documentation) guides below.

---

## Documentation

| Guide | Covers |
| :--- | :--- |
| [Configuration & Deployment](docs/configuration.md) | CLI flags, OrcaSlicer JSON preset catalog, reverse proxy, OIDC sign-in & roles, CAD assistant settings, and review reports |
| [Desktop Editing & Integrations](docs/integrations.md) | FreeCAD Desktop round-tripping (`ENMESH_DESKTOP_*`), Enmesh Hub / Manyfold uploads, and Printbuddy G-code handoffs |
| [Isolated CAD Worker](docs/cad-worker.md) | Containerized FreeCAD worker setup, socket configuration, and hosted worker mode |
| [Conversational CAD](docs/conversational-cad.md) | Modeling assistant workflow, geometry revisions, and prompt architecture |
| [Design Workspace](docs/design-workspace.md) | Browser workspace layout, previews, and revision history |
| [Desktop Companion](desktop/README.md) | Installing the FreeCAD desktop round-trip workbench |

---

## Local Development

```bash
# Install optional OIDC dependencies (for full test coverage)
python3 -m pip install -r requirements-oidc.txt

# Run the unit test suite
python3 -m unittest discover -s tests

# Optional mobile UI regression (requires Playwright for Python + WebKit)
python3 tests/ui_browser.py
```

### Repository Structure

```text
enmesh-studio/
├── workbench/
│   ├── cad_worker/         # Isolated FreeCAD worker & geometry exporter
│   ├── static/             # Browser UI (SPA)
│   ├── adviser.py          # Conversational CAD assistant
│   ├── auth.py             # OIDC & reverse-proxy authentication
│   ├── desktop_exchange.py # FreeCAD desktop round-trip sync
│   ├── manyfold.py         # Enmesh Hub / Manyfold v0 upload client
│   ├── orca_catalog.py     # Offline OrcaSlicer preset catalog
│   ├── pipeline.py         # FreeCAD → OrcaSlicer slice pipeline & review report
│   ├── printbuddy.py       # Byte-verified Printbuddy G-code handoff client
│   └── web.py              # HTTP server & API routes
├── desktop/                # FreeCAD desktop companion workbench
├── tests/                  # Python unittest suite & UI regression
└── docs/                   # Configuration, integrations, CAD worker, and style guides
```

---

## Contributing & Security

Contributions are welcome! Please read [CONTRIBUTING.md](CONTRIBUTING.md) (Conventional Commits and submission guidelines), [AI_POLICY.md](AI_POLICY.md), [docs/style-guide.md](docs/style-guide.md), and [AGENTS.md](AGENTS.md) before opening a pull request. Report security issues privately per [SECURITY.md](SECURITY.md).

---

## License & Attribution

Licensed under the [MIT License](LICENSE). Enmesh Studio builds on [the original Hermes workflow](https://github.com/PermissionWest9850/hermes-kobra-s1) by PermissionWest9850, which established the FreeCAD export and OrcaSlicer command sequence; the inherited source and its author retain their MIT copyright notice in [LICENSE](LICENSE). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for external tool notices and derived material.
