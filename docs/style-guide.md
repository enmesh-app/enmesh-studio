# Enmesh Studio Style Guide

This guide defines engineering, UI/visual design, and copy conventions for **Enmesh Studio**, aligned with the broader [Enmesh Suite](https://enmesh.app).

---

## 1. Python Backend & CAD Worker (`workbench/`, `desktop/`)

- **Python 3.11+ & minimal dependencies:** Prefer the Python standard library for HTTP serving, JSON handling, subprocess orchestration, hashing, and unit tests. Keep optional runtime dependencies isolated (e.g., `requirements-oidc.txt`).
- **Explicit typing & clean boundaries:** Use type annotations on public functions and dataclasses/TypedDicts for structured job, revision, and profile records.
- **Defensive filesystem & subprocess handling:**
  - Treat all uploaded models, preset JSONs, and exchange directories as untrusted input.
  - Use `dir_fd` + `O_NOFOLLOW` where operating on shared exchange directories (`workbench/desktop_exchange.py`) and never interpolate unsanitized user strings into shell commands (`subprocess.run([...], shell=False)`).
- **Idempotent external integrations:** External HTTP clients (`workbench/printbuddy.py`, `workbench/manyfold.py`) must verify SHA-256 checksums / reconcile safely on network timeouts rather than blindly issuing duplicate `POST` uploads.
- **Synthetic test fixtures:** Keep all fixtures under `tests/` synthetic or publicly licensed, with zero real secrets, printer IPs, or private user models.

---

## 2. Visual Design & Brand System

Enmesh Studio shares the Enmesh Suite's machined dark-industrial design system while using **Sky Blue** as its signature component accent:

| Role | Hex | Usage |
| :--- | :--- | :--- |
| Canvas | `#0e1014` | Primary background |
| Elevated Surface | `#14171f` / `#151922` | Cards, panels, drawers |
| Hairline Border | `#222732` / `#262c39` | 1px structural dividers |
| Primary Text | `#edf0f5` | Headings and active labels |
| Muted Text | `#9aa5b8` / `#7f899c` | Secondary metadata and timestamps |
| Enmesh Studio Accent | `#38bdf8` (`#bae6fd` highlight) | Primary Studio accent, CAD controls |
| Enmesh Umbrella / Hub Accent | `#14b8a6` (`#5eead4` highlight) | Enmesh Hub cross-links |

### Brand Logos
- **Enmesh Studio:** `docs/assets/logos/enmesh-studio.svg` (sky-blue isometric CAD wireframe with dashed back edges & parametric top sketch plane).
- **Enmesh Hub:** `docs/assets/logos/enmesh-hub.svg` (teal hex with radiating spokes).
- **Enmesh Capture:** `docs/assets/logos/enmesh-capture.svg` (amber viewfinder crystal).

---

## 3. Voice, Copy & Attribution

- **Clear, factual engineering copy:** Describe exact observed behavior—never imply that a completed slice proves physical printer behavior.
- **Accurate third-party references:** Describe FreeCAD, OrcaSlicer, Manyfold, and Printbuddy as independent external tools integrated over CLI and open HTTP APIs—never as official partners.
- **Conventional Commits:** Follow [CONTRIBUTING.md](../CONTRIBUTING.md#conventional-commits) for every commit and PR title.
