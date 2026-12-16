# Design workspace

You can draw a part, revise it and prepare a slice without a model provider.
Studio always uses the local SolidCraft CLI for sketches. The hosted worker setting applies to other workflows.
Conversation requires a separate model provider.
Only makers can save revisions and prepare slices.

## Build a part

1. Select Sketch and then Open workbench.
2. Choose a template. For a custom outline, choose Blank polygon.
3. Select Load template. Give your design a name.
4. For a polygon, click each corner once in order.
5. Set the template dimensions or edit the profile and its depth.
6. Inspect the draft in the solid view.
7. Select Build and save revision.
8. Review the measurements in the model view.

Studio joins the last corner to the first.
You can enter the coordinates with Add vertex instead of a pointer.
The sketch shows profiles on the selected plane at all depths.
The model view shows the solid that SolidCraft built.

## Size a mechanical part

Choose **Sketch**, then **Open workbench**. Under **Start from**, choose a mechanical part and select **Load template**.
Enter dimensions in millimeters. You can do this without an assistant.

| Template | Set these dimensions | Studio calculates |
| --- | --- | --- |
| Window plate | Hole spacing along X and Y, edge margin, thickness, opening, hole and seat sizes | The outside size and four counterbore positions around the centered opening |
| Stepped flange | Spacing between opposite bolt holes, edge margin, hub, bore, bolt hole and heights | The outside diameter, four bolt positions and full bore depth |
| Cable tray | Post spacing, edge margin, wall, floor, height, posts, holes and notch | The cavity and four posts with holes that stop at the floor |

For example, select **Window plate**. Set **Spacing X** to 80 and **Edge margin** to 8.
Studio adds one margin at each end. The plate spans 96 mm along X.
The margin runs from the hole center to the outside edge.
To check the pitch again during draft review, select holes 4 and 6 and enter 80 mm.

Check **Outside size** and the solid. If a hole overlaps a wall, adjust the margin or hole size.
Select **Build and save revision**. To resize the part later, select **Edit sketch**.
Use a variant name to distinguish sizes. Each save keeps the earlier revision.

To move one feature independently, select **Customize sketch**.
The sketch keeps its formulas. You can now replace a formula or add a feature.
Studio stops applying the template checks. The ordinary solid checks still apply.
Use **Undo** to return to the linked template.

## Match measurements

You can type directly into the template fields. If you have a note with several sizes, an assistant can suggest which field fits each size.

