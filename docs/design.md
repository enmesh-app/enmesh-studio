# Enmesh Studio design

Studio accepts SolidCraft (`.sc`) and STEP (`.step`, `.stp`) documents.
You can export a mesh without a local slicer or printer connection.

## Slicer compatibility

Studio can run a slicer on the server or exchange files with a desktop slicer.
The built-in preset browser supports OrcaSlicer.

| Slicer | Run from Studio | Use on the desktop |
| --- | --- | --- |
| OrcaSlicer | Yes, with browser or server profiles | Open STL |
| PrusaSlicer | Yes, with a server profile | Open STL |
| Bambu Studio, UltiMaker Cura, Anycubic Slicer Next | File exchange only | Open STL |
| Other slicers | File exchange only | Open a supported STL or STEP file |

Local slicing tests cover G-code generation with OrcaSlicer 2.5.3 and PrusaSlicer 3.0.0-alpha11.
Desktop review needs plain text G-code.
Studio records the revision you select and the file hash.
Make sure that the desktop slicer used the revision you selected.
See [desktop review](design-workspace.md#use-a-desktop-slicer) and [local setup](configuration.md#local-slicers).

## Profile scope

Each local job copies the selected profile and records the source, mesh, profile and output hashes.
OrcaSlicer uses machine, process and filament presets plus an optional plate type.
PrusaSlicer uses one configuration file.
You can save multiple profiles for one printer.

Before printing, compare the selected profile with the installed nozzle, usable bed area, and travel limits.
Make sure that the printer firmware supports the start and end commands.
A slice report describes the generated file. It cannot establish whether a printer can run it.

Printbuddy stores its own printer configuration. See the [OrcaSlicer preset guide](https://github.com/OrcaSlicer/OrcaSlicer/wiki/how_to_create_profiles) and [Printbuddy printer model](https://github.com/vmhomelab/printbuddy/blob/v0.2.5.5/backend/app/models/printer.py).

## Design a part in the browser

Open the [sketch editor](design-workspace.md#build-a-part) and load the mounting plate template.
Set the plate dimensions and hole spacing to match the hardware.
Inspect the solid and measure the hole positions before you save.

Studio saves an editable SolidCraft document. Download STEP for another CAD tool or STL for a slicer.
You can also [describe the part to an assistant](conversational-cad.md) or import a design from the Import tab.

## Slice an assembly

Each body needs a unique name, a closed surface and a positive volume.
The preview shows the entire assembly.
Only a maker can import a model or start a slice.

1. Import the document and select Preview model.
2. Select Prepare slice.
3. Under Parts to slice, select a body to see its dimensions and volume.
4. To slice all bodies together, select Entire plate.
5. Review the spacing and bed contact before you slice the plate.
6. For a local slicer, select a profile and click Slice selection.
7. For file exchange, select Export selection as STL.

Plate export keeps the relative positions of the bodies.
Studio does not arrange the parts or move each body to the bed.
A retry uses the same selection and mesh.
The [CAD worker guide](cad-worker.md#use-an-external-mcp-client) describes assembly imports and exports for external clients.

## Access for a shared installation

An HTTPS installation can use OpenID Connect for sign-in. The server verifies the identity provider response and assigns a role. A viewer can inspect saved designs, revisions, jobs, and downloadable files. A maker can create designs, request edits, upload models, slice, and retry jobs.

## Printbuddy library handoff

A maker can save a ready slice from Job review. Enmesh Studio compares the G-code against its job report and reads the uploaded file back from Printbuddy. After readback, the job links to the library file in Printbuddy. Starting a print remains a separate operator action inside Printbuddy.
