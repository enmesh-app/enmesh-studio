# Enmesh Studio design

Enmesh Studio accepts a SolidCraft (`.sc`) or STEP (`.step`, `.stp`) document and applies one named slicing profile. It exports an STL mesh, runs the installed OrcaSlicer, and presents a downloadable G-code file with a review report. The report records source, settings, output hashes, executable tool selections, and temperature instructions.

## Profile scope

A profile has an ID, a display name, and three settings files: machine, process, and filament. Plate type is optional. An installation can have more than one profile for the same machine. On submission, each job copies its settings. Slicing needs zero network addresses or printer credentials.

This split follows native Orca machine, process, and filament presets. Printbuddy keeps connection and provider settings on a printer instance separately. [Orca preset design](https://github.com/OrcaSlicer/OrcaSlicer/wiki/how_to_create_profiles) · [Printbuddy printer model](https://github.com/vmhomelab/printbuddy/blob/v0.2.5.5/backend/app/models/printer.py)

## Design a part in the browser

The [conversational SolidCraft guide](conversational-cad.md) describes the interactive planning loop, STL probes, and visual review gate. `workbench/design.py` also provides bounded JSON generators for rectangular plates and open cups.

If a maker asks for a `60 x 24 x 4 mm` mounting plate with two `4 mm` through-holes, Studio creates a parametric `.sc` document. Studio also exports `.step` and `.stl` files and displays interactive measured previews. Uploading an external `.sc` or `.step` model remains available in the Import tab.

## Slice an assembly

Each body needs a unique name, a closed surface and a positive volume.
The preview shows the entire assembly.
Only a maker can import a model or start a slice.

1. Import the document and select Preview model.
2. Select Prepare slice.
3. Under Parts to slice, select a body to see its dimensions and volume.
4. To slice all bodies together, select Entire plate.
5. Review the spacing and bed contact before you slice the plate.
6. Select a profile and click Slice selection.

Plate export keeps the relative positions of the bodies.
Studio does not arrange the parts or move each body to the bed.
A retry uses the same selection and mesh.
The [CAD worker guide](cad-worker.md#use-an-external-mcp-client) describes assembly imports and exports for external clients.

## Access for a shared installation

An HTTPS installation can use OpenID Connect for sign-in. The server verifies the identity provider response and assigns a role. A viewer can inspect saved designs, revisions, jobs, and downloadable files. A maker can create designs, request edits, upload models, slice, and retry jobs.

## Printbuddy library handoff

A maker can save a ready slice from Job review. Enmesh Studio compares the G-code against its job report and reads the uploaded file back from Printbuddy. After readback, the job links to the library file in Printbuddy. Starting a print remains a separate operator action inside Printbuddy.
