# Conversational SolidCraft authoring

A maker describes a part, inspects its measured geometry, and requests changes in the same conversation. Each accepted build saves an editable `.sc` design, a `.step` interchange file, and a checked `.stl` mesh. The maker can use a local profile or [a desktop slicer](design-workspace.md#use-a-desktop-slicer).

## Product boundary

The assistant returns a strict JSON command script (`{"commands": [{"command": "...", "params": {...}}]}`) executed by `solidcraft-cli` over `solidcore`. It composes `parameters.add`, `parameters.change`, sketches, extrusions, lofts, revolves, sweeps, holes, shells, fillets, chamfers, and Boolean operations. Studio executes zero arbitrary Python scripts.

The current workflow targets single closed solids (`body_count == 1`, `closed == true`). Multi-body assemblies require explicit body selection in a later milestone.

## A turn in the studio

1. A maker describes the part, its use, and key millimeter dimensions. If a missing dimension affects fit or intent, the assistant asks one focused question.
2. For an edit, the assistant starts from the selected parent `.sc` file and its measured feature, parameter, and preview context.
3. The worker checks `program.json` and runs `solidcraft-cli run` against a private temporary copy of the parent document.
4. `solidcraft eval` and STL ray probes check single-solid closure, parameterized timeline features, and every numeric tolerance rule.
5. `visual_views.py` renders four monochrome views of the STL for TypeSafe Jev visual gating and optional frontier review.
6. Only a build that passes geometry, dimension, editability, and visual gates commits an immutable revision.

## Ownership and evidence

| Component | Input | Responsibility |
| :--- | :--- | :--- |
| Conversation controller (`adviser.py`) | User text, parent context, previous script | Return a question or a checked JSON command batch. Keep provider API keys here only. |
| SolidCraft worker (`cad_worker/solidcraft.py`) | JSON script, optional parent `.sc` or `.step`, dimension checks | Reject forbidden commands, run `solidcraft-cli`, run `solidcraft eval`, and measure STL probes. |
| Visual review (`visual_views.py`, `typesafe_gate.py`) | Exported STL or bounded `<= 2500`-face preview | Render monochrome views, score silhouette fidelity, and trigger local repair or recomposition on failure. |
| Project store (`projects.py`) | Tested `.sc`, `.step`, `.stl`, `program.json`, report | Commit immutable revision records with SHA-256 digests and parent lineage. |
| Slice pipeline (`pipeline.py`, `web.py`) | Selected `.sc` or `.step` revision, profile snapshot | Check source and mesh digests, slice with the selected local engine, and inspect executable G-code commands. |

Keep binary model files, credentials, machine profiles, unrelated projects, and raw worker stderr local. Treat all feature labels and worker error messages as untrusted data.

### Geometry checks and repair

`workbench/cad_worker/measurements.py` evaluates four geometric check kinds in pure Python over the exported STL and parameter table:

- `extent`: bounding-box span of the final closed solid on `x`, `y`, or `z`.
- `feature_extent`: measured value of a named SolidCraft parameter (or feature bounds).
- `material_span`: continuous solid interval on an axis ray through `origin_mm` containing `anchor_mm`.
- `void_span`: bounded air gap or bore width with solid material on both sides.

When a build step fails (`CAD build failed at step N (command): ...`) or a measurement check fails, Studio returns bounded structured diagnostics without leaking user secrets. When attempts run out, Studio preserves the previous accepted revision.
