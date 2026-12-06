# Enmesh Studio design

Enmesh Studio accepts a SolidCraft (`.sc`) or STEP (`.step`, `.stp`) document and applies one named slicing profile. It exports an STL mesh, runs the installed OrcaSlicer, and presents a downloadable G-code file with a review report. The report records source, settings, output hashes, executable tool selections, and temperature instructions.

## Profile scope

A profile has an ID, a display name, and three settings files: machine, process, and filament. Plate type is optional. An installation can have more than one profile for the same machine. On submission, each job copies its settings. Slicing needs zero network addresses or printer credentials.

This split follows native Orca machine, process, and filament presets. Printbuddy keeps connection and provider settings on a printer instance separately. [Orca preset design](https://github.com/OrcaSlicer/OrcaSlicer/wiki/how_to_create_profiles) · [Printbuddy printer model](https://github.com/vmhomelab/printbuddy/blob/v0.2.5.5/backend/app/models/printer.py)

## Design a part in the browser

The [conversational SolidCraft guide](conversational-cad.md) describes the interactive planning loop, STL probes, and visual review gate. `workbench/design.py` also provides bounded JSON generators for rectangular plates and open cups.

If a maker asks for a `60 x 24 x 4 mm` mounting plate with two `4 mm` through-holes, Studio creates a parametric `.sc` document. Studio also exports `.step` and `.stl` files and displays interactive measured previews. Uploading an external `.sc` or `.step` model remains available in the Import tab.

Only closed single solids (`body_count == 1`) pass inspection. The server enforces `viewer` vs `maker` access rules on every route.

## Access for a shared installation

An HTTPS installation can use OpenID Connect for sign-in. The server verifies the identity provider response and assigns a role. A viewer can inspect saved designs, revisions, jobs, and downloadable files. A maker can create designs, request edits, upload models, slice, and retry jobs.

## Printbuddy library handoff

A maker can save a ready slice from Job review. Enmesh Studio compares the G-code against its job report and reads the uploaded file back from Printbuddy. After readback, the job links to the library file in Printbuddy. Starting a print remains a separate operator action inside Printbuddy.
