# Desktop Editing & Integrations

Enmesh Studio connects with FreeCAD Desktop for local geometry editing and integrates with **Enmesh Hub**, Manyfold, and Printbuddy over open HTTP APIs.

---

## Edit a Revision in FreeCAD Desktop

Select any revision and choose **Open in FreeCAD** to open an editable copy locally. Saving in FreeCAD automatically imports a child revision into the same project so you can continue reviewing, iterating, or slicing in the browser.

This optional integration pairs one maker account with one private desktop over a dedicated shared exchange directory (separate from project storage and owned by the same user):

| Environment Variable | Where to Set | Value |
| :--- | :--- | :--- |
| `ENMESH_DESKTOP_EXCHANGE` | Both processes | Absolute path to the shared exchange directory |
| `ENMESH_DESKTOP_URL` | Enmesh Studio | HTTPS origin of the browser desktop |
| `ENMESH_DESKTOP_SUBJECT` | Enmesh Studio (with OIDC) | Enrolled maker's verified OIDC `sub` claim |

Loopback deployments use local identity; reverse-proxy deployments require OIDC for desktop editing. See [desktop/README.md](../desktop/README.md) for companion installation steps.

---

## Save a Revision to Enmesh Hub / Manyfold

Push editable FreeCAD source documents and STL previews directly into your 3D parts library over the Manyfold-compatible v0 HTTP API.

| Environment Variable | Value |
| :--- | :--- |
| `STUDIO_MANYFOLD_ORIGIN` | HTTPS origin of your Enmesh Hub or Manyfold instance |
| `STUDIO_MANYFOLD_TOKEN_FILE` | Absolute path to a restricted file containing a bearer token with `upload` and `write` scopes |

Select a revision and choose **Save to Manyfold** to upload the editable `.FCStd` document and `.stl` preview together as one model. Enmesh Studio records the returned link on the revision; if a network interruption drops the response after creation starts, check the destination library before retrying to avoid duplicate entries.

---

## Save a Slice to Printbuddy

Hand off SHA-256 verified G-code slices to an independent Printbuddy instance for queueing and fleet management.

| Environment Variable | Value |
| :--- | :--- |
| `STUDIO_PRINTBUDDY_ORIGIN` | Printbuddy API server origin |
| `STUDIO_PRINTBUDDY_PUBLIC_ORIGIN` | Browser-accessible Printbuddy origin |
| `STUDIO_PRINTBUDDY_TOKEN_FILE` | *(Optional)* Absolute path to a restricted file containing an API key with library read/upload access |

On any ready job, choose **Save to Printbuddy**. Enmesh Studio reads back the uploaded G-code, verifies its SHA-256 checksum against the job report, and reconciles safely by filename and byte hash on timeout retries before showing **Open in Printbuddy**. Queueing and printing remain separate actions inside Printbuddy.

---

## Independence Notice

FreeCAD, OrcaSlicer, Manyfold, and Printbuddy are independent external projects with their own licenses and maintainers. Enmesh Studio integrates with them via local CLI interfaces and open HTTP APIs and is not affiliated with or endorsed by those projects. See [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) for license details.
