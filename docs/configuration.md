# Configuration & Deployment

This guide covers requirements, server options, OrcaSlicer preset catalogs, reverse-proxy networking, OIDC authentication, the conversational CAD assistant, and slice review reports for **Enmesh Studio**.

---

## Requirements

- **Python 3.11+** (`requirements-oidc.txt` is only required when enabling OIDC sign-in).
- **Isolated CAD worker:** A Linux container runtime and local CAD supervisor for design, import, and mesh export. See [cad-worker.md](cad-worker.md).
- **OrcaSlicer:** An installed `OrcaSlicer` binary plus a matching JSON preset catalog, exported presets, or named profiles.
- **Browser:** Any modern desktop or mobile browser.

FreeCAD and OrcaSlicer are separate programs with their own licenses. Enmesh Studio does not distribute their binaries or stock presets. Review the terms that apply to your installation and distribution: [FreeCAD license](https://github.com/FreeCAD/FreeCAD/blob/main/LICENSE) · [OrcaSlicer license](https://github.com/OrcaSlicer/OrcaSlicer#license).

---

## Server CLI & Profile Files

Run the server on the host that has FreeCAD and OrcaSlicer installed:

```bash
python3 -m workbench \
  --data-dir /path/to/jobs \
  --freecad /path/to/FreeCAD \
  --orca /path/to/OrcaSlicer \
  --port 8765
```

Keep `--data-dir` outside the repository and include it in backups—it stores saved printer profiles and each job's settings snapshot. The `/health` endpoint returns service health for monitoring.

### Legacy `--profiles` File (Optional)

New installations can omit `--profiles` and manage slicing profiles in **Settings → Printer profiles**. Existing installations can continue passing `--profiles /path/to/profiles.json` listing absolute paths to three complete settings files alongside profiles saved in Settings:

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

A profile is a compact record referencing one set of slicer inputs while keeping installed Orca presets as the source of machine and material settings.

### Single-Solid Document Rule

Imported FreeCAD documents must be trusted and contain one finished solid. The exporter skips intermediate features in a Part Design body and rejects ambiguous multiple solids.

---

## OrcaSlicer Preset Catalog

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

Mount the catalog read-only when running in a container. In **Settings → Printer profiles → Add profile**, browse machines, nozzles, processes, and filaments, or import custom standalone/inherited Orca JSON presets.

---

## Network & Reverse-Proxy Access

By default, Enmesh Studio binds strictly to loopback (`http://127.0.0.1:8765/`). For network access, place an HTTPS reverse proxy in front of the server and pass:

- `--listen` — private bind address
- `--public-origin` — public HTTPS browser origin
- `--trusted-proxy` — reverse proxy IP address

Preserve `Host` and `Origin` headers through the proxy.

> **Security note:** If OIDC is disabled behind a reverse proxy, the proxy **must** authenticate every user before forwarding. In non-OIDC mode, Enmesh Studio grants the `maker` role to every accepted request.

---

## OIDC Sign-In and Roles

Install the optional OIDC dependencies before enabling OIDC:

```bash
python3 -m pip install -r requirements-oidc.txt
```

Register `https://<your-origin>/auth/callback` with your identity provider (for example, Authentik) and set:

| Environment Variable | Value |
| :--- | :--- |
| `STUDIO_OIDC_ISSUER` | Provider issuer URL |
| `STUDIO_OIDC_CLIENT_ID` | Registered OIDC client ID |
| `STUDIO_OIDC_CLIENT_SECRET_FILE` | Absolute path to a restricted file containing the client secret |
| `STUDIO_OIDC_VIEWER_GROUP` | Group allowed to review saved designs and jobs |
| `STUDIO_OIDC_MAKER_GROUP` | Group allowed to create/revise designs, use the assistant, and slice |

- `maker` includes `viewer` access; users outside both groups cannot open the studio.
- Sessions last 1 hour and check ID token group claims at sign-in (`/auth/login`) without storing or refreshing provider tokens.

---

## Conversational CAD Assistant

Set `OPENAI_API_KEY` in the server environment (default model `gpt-6.2-sol`; override with `OPENAI_MODEL` for any OpenAI model supporting image inputs and structured outputs) and connect the CAD worker via `STUDIO_CAD_SOCKET` or a [hosted FreeCAD service](cad-worker.md#connect-to-a-hosted-freecad-service) in Settings. Importing existing `.FCStd` files requires the CAD worker and works without an API key.

### What Is Sent to the Model Provider

The model provider receives recent chat messages, the design brief, selected modeling context, and monochrome candidate/parent renders when available. `.FCStd` files, slicer profiles, and G-code remain local.

For deeper architecture and prompt/workspace details, see [conversational-cad.md](conversational-cad.md) and [design-workspace.md](design-workspace.md).

---

## Slice Review Reports

Each completed slice report records the source revision, selected profile, generated artifact, SHA-256 hashes, tool choices, and key settings parsed from G-code.

Always verify output against your physical printer and material before printing—a successful slice proves FreeCAD and OrcaSlicer generated a file, not physical printer behavior. Transient failures remain visible in job history and can be retried with their saved snapshots.
