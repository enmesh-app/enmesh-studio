![Enmesh Studio](docs/assets/logos/enmesh-studio.svg)

# Enmesh Studio

Design a part in your browser, save editable revisions, and prepare a model for your slicer.

[Quick start](#quick-start) · [Design workspace](docs/design-workspace.md) · [Documentation](https://enmesh.app/docs/studio/) · [Website](https://enmesh.app)

## From sketch to slice

Start with a sketch, a template, or a SolidCraft or STEP file.
Studio uses SolidCraft to build geometry. You can design and revise parts without an AI service or a printer connection.

| Task | In Studio |
| --- | --- |
| [Design a part](docs/design-workspace.md#model-a-part-interactively) | Edit a sketch and inspect the solid as you move a hole or change the thickness. |
| [Adapt an existing part](docs/design-workspace.md#adapt-an-existing-part) | Save a variant that fits your hardware. Keep the original for comparison. |
| [Inspect an assembly](docs/design.md#slice-an-assembly) | Measure a body or export the entire plate with the parts in their original positions. |
| [Review a slice](docs/design-workspace.md#use-a-desktop-slicer) | Compare the G-code with the selected revision and inspect tools and temperatures before printing. |

For example, link a mounting plate and its through holes to the same thickness.
When you change the plate thickness, both holes still pass through the plate.
[Print a fit test](docs/design-workspace.md#test-a-fit) before you commit to a full build.

An optional [CAD assistant](docs/conversational-cad.md) accepts descriptions and edits in plain English.
You can also [configure Jev](docs/configuration.md#optional-solidcraft-error-classification) to classify unfamiliar build errors.

## Slicer compatibility

| Slicer | Slice in Studio | Use on the desktop |
| --- | --- | --- |
| OrcaSlicer | Choose presets in the browser or use a server profile | Open STL |
| PrusaSlicer | Use a server profile | Open STL |
| Bambu Studio, UltiMaker Cura, Anycubic Slicer Next | File exchange only | Open STL |
| Other slicers | File exchange only | Open a supported STL or STEP file |

[Configure a local slicer](docs/configuration.md#local-slicers) or export the model to your desktop.
For [desktop review](docs/design-workspace.md#use-a-desktop-slicer), select the source revision and import plain text G-code.
Studio records your selection and the file hash. Make sure that the file matches the revision and printer.

## Use Studio with your library

Studio works on its own. [Enmesh Hub](https://github.com/enmesh-app/enmesh) adds a shared library, build guides, and a print queue.
[Enmesh Capture](https://enmesh.app/docs/capture/) saves downloads and source details to Hub from your browser.

[Save a revision to Hub or Manyfold](docs/integrations.md) or send G-code to Printbuddy for review.
Saving a file does not start a print.
SolidCraft, OrcaSlicer, PrusaSlicer, Manyfold, and Printbuddy are independent projects.

## Quick Start

1. Download the [Studio package](https://github.com/enmesh-app/enmesh-studio/releases) for Apple silicon or Linux x86-64.
2. Extract the archive into a private folder.
3. Open `Enmesh-Studio` inside that folder.
4. Keep the launcher open while you work.
5. Open Printer profiles to see which tools Studio found.

The launcher opens a local browser tab and keeps your work in `~/.enmesh-studio`.
Install SolidCraft CLI separately to build parts.
You can review saved work and exchange files without a local slicer.
To [return an edit](desktop/README.md), select Open desktop copy on a saved revision.

For a shared server or a source installation, see the [operator guide](docs/configuration.md).
For conversation, [configure a model provider](docs/configuration.md#conversational-cad-assistant).

## Documentation

| Guide | Covers |
| :--- | :--- |
| [Configuration and Deployment](docs/configuration.md) | CLI flags, OrcaSlicer catalog, reverse proxy, OIDC roles, assistant setup, and slice reports |
| [Desktop Editing and Integrations](docs/integrations.md) | Desktop sync (`ENMESH_DESKTOP_*`), Enmesh Hub uploads, and Printbuddy handoffs |
| [CAD Worker and Hosted MCP](docs/cad-worker.md) | SolidCraft CLI runner setup, single-solid validation, STL ray checks, and hosted MCP mode |
| [Conversational CAD](docs/conversational-cad.md) | Modeling assistant workflow, JSON command scripts, and revision history |
| [Design Workspace](docs/design-workspace.md) | Browser workspace layout, previews, and revision history |
| [Desktop Companion](desktop/README.md) | Open a desktop copy, save a revision and recover an edit |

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

Enmesh Studio builds on [the original Hermes workflow](https://github.com/PermissionWest9850/hermes-kobra-s1) by PermissionWest9850.
The [MIT License](LICENSE) retains the original copyright notice.
See [third-party notices](THIRD_PARTY_NOTICES.md) for external tools.
