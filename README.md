<div align="center">

<img src="docs/assets/logos/enmesh-studio.svg" alt="Enmesh Studio" width="64" height="64" />

# Enmesh Studio

**Conversational FreeCAD + OrcaSlicer CAD workbench in the Enmesh Suite.**

[Website](https://enmesh.app) · [Documentation](https://enmesh.app/docs/) · [Enmesh Hub](https://github.com/enmesh-app/enmesh) · [Quick Start](#configure-and-start)

</div>

---

Describe a single-solid part in the browser, change its editable features, or import an existing FreeCAD model. Review the measured shape, choose a slicing profile, and slice with OrcaSlicer. Each completed job includes downloadable G-code, a full review report, and optional handoffs to your 3D library or printer fleet.

---

## Highlights

- **Conversational parametric CAD:** Describe parts and feature edits in natural language; an isolated FreeCAD worker builds editable single-solid revisions with measured dimensions and visual review renders.
- **FreeCAD desktop round-tripping:** Click **Open in FreeCAD** on any revision to tweak geometry locally; saving automatically imports a child revision back into the same project.
- **Local OrcaSlicer catalog & profiles:** Browse an offline OrcaSlicer JSON preset catalog or import custom machine, process, and filament presets without modifying your slicer installation.
- **Auditable slice review reports:** Every job captures its source revision, preset snapshots, generated G-code, tool choices, and SHA-256 hashes.
- **Self-hosted access control:** Runs locally on loopback with zero setup, or behind an HTTPS reverse proxy with optional OIDC (`viewer` and `maker` group roles).
- **Open API library & fleet handoffs:** Save editable FreeCAD documents + STL previews to **Enmesh Hub** (via Manyfold-compatible v0 API) and push SHA-256 verified G-code slices to external tools like Printbuddy.

---

## The Enmesh Suite

| | Component | Role | Status |
| :---: | :--- | :--- | :--- |
| <img src="docs/assets/logos/enmesh-hub.svg" alt="Enmesh Hub" width="28" height="28" /> | **[Enmesh Hub](https://github.com/enmesh-app/enmesh)** | Self-hosted 3D parts library, archive browser, Three.js viewer, Rights & Licensing, and Integration Hub | **Milestone 1 Live** |
| <img src="docs/assets/logos/enmesh-capture.svg" alt="Enmesh Capture" width="28" height="28" /> | **Enmesh Capture** | Browser extension for saving models, creator attributions, and Patreon/Tribes packs | In Progress |
| <img src="docs/assets/logos/enmesh-studio.svg" alt="Enmesh Studio" width="28" height="28" /> | **Enmesh Studio** *(this repo)* | Conversational FreeCAD + OrcaSlicer CAD workbench pushing revisions and sliced G-code to Enmesh Hub | **Active** |

Enmesh Studio integrates with independent external tools—including FreeCAD, OrcaSlicer, Manyfold, and Printbuddy—over local CLI interfaces and open HTTP APIs. Enmesh is an independent project and is not affiliated with or endorsed by those projects.

---

## Current Workflow

1. Set up the [isolated CAD worker](docs/cad-worker.md) and install OrcaSlicer on the host.
2. Set up the [local Orca preset catalog](#orca-preset-catalog) or prepare your own Orca JSON presets.
3. Start the server, open **Settings → Printer profiles**, and save a slicing profile.
4. Choose **Describe a part** to build a model with the assistant, or **Import a model** to open an existing single-solid FreeCAD document.
5. Review the selected revision or imported file (choose **Preview model** to inspect geometry and dimensions).
6. Choose **Prepare slice**, select a profile, start the slice, and review the generated report. Open **Jobs** to revisit earlier slices.

A profile is a compact record referencing one set of slicer inputs while keeping installed Orca presets as the source of machine and material settings.

---

## Requirements

- **Python 3.11+** (`requirements-oidc.txt` required only if enabling OIDC sign-in).
- **Isolated CAD worker:** A Linux container runtime and local CAD supervisor for design, import, and mesh export (see [docs/cad-worker.md](docs/cad-worker.md)).
- **OrcaSlicer:** An installed `OrcaSlicer` binary plus a matching JSON preset catalog, exported presets, or named profiles.
- **Browser:** Any modern desktop or mobile browser.

FreeCAD and OrcaSlicer are separate programs with their own licenses. This repository does not distribute their binaries or stock presets. Review the terms that apply to your installation and distribution: [FreeCAD license](https://github.com/FreeCAD/FreeCAD/blob/main/LICENSE) · [OrcaSlicer license](https://github.com/OrcaSlicer/OrcaSlicer#license).

---

## Configure and Start

Existing installations can keep a `--profiles` JSON file listing absolute paths to three complete settings files alongside profiles saved in Settings. New installations can omit `--profiles`.

Use a trusted document containing one finished solid. The exporter skips intermediate features in a Part Design body and rejects ambiguous multiple solids.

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

Run the service on the host that has FreeCAD and OrcaSlicer installed:

```bash
python3 -m workbench \
  --profiles /path/to/profiles.json \
  --data-dir /path/to/jobs \
  --freecad /path/to/FreeCAD \
  --orca /path/to/OrcaSlicer \
  --port 8765
```

Open **http://127.0.0.1:8765/**. Keep `--data-dir` outside the repository.

For network access, place an HTTPS reverse proxy in front of the server and set `--listen` (private bind address), `--public-origin` (browser origin), and `--trusted-proxy` (proxy IP), preserving `Host` and `Origin` headers. If OIDC is disabled behind a proxy, the proxy **must** authenticate every user before forwarding—Enmesh Studio grants the `maker` role to every accepted request in non-OIDC mode. The `/health` endpoint returns service health for monitoring.

---

## Orca Preset Catalog

Use the JSON catalog from the same release as your installed OrcaSlicer binary. Point `--catalog-root` at `resources/profiles` and set `--catalog-version` to its release tag or commit (or set `STUDIO_ORCA_CATALOG_ROOT` and `STUDIO_ORCA_CATALOG_VERSION`).

For OrcaSlicer packages that bundle compiled `.opc` files, retrieve the matching JSON catalog and upstream notices separately (replace `v2.5.3` with your installed version):

```bash
git clone --depth 1 --branch v2.5.3 --filter=blob:none --no-checkout \
  https://github.com/OrcaSlicer/OrcaSlicer.git orca-catalog
git -C orca-catalog sparse-checkout set --no-cone \
  '/resources/profiles/**/*.json' '/resources/profiles/*.json' '/LICENSE.txt' '/README.md'
git -C orca-catalog checkout --detach v2.5.3
export STUDIO_ORCA_CATALOG_ROOT="$PWD/orca-catalog/resources/profiles"
export STUDIO_ORCA_CATALOG_VERSION=v2.5.3
```

Mount the catalog read-only when running in a container. In **Settings → Printer profiles → Add profile**, browse machines/nozzles, processes, and filaments, or import custom standalone/inherited Orca JSON presets. Include `--data-dir` in backups—it holds saved profiles and each job's settings snapshot.

---

## Edit a Revision in FreeCAD Desktop

Select a revision and choose **Open in FreeCAD** to open an editable copy locally. Saving in FreeCAD automatically imports a child revision into the same project so you can continue reviewing, iterating, or slicing in the browser.

This optional integration pairs one maker account with one private desktop over a dedicated shared exchange directory (separate from project storage, owned by the same user):

| Environment Variable | Where to Set | Value |
| :--- | :--- | :--- |
| `ENMESH_DESKTOP_EXCHANGE` | Both processes | Absolute path to the shared exchange directory |
| `ENMESH_DESKTOP_URL` | Enmesh Studio | HTTPS origin of the browser desktop |
| `ENMESH_DESKTOP_SUBJECT` | Enmesh Studio (with OIDC) | Enrolled maker's verified OIDC `sub` claim |

Loopback deployments use local identity; reverse-proxy deployments require OIDC for desktop editing. See [desktop/README.md](desktop/README.md) for companion installation steps.

---

## OIDC Sign-In and Roles

Install optional OIDC dependencies before enabling OIDC:

```bash
python3 -m pip install -r requirements-oidc.txt
```

Register `https://<your-origin>/auth/callback` with your identity provider (e.g., Authentik) and configure:

| Setting | Value |
| :--- | :--- |
| `STUDIO_OIDC_ISSUER` | Provider issuer URL |
| `STUDIO_OIDC_CLIENT_ID` | Registered OIDC client ID |
| `STUDIO_OIDC_CLIENT_SECRET_FILE` | Absolute path to restricted file containing the client secret |
| `STUDIO_OIDC_VIEWER_GROUP` | Group allowed to review saved designs and jobs |
| `STUDIO_OIDC_MAKER_GROUP` | Group allowed to create/revise designs, use the assistant, and slice |

`maker` includes `viewer` access; users outside both groups cannot open the studio. Sessions last 1 hour and check ID token group claims at sign-in (`/auth/login`) without storing or refreshing provider tokens.

---

## Conversational CAD Assistant

Set `OPENAI_API_KEY` in the server environment (default model `gpt-6.2-sol`; override with `OPENAI_MODEL` for any OpenAI model supporting image inputs and structured outputs) and connect the CAD worker via `STUDIO_CAD_SOCKET` or a [hosted FreeCAD service](docs/cad-worker.md#connect-to-a-hosted-freecad-service) in Settings. File imports require the worker and work without an API key.

1. Describe the part's purpose and key dimensions, answering clarifying questions in the thread.
2. Inspect the measured preview, editable features, and dimension results (or download the `.FCStd` file).
3. Select any revision to add, modify, or remove features in a child revision.
4. Click **Prepare slice** to generate and review G-code.

The model provider receives recent chat messages, design brief, selected modeling context, and monochrome candidate/parent renders when available; `.FCStd` files, slicer profiles, and G-code stay local. See [docs/conversational-cad.md](docs/conversational-cad.md) and [docs/design-workspace.md](docs/design-workspace.md).

---

## Review Report

Each completed slice report records the source revision, selected profile, generated artifact, SHA-256 hashes, tool choices, and key settings parsed from G-code. Always verify output against your physical printer and material before printing—a successful slice proves FreeCAD and OrcaSlicer generated a file, not physical printer behavior. Transient failures remain visible in job history and can be retried with their saved snapshots.

---

## Integrations

### Save a Revision to Enmesh Hub / Manyfold

Set `STUDIO_MANYFOLD_ORIGIN` to the HTTPS origin of your Enmesh Hub (Manyfold-compatible API v0) or Manyfold instance and `STUDIO_MANYFOLD_TOKEN_FILE` to a restricted file containing a bearer token with `upload` and `write` scopes.

Select a revision and choose **Save to Manyfold** to upload the editable FreeCAD document and STL preview together as one model. Enmesh Studio records the returned link on the revision; if a network interruption drops the response after creation starts, check the destination library before retrying to avoid duplicates.

### Save a Slice to Printbuddy

Set `STUDIO_PRINTBUDDY_ORIGIN` (API server origin), `STUDIO_PRINTBUDDY_PUBLIC_ORIGIN` (browser origin), and optionally `STUDIO_PRINTBUDDY_TOKEN_FILE` (restricted file containing an API key with library read/upload access).

On a ready job, choose **Save to Printbuddy**. Enmesh Studio reads back the uploaded G-code, verifies its SHA-256 checksum against the job report, and reconciles safely by filename + byte hash on timeout retries before showing **Open in Printbuddy**. Queueing and printing remain separate actions.

---

## Local Development & Testing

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
└── docs/                   # Architecture, CAD worker, and style guides
```

---

## Contributing

Contributions are welcome! Please read [CONTRIBUTING.md](CONTRIBUTING.md) (Conventional Commits and submission guidelines), [AI_POLICY.md](AI_POLICY.md), [docs/style-guide.md](docs/style-guide.md), and [AGENTS.md](AGENTS.md) before opening a pull request. Report security issues privately per [SECURITY.md](SECURITY.md).

---

## License & Attribution

Enmesh Studio builds on [the original Hermes workflow](https://github.com/PermissionWest9850/hermes-kobra-s1) by PermissionWest9850, which established the FreeCAD export and OrcaSlicer command sequence. The inherited source and its author retain the MIT copyright notice in [LICENSE](LICENSE). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for external tool notices and derived material.
