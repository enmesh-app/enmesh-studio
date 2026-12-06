# Desktop Editing and Integrations

Enmesh Studio supports local `.sc` desktop exchange sessions and integrates with Enmesh Hub, Manyfold, and Printbuddy over open HTTP APIs.

## Edit a Revision on Desktop

Select any revision and click **Open in SolidCraft Desktop** to prepare a local `.sc` working copy. When the desktop companion saves a child `.sc` file into the exchange directory, Studio inspects the updated solid and commits a new revision automatically.

This integration pairs one maker account with one private desktop over a shared exchange directory owned by the same user:

| Environment Variable | Where to Set | Value |
| :--- | :--- | :--- |
| `ENMESH_DESKTOP_EXCHANGE` | Both processes | Absolute path to shared exchange directory |
| `ENMESH_DESKTOP_URL` | Enmesh Studio | HTTPS origin of browser desktop |
| `ENMESH_DESKTOP_SUBJECT` | Enmesh Studio (with OIDC) | Enrolled maker OIDC `sub` claim |

Loopback installs use local identity. Reverse-proxy installs require OIDC for desktop editing. See [desktop/README.md](../desktop/README.md) for exchange session details.

## Save a Revision to Enmesh Hub or Manyfold

Upload SolidCraft source documents, STEP interchange files, and STL previews into your 3D library over the Manyfold v0 HTTP API:

| Environment Variable | Value |
| :--- | :--- |
| `STUDIO_MANYFOLD_ORIGIN` | HTTPS origin of your Enmesh Hub or Manyfold server |
| `STUDIO_MANYFOLD_TOKEN_FILE` | Path to a restricted file holding an `upload` and `write` bearer token |

Select a revision and click **Save to Manyfold** to upload `.sc`, `.step` (when generated), and `.stl` files together as one model set. Studio saves the returned model URL on the revision. If the network drops after upload starts, inspect the library before retrying to avoid duplicates.

## Save a Slice to Printbuddy

Upload SHA-256 verified G-code slices to an independent Printbuddy server:

| Environment Variable | Value |
| :--- | :--- |
| `STUDIO_PRINTBUDDY_ORIGIN` | Printbuddy API server origin |
| `STUDIO_PRINTBUDDY_PUBLIC_ORIGIN` | Browser-accessible Printbuddy origin |
| `STUDIO_PRINTBUDDY_TOKEN_FILE` | Optional path to a restricted file holding an API key |

On any ready job, click **Save to Printbuddy**. Studio reads back the uploaded G-code and compares its SHA-256 checksum with the job report. On timeout retries, it reconciles by filename and hash before showing **Open in Printbuddy**. Queueing and printing stay separate actions inside Printbuddy.

## Independence Notice

SolidCraft (`solidcore`), OrcaSlicer, Manyfold, and Printbuddy remain independent projects with their own licenses and maintainers. Enmesh Studio connects with them over CLI and HTTP APIs and is not affiliated with or endorsed by them. See [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) for third-party notices.
