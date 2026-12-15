# Enmesh Studio Style Guide

This guide defines code, UI, and doc standards for [Enmesh Suite](https://enmesh.app) Studio code.

## 1. Python Backend and CAD Worker (`workbench/`)

- Target Python 3.11+ and prefer the standard library for HTTP serving, JSON parsing, subprocesses, hashing, and unit tests. Keep optional packages isolated in `requirements-oidc.txt`.
- Add type annotations on public functions and use dataclasses or TypedDicts for job, revision, and profile records.
- Treat uploaded models, preset files, and exchange directories as untrusted input.
- Ship a browser workbench in a container. Keep SolidCraft and slicer binaries on optional, read-only operator mounts. Make browser file exchange work without a desktop helper.
- Use `dir_fd` and `O_NOFOLLOW` on shared exchange directories (`workbench/desktop_exchange.py`) and call `subprocess.run([...], shell=False)` instead of shell strings.
- External HTTP clients (`workbench/printbuddy.py`, `workbench/manyfold.py`) must compare `SHA-256` checksums and reconcile on network timeouts rather than sending duplicate `POST` uploads.
- Keep fixtures under `tests/` synthetic or publicly licensed with zero real secrets, printer IPs, or private models.

## 2. Visual Design and Brand System

Enmesh Studio shares the dark workshop palette of the Enmesh Suite with Sky Blue as its component accent:

| Role | Hex | Usage |
| :--- | :--- | :--- |
| Canvas | `#0e1014` | Primary background |
| Card Surface | `#14171f` / `#151922` | Cards, panels, drawers |
| Hairline Border | `#222732` / `#262c39` | 1px structural dividers |
| Primary Text | `#edf0f5` | Headings and active labels |
| Muted Text | `#9aa5b8` / `#7f899c` | Secondary metadata and timestamps |
| Enmesh Studio Accent | `#38bdf8` (`#bae6fd` highlight) | Primary Studio accent and CAD controls |
| Enmesh Hub Accent | `#14b8a6` (`#5eead4` highlight) | Enmesh Hub cross-links |

Suite logos live in `docs/assets/logos/`:

- `enmesh-studio.svg`: sky-blue isometric CAD wireframe with dashed back edges and parametric sketch plane.
- `enmesh-hub.svg`: teal hex with radiating spokes.
- `enmesh-capture.svg`: amber viewfinder brackets locking onto a 3D crystal.

## 3. Voice, Copy, and Documentation

- Write technical documentation and prose in plain English (`simple-english` skill): short sentences, active voice, simple tenses, condition before command, one word for one meaning, and zero filler words.
- Run `ste_lint.py` on edited Markdown files before opening a pull request.
- State exact observed behavior and never imply that a completed slice proves physical printer results.
- Describe SolidCraft (`solidcore`), OrcaSlicer, Manyfold, and Printbuddy as independent external tools integrated over CLI and HTTP APIs. Never call them partners.
- Name features and code identifiers by task. Use “decision model” for a model that evaluates specific choices.
- Use provider names for setup, data transfers, and compatibility. Keep attribution and protocol identifiers intact.
- Follow [CONTRIBUTING.md](../CONTRIBUTING.md#conventional-commits) for every commit and PR title.

## Model views

Hub and Studio use the [same gear](https://github.com/enmesh-app/enmesh/blob/main/docs/assets/enmesh-gear.stl) for comparison. In print coordinates, Z points up. The camera looks toward the center from the direction (8, -12, 11) with a roll of -0.44 radians.

Both apps use a dark grid, a teal surface, light from the upper left, and a cool rim light. Amber labels show width, depth, and height in millimeters. On an assembly, an amber box marks the selected body. The footer keeps the overall size visible.

Studio draws the model from local CAD data. Dense models can use a detailed image at the home angle. Rotation uses the smaller mesh. If the render exceeds its limit, Studio keeps the smaller mesh and measured dimensions. Select the model and use the left or right arrow to rotate it. Press Home to reset the view.
