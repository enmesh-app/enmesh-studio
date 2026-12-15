# AGENTS.md

This file defines rules, conventions, and verification commands for AI coding agents in Enmesh Studio (`enmesh-app/enmesh-studio`). Read this file, [AI_POLICY.md](AI_POLICY.md), and [docs/style-guide.md](docs/style-guide.md) before making edits.

## 1. Repository Map

```text
enmesh-studio/
├── workbench/
│   ├── cad_worker/         # SolidCraft CLI runner, STL measurement probes, and hosted MCP
│   ├── static/             # Single-file web UI (index.html)
│   ├── adviser.py          # Conversational CAD assistant and visual review loop
│   ├── auth.py             # OIDC sign-in, session management, and role enforcement
│   ├── design.py           # Bounded plate and cup SolidCraft command builders
│   ├── desktop_exchange.py # SolidCraft desktop round-trip sync (dir_fd / O_NOFOLLOW)
│   ├── manyfold.py         # Enmesh Hub / Manyfold v0 upload client
│   ├── orca_catalog.py     # Offline OrcaSlicer JSON preset catalog
│   ├── pipeline.py         # SolidCraft -> OrcaSlicer slice pipeline and review report
│   ├── printbuddy.py       # Byte-verified Printbuddy G-code handoff and reconciliation
│   ├── profile_store.py    # Printer slicing profiles and settings snapshots
│   ├── projects.py         # Project, revision, and design state persistence
│   └── web.py              # HTTP API and static UI server
├── desktop/                # Browser CAD file exchange and migration guide
├── Dockerfile              # Browser workbench image, without CAD or slicer binaries
├── compose.yaml            # Linux loopback quick start
├── tests/                  # Python unittest suite and optional Playwright UI check
└── docs/                   # Design docs, CAD worker spec, style guide, release process
```

## 2. Architecture Rules

1. Isolated CAD execution and single-solid safety:
   - Never execute arbitrary Python scripts for CAD authoring. Check declarative JSON command lists (`{"commands": [...]}`). Block forbidden prefixes (`file.*`, `app.*`, `window.*`, `ui.*`, `shell.*`, `system.*`, `os.*`, `mcp.*`).
   - Run `solidcraft-cli` in temporary directories with secrets stripped from subprocess environment variables.
   - Check `body_count == 1`, `closed == true`, and `volume_mm3 > 0` before saving any revision.
2. External binaries and licenses:
   - Never bundle, commit, or distribute `solidcraft-cli` binaries, OrcaSlicer binaries, or stock preset files.
   - Ship Studio as a browser service in a container. Keep external CAD and slicer tools on operator mounts. Do not restore desktop launcher packaging.
   - Keep the upstream MIT copyright notice in [LICENSE](LICENSE). If you add external material, update [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
3. Authentication and filesystem safety:
   - Enforce `maker` vs `viewer` role checks on every mutating route. Never let a viewer trigger slicing, modeling, desktop edits, or uploads.
   - If `--trusted-proxy` does not match the peer IP address, ignore forwarded proxy headers.
   - Keep `dir_fd` and `O_NOFOLLOW` symlink safety in the optional `workbench/desktop_exchange.py` path and store secret files outside the repository.
4. Byte-matched handoffs and idempotency:
   - Keep `SHA-256` readback matching and `reconcile_only` retry behavior intact in `workbench/printbuddy.py` so timeouts never produce duplicate uploads.
5. Physical printer honesty:
   - Simulated tests and slice reports do not establish physical printer behavior. Never claim hardware compatibility without observed physical printer output.
6. Independent external tools:
   - SolidCraft (`solidcore`), OrcaSlicer, Manyfold, and Printbuddy remain independent projects integrated over CLI and HTTP APIs. Never call them partners or part of the Enmesh Suite.
7. Synthetic fixtures:
   - Never commit real printer credentials, API keys, private models, device serial numbers, or personal data in `tests/` or `docs/`.

## 3. Code Style, Docs, and Brand Assets

- Target Python 3.11+ with standard library modules so core installs need no extra packages. Keep OIDC packages in `requirements-oidc.txt`.
- Write technical documentation and prose in plain English (`simple-english` skill: short sentences, active voice, one word for one meaning, zero violations in `ste_lint.py`).
- Keep the Studio logo at `docs/assets/logos/enmesh-studio.svg` (`#38bdf8` sky-blue wireframe on `#0e1218`).
- Add focused `unittest` regression coverage in `tests/` for bug fixes, parser updates, auth rules, and external clients.

## 4. Required Steps Before You Finish

Run the unit test suite from the repository root and read the full output:

```bash
python3 -m unittest discover -s tests
```

If OIDC auth changed, install `requirements-oidc.txt` so OIDC tests run instead of skipping. For UI edits in `workbench/static/index.html`, inspect the UI in a browser with zero console errors.

## 5. Git and Commit Rules

- Use [Conventional Commits](CONTRIBUTING.md#conventional-commits) on all commits and pull request titles (`feat(cad): ...`, `fix(orca): ...`, `docs: ...`, `ci: ...`).
- Follow [AI_POLICY.md](AI_POLICY.md) and disclose major AI assistance in pull request descriptions.
- Never commit `.env`, token files, job data directories, `__pycache__/`, or external slicer or CAD binaries.
- Never force-push `main` or bypass CI checks.
