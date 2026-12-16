# [![Enmesh Studio. From sketch to solid. A gear in wireframe and solid views.](docs/assets/enmesh-studio.jpg)](https://enmesh.app/docs/studio/)

<div align="center">

[Container setup](docs/configuration.md#container-quick-start) · [Quick start](#quick-start) · [Guide](docs/design-workspace.md) · [Agents](#for-agents-and-contributors)

</div>

Enmesh Studio is a browser CAD workbench.
Sketch a part, revise a STEP model, or inspect a multi-body assembly.
You can design and slice parts without Hub, AI, or a printer connection.

## Quick start

On a Linux host with Docker Compose, copy [compose.yaml](compose.yaml) and run:

```sh
docker compose up -d
```

If the image is unavailable, [build it from source](docs/configuration.md#container-quick-start).
Open `http://127.0.0.1:8765/` on that host. Studio saves projects in the `studio-data` volume.
The image includes the web workbench and sign-in support. For builds, install [SolidCraft CLI](docs/cad-worker.md#how-local-resolution-works) on the host and mount it read-only. Slicers are optional and also stay outside the image.
See the [operator guide](docs/configuration.md#container-quick-start) for tool mounts, remote access, backups, and migration from the old launcher.

## Make a mounting plate

1. Select Sketch and then Open workbench.
2. Choose Mounting plate and select Load template.
3. Select Both to see the sketch and solid together.
4. Drag a hole to move it. Change the thickness under Shared dimensions.
5. Select Build and save revision.

The plate and both holes share one thickness. As you change it, the holes still pass through the plate.
[Measure the draft](docs/design-workspace.md#measure-the-draft) or [print a fit test](docs/design-workspace.md#test-a-fit).

## Work on your own design

| Start with | Next step |
| --- | --- |
| A sketch | [Edit the solid](docs/design-workspace.md#model-a-part-interactively) and link dimensions across features. |
| An interrupted edit | [Recover a sketch draft](docs/design-workspace.md#recover-a-sketch-draft) in the same browser. Compare it with the latest revision before you restore it. |
| Hole spacing and edge margins | [Size a plate, flange or tray](docs/design-workspace.md#size-a-mechanical-part) without an AI provider. |
| Measurements in a note | [Match each size to a template](docs/design-workspace.md#match-measurements) and check the changes before you apply them. |
| A suggestion from your own assistant | [Review a dimension change](docs/design-workspace.md#review-an-external-draft) before you save a revision. |
| A SolidCraft or STEP file | [Adapt the part](docs/design-workspace.md#adapt-an-existing-part) or [return a CAD edit](desktop/README.md) as a new revision. |
| An assembly | [Inspect the bodies](docs/design.md#slice-an-assembly) and export one or the whole plate. |
| A description | [Configure a provider](docs/configuration.md#conversational-cad-assistant) for the optional [CAD assistant](docs/conversational-cad.md). |

## Slicer compatibility

| Slicer | Slice in Studio | Use on the desktop |
| --- | --- | --- |
| OrcaSlicer | Choose presets in the browser or use a server profile | Open STL |
| PrusaSlicer | Use a server profile | Open STL |
| Bambu Studio, UltiMaker Cura, Anycubic Slicer Next | File exchange only | Open STL |
| Other slicers | File exchange only | Open a supported STL or STEP file |

[Configure a local slicer](docs/configuration.md#local-slicers) or export the model to your desktop.
For [desktop review](docs/design-workspace.md#use-a-desktop-slicer), select the source revision and import plain text G-code.
Studio records your selection and the file hash. Make sure that the file matches the revision and printer.

## Use Studio with your library

Studio works on its own. [Enmesh Hub](https://github.com/enmesh-app/enmesh) adds a shared library, build guides, and a print queue.
[Enmesh Capture](https://enmesh.app/docs/capture/) saves downloads and source details to Hub from your browser.

[Save a revision to Hub or Manyfold](docs/integrations.md) or send G-code to Printbuddy for review.
Saving a file does not start a print.
SolidCraft, OrcaSlicer, PrusaSlicer, Manyfold, and Printbuddy are independent projects.

## For agents and contributors

[Agent instructions](AGENTS.md) · [AI policy](AI_POLICY.md) · [Contributing](CONTRIBUTING.md) · [Style guide](docs/style-guide.md) · [Markdown docs](https://enmesh.app/llms.txt)

[Studio MCP tools](docs/cad-worker.md#use-an-external-mcp-client) can build or inspect parts.
For code changes, start with the files for your task.

| Task | Entry points |
| --- | --- |
| Edit the workbench | [Browser UI](workbench/static/index.html) · [HTTP routes](workbench/web.py) · [Projects](workbench/projects.py) |
| Build geometry | [Design tools](workbench/design.py) · [CAD worker](workbench/cad_worker/) · [Command rules](docs/cad-worker.md#cad-commands-and-solid-measurements) |
| Prepare a slice | [Pipeline](workbench/pipeline.py) · [Slicers](workbench/slicers.py) · [Profiles](workbench/profile_store.py) |
| Connect services | [Integrations](docs/integrations.md) · [Assistant](workbench/adviser.py) · [Decision models](docs/configuration.md#initial-visual-review) |

## Local development

Use Python 3.11 or later. For full sign-in coverage, install the optional packages from `requirements-oidc.txt`.
From the repository root, run the [tests](tests/).

```sh
python3 -m unittest discover -s tests
```

With Playwright and WebKit installed, run `python3 tests/ui_browser.py` for the mobile browser test.
Report security issues privately under the [security policy](SECURITY.md).

## License and Attribution

Enmesh Studio builds on [the original Hermes workflow](https://github.com/PermissionWest9850/hermes-kobra-s1) by PermissionWest9850.
The [MIT License](LICENSE) retains the original copyright notice.
See [third-party notices](THIRD_PARTY_NOTICES.md) for external tools.

## Trademarks and independence

All third-party trademarks, registered trademarks, service marks, and logos are the property of their respective owners.
Enmesh uses these marks solely to identify products and services or describe compatibility.
Enmesh is an independent project.
The owners of these marks do not sponsor, endorse, or certify Enmesh and have no affiliation with the project.
