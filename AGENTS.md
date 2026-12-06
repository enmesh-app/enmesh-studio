# AGENTS.md — Working Agreement for AI Coding Agents

This file defines the architecture invariants, conventions, verification commands, and guardrails for AI coding agents working in **Enmesh Studio** (`enmesh-app/enmesh-studio`). Read this file, [AI_POLICY.md](AI_POLICY.md), and [docs/style-guide.md](docs/style-guide.md) before making non-trivial edits.

---

## 1. Repository Map

```text
enmesh-studio/
├── workbench/
│   ├── cad_worker/         # Isolated FreeCAD CAD worker, modeling, & geometry export
│   ├── static/             # Single-file web UI (index.html)
│   ├── adviser.py          # Conversational CAD assistant & visual review loop
│   ├── auth.py             # OIDC sign-in, session management, & role enforcement
│   ├── desktop_exchange.py # FreeCAD desktop round-trip sync (dir_fd / O_NOFOLLOW)
│   ├── manyfold.py         # Enmesh Hub / Manyfold v0 upload client
│   ├── orca_catalog.py     # Offline OrcaSlicer JSON preset catalog
│   ├── pipeline.py         # FreeCAD → OrcaSlicer slice pipeline & review report
│   ├── printbuddy.py       # Byte-verified Printbuddy G-code handoff & reconciliation
│   ├── profile_store.py    # Printer slicing profiles & settings snapshots
│   ├── projects.py         # Project, revision, & design state persistence
│   └── web.py              # HTTP API & static UI server
├── desktop/                # FreeCAD desktop companion addon
├── tests/                  # Python unittest suite (155+ tests) & optional Playwright UI check
└── docs/                   # Design docs, CAD worker spec, style guide, release process
```

---

## 2. Hard Invariants (Never Violate)

1. **Isolated CAD execution & single-solid safety:**
   - Never execute untrusted FreeCAD modeling code inside the web server process; keep CAD execution isolated in `workbench/cad_worker/`.
   - Preserve single-solid export invariants (skip intermediate Part Design features, reject ambiguous multi-solid exports).
2. **External binary & license boundaries:**
   - Never bundle, commit, or redistribute FreeCAD or OrcaSlicer binaries or stock preset files.
   - Preserve the upstream MIT copyright notice in [LICENSE](LICENSE) and maintain accurate attributions in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
3. **Authentication, OIDC & filesystem boundaries:**
   - Enforce `maker` vs `viewer` role checks on every mutating route; never let a viewer trigger slicing, modeling, desktop sync, or external uploads.
   - Never trust forwarded proxy headers unless `--trusted-proxy` matches the peer address.
   - Keep `dir_fd` / `O_NOFOLLOW` symlink-safe filesystem checks intact in `workbench/desktop_exchange.py` and keep secret/token files outside the repository.
4. **Byte-verified handoffs & idempotency:**
   - Preserve SHA-256 readback verification and `reconcile_only` retry logic in `workbench/printbuddy.py` so network timeouts never create silent duplicate uploads.
5. **Physical printer safety & honest claims:**
   - Simulated tests and G-code review reports do not establish physical printer behavior; never claim hardware support without observed hardware test results.
6. **No implied third-party partnerships:**
   - FreeCAD, OrcaSlicer, Manyfold, and Printbuddy are independent external projects integrated over CLI and open HTTP APIs. Never describe them as official partners or part of the Enmesh Suite.
7. **Synthetic fixtures only:**
   - Never commit real printer credentials, API keys, private models, device serial numbers, or personal data in `tests/` or `docs/`.

---

## 3. Code Style & Tooling Rules

- **Python 3.11+:** Prefer standard library modules (`http.server`, `unittest`, `pathlib`, `json`, `hashlib`, `urllib`) so the core workbench stays lightweight with zero mandatory third-party packages; optional OIDC dependencies live strictly in `requirements-oidc.txt`.
- **Brand logos:**
  - Enmesh Studio mark: `docs/assets/logos/enmesh-studio.svg` (`#38bdf8` sky-blue CAD wireframe on `#0e1218` dark housing).
- **Tests:** Add focused `unittest` regression coverage under `tests/` for every bug fix, parser change, auth rule, or integration state machine change.

---

## 4. Required Verification Before Completing Work

Run the full test suite and inspect the actual output before finishing:

```bash
python3 -m unittest discover -s tests
```

If OIDC auth changed, ensure `requirements-oidc.txt` is installed so OIDC tests execute rather than skipping. For UI changes in `workbench/static/index.html`, verify in a real browser (or via `python3 tests/ui_browser.py` when Playwright + WebKit are available) with zero console errors.

---

## 5. Git & Commit Conventions

- Follow **[Conventional Commits](CONTRIBUTING.md#conventional-commits)** for all commits and PR titles (`feat(cad): ...`, `fix(orca): ...`, `docs: ...`, `ci: ...`, etc.)—enforced automatically in CI.
- Follow **[AI_POLICY.md](AI_POLICY.md)** and disclose substantial AI assistance in PR descriptions.
- Never commit `.env`, token files, job data directories, `__pycache__/`, or external slicer binaries.
- Do not force-push `main` or bypass CI checks.