1. Load a window plate, stepped flange or cable tray. Select **Match measurements**.
2. Give each size in millimeters. For a tray, try “Floor 3 mm, outside depth 64 mm, wall 4 mm, outside width 102 mm.”
3. Choose how to share the note. **Ask assistant** sends it and the template fields to the [configured provider](configuration.md#conversational-cad-assistant). The provider can charge for this request.
   To use your own app instead, expand **Use another app**. Select **Copy prompt**, paste it into the app, then paste the JSON reply into Studio. Select **Check reply**.
4. Check each match, the proposed inputs and the outside size. A model can choose the wrong field and still produce a valid solid.
5. Select **Apply to sketch** and inspect the solid. **Undo** reverses the whole edit. To keep the changes, choose **Build and save revision**.

The assistant picks field names. Studio uses the numbers you typed and calculates the spacing.
With a 9 mm edge margin, a tray 102 mm wide has 84 mm between post centers.
Your current sketch and its other values stay in Studio.

Use up to 12 measurements per note. Give one value per field, from 0.01 mm to 1000 mm.
If a size conflicts with another, correct the note or enter the sizes directly.
If an app adds formatting, copy just the JSON object between the braces. Remove code fences and surrounding text.
After you edit the note, copy a fresh prompt. Studio checks that the reply matches it.

## Model a part interactively

Select Both to see the sketch and the solid together.
On small screens, select Sketch or Solid for a larger view.
The local worker rebuilds the preview after each edit.
Only Build and save revision records a new revision.

- Select a profile in the sketch or choose it in Features.
- Drag the profile to move it.
- Drag a square to resize a rectangle or circle, or to move a polygon corner.
- Use Snap to choose the movement increment in millimeters.
- Drag the arrow on the solid to change the selected extrusion depth.
- Use the depth bar or its plus and minus buttons for small changes.

A drag changes the shared dimension behind a linked field.
For example, the mounting plate and its two through holes share `thickness`.
Drag the depth arrow to extend all three features together.
Undo reverses a complete drag.
Use the dimension fields for exact values.

If the preview fails, review the message in Solid.
For example, a cut outside the plate removes no material.
Move the cut back onto the plate or use Undo.
The last saved revision stays intact.

When you rotate a complex part, Studio can show a simpler mesh.
Look for **Simplified view** below the model.
If the extra preview export times out, Studio uses the original mesh to draw the preview.
This leaves the saved model, STEP file and STL mesh intact.

## Review an external draft

For a known size, select Edit sketch and change the shared dimension yourself.
If you want a second opinion, ask an external assistant for one numeric change.
You need a saved sketch with a named number on the latest revision.
Formulas stay in the sketch. Studio recalculates the features that use that number.

### Try a block

1. Open the workbench. Choose Block, select Load template, then select Build and save revision.
2. Select Review external draft. Choose `BlockLength`.
3. Select **View prompt**. It includes the dimension name, value, overall size and a reference code.
   It omits your project name, files, conversation and credentials.
4. Select Copy prompt. Paste it into your own client and add a request.

   > Change BlockLength from 20 to 25 mm along X. Keep Y at 10 mm and Z at 3 mm.

5. Choose **Overall X** and enter a target of 25 mm in Studio.
6. Paste only the JSON reply into Studio. Select Check draft.
7. Compare the current and proposed dimensions. For this block, only the length and overall X change.
8. Select Dismiss to leave the original alone. To keep the change, select Save new revision.

Studio accepts only `ref`, `dimension`, `value_mm` and `size_mm`.
The last field lists the expected X, Y and Z sizes in millimeters.
Keep the reference from your own prompt. It identifies the revision and dimension.
Studio builds its own CAD commands and checks a temporary solid on the local worker.
Each overall size must match the proposal within 0.001 mm.
If the size differs, check the sketch and linked features. Never guess a size to pass the check.

If you edit the reply, check it again. If a newer revision exists, open it and copy a fresh prompt.
Closing the review before approval discards the draft.
Studio checks the solid again on save and keeps the previous revision.
A save never slices the part, queues a job or starts a printer.

### Check a size or hole spacing

**Draft dimensions only** checks the three sizes in the reply.
To check your own requirement too, enter one target in Studio.
The target stays out of the copied prompt. Studio never guesses it from your request.
For **Overall X**, **Overall Y** or **Overall Z**, Studio measures the new solid.

For **Hole center spacing**, choose two active circular cuts on the same plane and offset.
The list shows the feature numbers and current sketch coordinates in millimeters.
Studio recalculates the center distance from the new sketch dimensions.
This checks the design. Measure the printed part to check the fit.

For example, each hole center sits 8 mm from its end of a plate.
A 104 mm plate puts the centers 88 mm apart. For an 80 mm target, the plate must span 96 mm.
Studio blocks a difference greater than 0.001 mm. If you change the target or either hole, check the draft again.
Studio repeats the check on save. Open **Model details** to see the target and result for that revision.

### Client access and limits

Sign in through your own client. Check the account and available quota first.
Disable paid overages and unrelated tools. If billing is unclear or quota runs out, stop and edit the sketch directly.
Studio never needs your subscription credentials. It does not launch the client or send it data.
Keep the CAD worker token private. Anyone with that token can run CAD operations.

In the [Studio trial](https://github.com/enmesh-app/enmesh-studio/issues/68), each client received one sample prompt.

| Client | Access and limits | Result |
| --- | --- | --- |
| Codex CLI 0.177.4 | ChatGPT sign-in with plan usage available | Correct length and all three sizes |
| Antigravity CLI 1.5.31 | Google sign-in with Gemini quota in both the five-hour and weekly windows. AI credits off. | Correct length and all three sizes |

The manual edit and both replies produced the same CAD commands.
Each result was one closed 25 × 10 × 3 mm solid with a volume of 750 mm³.
These checks cover geometry. Check the fit of the actual part separately.

## Measure the draft

1. Drag the solid to rotate it.
2. Select Measure.
3. Select two points on the visible surface.
4. Read the straight-line distance below the solid.

A new pair of points starts another measurement.
Home resets the view.
The arrow keys rotate the solid while it has focus.
The size below the model gives the overall dimensions from SolidCraft.
Point distances use the preview mesh and are approximate.
Studio labels simplified meshes on complex parts.
Use the dimension fields and a physical test for a critical fit.

## Edit features

A feature adds or cuts material.
Studio applies the features in order.
Each active feature must change the volume and leave one closed solid.

- Select a feature to change its dimensions, plane or operation.
- Use XY, XZ or YZ for the sketch plane.
- Set the plane offset to move the start of the extrusion.
- Click empty grid space to position the center of a circle or rectangle.
- For polygons, enter the coordinates of each corner relative to the origin of the profile.
- Use Copy for another feature with the same dimensions.
- Use Up and Down to change the order.
- Select Suppress to skip a feature or Enable to restore it.

Numbers without a unit use millimeters.
A shared dimension controls each field that names it.
For example, set `thickness` to 6 on the mounting plate.
The plate and both holes now have a depth of 6 mm.
Set one hole depth to `thickness-2` for a blind hole.
Use parentheses and +, -, * or / in a formula.
For example, enter `(2 in + 4 mm)/2` or `2.5 cm`.
Multiply or divide a length by a number without a unit.
On the mounting plate, change `width` and `hole`.
Both centers stay `margin` millimeters from the edges.
Drag a hole to change this shared margin.
Use up to 32 features, 24 shared dimensions and 256 commands.
An extrusion uses five commands.
A counterbore uses five more.

Undo and Redo affect the current draft.
If a build fails, correct the draft or use Undo.
Studio keeps the last successful revision.

## Recover a sketch draft

After an edit, check **Draft saved** and its time at the bottom of the workbench.
Studio saves a copy in this browser, even before the first build or after a failed build.
If you see a storage warning, keep the tab open and save a revision before you leave.

1. Return to Studio in the same browser profile and workspace. If your session expired, sign in with the same account.
2. Select **Sketch drafts** below the design title. Find the sketch by name, time and parent revision.
3. Select **Compare** to see the changes since the latest save. Check the dimensions and operations.
4. Select **Restore**. If a newer revision exists, read the warning and choose whether to restore the older draft.
5. Edit the sketch or select **Preview solid**. To keep the result, select **Build and save revision**.

Restore opens the inputs and operations with the preview paused. It starts no build, AI request, slice or print.
Undo history starts again. A save adds a revision and keeps earlier revisions.
If another tab changed the same draft, Studio keeps your next edit in a separate draft.
If the design changed again before you saved, reopen the draft and compare it again.

### Storage and cleanup

Each draft can hold up to 32 KiB of sketch data. Browser storage limits also apply.
Use HTTPS or localhost with Web Crypto, Web Locks and site storage enabled.
Studio encrypts drafts for your account and workspace. A local installation without sign-in has one shared maker.
Drafts exclude model files, credentials and conversations. They stay on this device.

To remove one draft, select **Discard** and approve the removal. A successful save removes the matching draft.
Signing out of Studio clears your drafts in this browser for this workspace. Session expiry alone keeps them.
Clearing site data, closing a private browsing session or losing the workspace key can also remove access.
Keep important work in saved revisions.

## Link profiles

Select a second profile on the same plane.
Open Sketch constraints and select a reference feature.
Choose a relationship and select Link selection.
The link replaces the selected coordinates or size with a formula.
For example, `-F1.x` mirrors the first coordinate of feature F1 about zero.
The reference keeps its F number in any order.
Enter a number to remove a link.
If a reference forms a cycle, remove a link or use Undo.
If a reference disappears, restore the source or replace the formula.

For repeated circles or rectangles, open Linear pattern.
Set the count and pitch, the distance between centers.
Select Repeat profile.
Each copy links to the original dimensions and position.
Review the order before you cut material.

## Shape the solid

- For the first XY rectangle, use Corners to round or bevel the vertical edges.
- Select Shell to remove the top and specify the wall thickness.
- For a circular cut, select Add counterbore to widen the end at full depth.
- For a turned part, draw a profile beside a sketch axis at zero plane offset.
- Select Revolve under Method to turn the profile a full circle about that axis.

Use a plain profile for a revolution.
Inspect the solid view for the result of each operation.

## Size a pocket

1. Open Hardware dimensions.
2. Choose a component.
3. Measure your component and compare it with the reference dimensions.
4. Enter the space on each side.
5. Select Add pocket.
6. Set the center, plane offset and depth for your part.

Studio adds the allowance to both sides of the width and height.
The depth starts at the listed component thickness.
The pocket is a rectangular estimate.
Allow room for cables, ports and mounting hardware.

## Test a fit

The fit test strip has four holes.
The adjustments apply once to the full diameter.
For an 8 mm pin, the sliding hole has a diameter of 8.15 mm.

| Left to right | Change in diameter |
| --- | ---: |
| Press | −0.10 mm |
| Snug | +0.05 mm |
| Sliding | +0.15 mm |
| Free | +0.35 mm |

Print the strip with the same material and orientation as the part.
Measure the result before you choose a fit.
If you change the pin size, leave enough space between the holes.
Use Diameter ± to enter your own adjustment.
Print advice never changes a slicer profile.

The [Printables article](https://www.printables.com/article/turn-gemini-into-a-master-3d-printing-parametric-c-YNYDwjZ) describes Shane Kelley’s approach.
Studio uses 81 positive dimension sets from the [hardware catalog](https://github.com/Gaming2Gamers/Skills/blob/0383491a9beb68d120168edf14cb40493bb26bd7/skills/three-d-printer/cad_library/manifest.json).
It omits a zero-size record.
The [fit data](https://github.com/Gaming2Gamers/Skills/tree/0383491a9beb68d120168edf14cb40493bb26bd7/skills/three-d-printer) provides starting values.
Measure the fit on your printer.

## Reopen and slice

1. Open Designs and choose a saved design.
2. Choose a revision from the list below the model.
3. Select Edit sketch to revise a manual design.
4. Save a new revision and review the solid.
5. Open **Download** below the preview. Choose the SolidCraft document, STEP file or STL mesh.
6. To slice the selected revision, select Prepare slice.
7. For a local slicer, choose the engine and profile under Slice with.
8. Select Slice revision.
9. Review the G-code and the report.

Edits to older revisions create new revisions.
Studio preserves the original.
Imports, desktop edits and assistant revisions have no manual sketch history.
Use Sketch to start a separate design from those views.
For an assembly, import the file and select a body or the entire plate.
Preparing a slice never starts a printer.

## Adapt an existing part

1. Select Import a model.
2. Choose one closed SC or STEP solid.
3. Select Preview model.
4. Select Keep original and adapt.
5. Name the variant.
6. Move and size the first cutout.
7. Review the result in Solid.
8. Select Build and save revision.

Studio stores the original file and a separate SC copy.
To recover the exact upload, open **Download** and select **Download original**.
STEP provides geometry without the original sketch history.
SC retains the source features in the copy.
The editor changes new features only.
For an assembly, export one solid first.
Convert a mesh to a solid before import.

To start from a saved part, select its revision. Open **More** and choose **Adapt revision**.
Add a pocket, a connector cutout, a mounting hole or a boss under Hardware edits.
For a boss, set the plane offset so the cylinder touches the part.
For a hole, choose the diameter and fit adjustment.
The dashed box shows the source limits.
The sketch shows your edits inside or outside that box.
The solid view includes the source.

A catalog pocket adds shared dimensions for width, height, depth and space per side.
Replace estimates with your own measurements.
Select Measured under Dimension source for that feature.
Studio saves the dimensions and fit choices in each revision.

To make a second variant, open an earlier revision and select Edit sketch.
Change the variant name and dimensions.
Save a new revision.
Use the revision list to reopen either variant or export each one.
Each variant rebuilds from its source, so a revised cut replaces the earlier cut.

## Review a case and lid

1. Open a saved revision.
2. Select Fit and print review.
3. Enter your printer, material, nozzle diameter and build volume.
4. Set the clearance for this material and fit.
5. Select another design and revision under Compare with.
6. Adjust the three shifts to position the second part.
7. Select Inspect fit.
8. If the bounds overlap, inspect the faces in the model views.
9. To place the second part above the first, select Center and stack with clearance.
10. Inspect the fit again.
11. Choose a part and select Prepare selected revision.
12. Review the profile before you slice.

The dashed sketch outline and the colored comparison boxes show outer limits.
The shifts apply only to the comparison.
The build volume applies to each part in its saved orientation.
A negative gap means that the outer limits overlap on that axis.
Hollow or nested parts can share space inside these limits.
Measure critical faces and make a test print.

Studio samples the mesh along three axes.
The review flags a sample thinner than two nozzle widths.
The samples can miss thin ribs or angled walls.
For large or missing meshes, measure the walls manually.
Studio does not predict shrinkage or generate supports.
Review the paths in your slicer.

## Use a desktop slicer

You can use this workflow without a slicer on the Studio server.

1. Open a saved revision and select Prepare slice.
2. Under Slice with, select Desktop slicer · file exchange.
3. Select Download STL. For slicers that accept STEP, you can select Download STEP instead.
4. Open the file in your slicer.
5. Review orientation, material and the printer profile.
6. Export plain text G-code for one plate.
7. Return to the same revision in Studio.
8. Choose the desktop slicer or Other.
9. Select the G-code file.
10. Make sure that the revision matches the model you sliced.
11. Select the box beside the revision and click Link and review G-code.
12. Review the tool selection, temperatures and findings.

Use UTF-8 text up to 256 MiB with a move that combines motion and extrusion.
Studio does not read binary G-code or zipped project files here.
If your slicer exports only those formats, keep the review in your slicer.
The manual link stays visible in the review you export for Hub.
Studio cannot infer printer compatibility or prove the origin of external G-code.

For an imported assembly, choose a body or Entire plate and select Export selection as STL.
A temporary import has no saved revision for a review.

## Record a slice review in Hub

Prepare a slice from a saved revision. Read the findings in Job review.
Choose **Reviewed** or **Needs changes**.

### Send the review directly

1. Select **Send review to Hub**. Keep Studio open.
2. In the new Hub tab, sign in and choose the workspace, project, named build and part.
3. Within five minutes, select **Compare review**.
   Studio checks the saved model and slice against their recorded hashes.
   Only the review details go to Hub. The model, G-code and credentials stay in their original locations.
4. Compare the incoming review with the current one. If you linked an external slice by hand, check the part, material and printer.
   If Studio has a newer revision, prepare and review its slice first.
5. Select **Accept review** to open the build. To leave it unchanged, select **Decline**.

If the save result is unclear, select **Retry**. Hub keeps one copy.
Under **Studio reviews**, open **Review history** to return to the saved revision.
The review leaves earlier prints, progress and stock unchanged. It never approves, queues or starts a print.

### Use a file

If you do not see **Send review to Hub**, [connect the sites](integrations.md#connect-review-tabs) or use a file.
If the browser blocks the new tab or you lose the connection, the file also works.

1. Select **Export review for Hub**.
2. Open the named build in Hub. Under **Studio reviews**, choose the JSON file.
3. Compare the revision, variant, profile and file identifiers with Studio.
4. Name the part or choose its previous name. Link the review or accept the change.

Hub treats the file as a manual record. It contains no model or G-code.
