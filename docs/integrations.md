# CAD File Exchange and Integrations

Enmesh Studio exchanges `.sc` files through the browser and connects to Enmesh Hub, Manyfold, and Printbuddy over HTTP APIs.

## Edit a Revision in an External CAD Tool

For maker instructions, see [CAD file exchange](../desktop/README.md). Studio downloads a working copy and accepts an edited `.sc` file as a new revision. This works without a local helper.

## Optional External CAD Exchange

An operator can also connect an external CAD tool through a shared exchange directory and an HTTPS URL. Isolate each external tool and its exchange directory. A shared tool needs one enrolled maker and OIDC authentication.

| Environment Variable | Where to Set | Value |
| :--- | :--- | :--- |
| `ENMESH_DESKTOP_EXCHANGE` | Both processes | Absolute path to shared exchange directory |
| `ENMESH_DESKTOP_URL` | Enmesh Studio | HTTPS origin of browser desktop |
| `ENMESH_DESKTOP_SUBJECT` | Enmesh Studio (with OIDC) | Enrolled maker OIDC `sub` claim |

For automatic saves, the external helper reads `source.sc` and `request.json` in each session directory.
It writes the edited file to `incoming/<save_id>.sc` with a unique 32-character lowercase hexadecimal ID.
Studio records the result in `acknowledgements/<save_id>.json`.
Use the same ID for a retry.
A helper can also close a session with `closed.json`.
The marker must contain version 1 and the session ID in `session_id`.

## Connect review tabs

To [send a slice review](design-workspace.md#record-a-slice-review-in-hub), use the browser addresses of both services.
Set `STUDIO_ENMESH_HUB_PUBLIC_ORIGIN` in Studio to the Hub address, such as `https://hub.example.org`.
Set `ENMESH_STUDIO_URL` in Hub to the Studio address, such as `https://studio.example.org`.
If the address uses a custom port, include it. Omit paths and trailing slashes. Use HTTPS or local loopback HTTP.
Restart both services. Allow Studio to open a Hub tab in the same browser.

Only makers can send reviews. Hub uses your own sign-in to list workspaces where you can make changes.
You need no API key for reviews. The upload settings below apply to design files.

## Open Enmesh Hub

In the Studio header, select **Hub** to open the library in a new tab.
Your design stays open in Studio. Switching apps does not save or upload anything.
If prompted, sign in to Hub.

To show the link for makers and viewers, set `STUDIO_ENMESH_HUB_PUBLIC_ORIGIN` to the browser address of Hub.
For the link back, set `ENMESH_STUDIO_URL` in Hub to the browser address of Studio.
Use HTTPS or local loopback HTTP. Include any custom port. Omit paths and trailing slashes.
Restart both apps. Navigation needs no upload key.

## Save a Revision to Enmesh Hub

Upload SolidCraft source documents, STEP interchange files, STL meshes, CAD program timelines, measurements, review checks, and optional G-code natively over `POST /api/v1/ingest/revisions`:

| Environment Variable | Value |
| :--- | :--- |
| `STUDIO_ENMESH_HUB_ORIGIN` | Enmesh Hub API server origin (HTTPS or local loopback HTTP) |
| `STUDIO_ENMESH_HUB_PUBLIC_ORIGIN` | Browser address for the Hub link. If you omit it, only maker reviews can use the API address. |
| `STUDIO_ENMESH_HUB_TOKEN_FILE` | Path to a restricted file holding an `enm_...` API key with `write` scope |

For a manual G-code link, use [Export review for Hub](design-workspace.md#record-a-slice-review-in-hub). Studio excludes external G-code from the revision upload.

Select a revision. Below the preview, open **More** and choose **Save to Enmesh Hub**. Studio sends `model.sc`, `model.step` (when generated), `model.stl`, `program.json`, measurements, checks, and optional verified G-code with `Idempotency-Key: enmesh-rev:<project_id>:<revision_id>`. Transient timeouts retry with the same key so Enmesh Hub links existing revisions without creating duplicate Model Sets.

## Save a Revision to Manyfold (v0 API)

Upload SolidCraft source documents, STEP interchange files, and STL previews into a Manyfold server over the Manyfold v0 HTTP API:

| Environment Variable | Value |
| :--- | :--- |
| `STUDIO_MANYFOLD_ORIGIN` | HTTPS origin of your Enmesh Hub or Manyfold server |
| `STUDIO_MANYFOLD_TOKEN_FILE` | Path to a restricted file holding an `upload` and `write` bearer token |

For a manual G-code link, use [Export review for Hub](design-workspace.md#record-a-slice-review-in-hub). Studio excludes external G-code from the revision upload.

Select a revision. Below the preview, open **More** and choose **Save to Manyfold**. Studio uploads the `.sc`, `.step` (when available), and `.stl` files as one model set. Studio saves the returned model URL on the revision. If the network drops after upload starts, inspect the library before retrying to avoid duplicates.

## Save a Slice to Printbuddy

Upload SHA-256 verified G-code slices to an independent Printbuddy server:

| Environment Variable | Value |
| :--- | :--- |
| `STUDIO_PRINTBUDDY_ORIGIN` | Printbuddy API server origin |
| `STUDIO_PRINTBUDDY_PUBLIC_ORIGIN` | Browser-accessible Printbuddy origin |
| `STUDIO_PRINTBUDDY_TOKEN_FILE` | Optional path to a restricted file holding an API key |

On any ready job, click **Save to Printbuddy**. Studio reads back the uploaded G-code and compares its SHA-256 checksum with the job report. On timeout retries, it reconciles by filename and hash before showing **Open in Printbuddy**. Queueing and printing stay separate actions inside Printbuddy.

## Independence Notice

SolidCraft (`solidcore`), OrcaSlicer, PrusaSlicer, Manyfold, and Printbuddy remain independent projects with their own licenses and maintainers. Enmesh Studio connects with them over CLI and HTTP APIs and is not affiliated with or endorsed by them. See [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) for third-party notices.
