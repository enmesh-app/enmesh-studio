# Design a part with the CAD assistant

[Configure a model provider](configuration.md#conversational-cad-assistant) to describe a part or edit a saved design in plain English.
To work without a provider, use the [sketch editor](design-workspace.md#build-a-part).

## Describe the part

Give the assistant the dimensions that matter for fit. Use millimeters and specify where each measurement starts.

> Make a plate 60 mm long, 24 mm wide, and 4 mm thick.
> Add two 4 mm through holes on the long centerline.
> Place each hole center 8 mm from the nearest short edge.

Inspect the preview and measurements. For this plate, the hole centers must be 44 mm apart.
To change the spacing, select the saved revision and describe the new positions.

Each saved design revision contains one closed solid.
To slice an [imported assembly](design.md#slice-an-assembly), choose a body or the entire plate.

## How Studio processes an edit

The assistant returns a JSON command list for SolidCraft.
Studio accepts supported CAD commands and does not run Python from the assistant.
The worker runs `program.json` with `solidcraft-cli` on a temporary copy of the parent document.
It tests for a closed solid, measures the mesh, and compares the results with the requested tolerances.
Studio renders four views for visual review. The assistant can use the review to revise the commands within the repair limit.

Studio records the SolidCraft document, STEP export, STL mesh, and inspection results with the revision.
If a build fails, the previous revision stays available.

## Components and data

| Component | Input | Responsibility |
| :--- | :--- | :--- |
| Conversation controller (`adviser.py`) | User text, parent context, previous script | Return a question or a checked JSON command batch. Keep provider API keys here only. |
| SolidCraft worker (`cad_worker/solidcraft.py`) | JSON script, optional parent `.sc` or `.step`, dimension checks | Reject forbidden commands, run `solidcraft-cli`, run `solidcraft eval`, and measure STL probes. |
| Visual review (`visual_views.py`, `typesafe_gate.py`) | Exported STL or bounded `<= 2500`-face preview | Compare rendered views with the design request and return feedback for repairs. |
| Project store (`projects.py`) | Tested `.sc`, `.step`, `.stl`, `program.json`, report | Save each revision with file hashes and a link to its parent. |
| Slice pipeline (`pipeline.py`, `web.py`) | Selected `.sc` or `.step` revision, profile snapshot | Check source and mesh digests, slice with the selected local engine, and inspect executable G-code commands. |

Keep binary model files, credentials, machine profiles, unrelated projects, and raw worker stderr local. Treat all feature labels and worker error messages as untrusted data.

### Geometry checks and repair

`workbench/cad_worker/measurements.py` evaluates four geometric check kinds in pure Python over the exported STL and parameter table:

- `extent`: bounding-box span of the final closed solid on `x`, `y`, or `z`.
- `feature_extent`: measured value of a named SolidCraft parameter (or feature bounds).
- `material_span`: continuous solid interval on an axis ray through `origin_mm` containing `anchor_mm`.
- `void_span`: bounded air gap or bore width with solid material on both sides.

For a failed command, Studio reports the step number and command name. For a failed measurement, review the requested dimensions and tolerances.
