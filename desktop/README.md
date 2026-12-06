# Enmesh SolidCraft desktop companion

Start Enmesh Studio with `ENMESH_DESKTOP_EXCHANGE` set to a private shared directory. Both Enmesh Studio and the desktop editor share that directory under `dir_fd` and `O_NOFOLLOW` symlink checks. Keep the browser desktop behind its existing identity gateway.

When a maker starts desktop editing, Enmesh Studio creates a session folder with `source.sc` and `request.json`. A desktop helper opens `source.sc` in SolidCraft Desktop. When the maker saves an updated `.sc` file into `incoming/<save_id>.sc`, Enmesh inspects the solid, generates a fresh STL preview, and commits a child revision. When the save succeeds, Studio writes a receipt JSON file into `acknowledgements/<save_id>.json`.

The exchange watcher loads only regular `.sc` files inside the configured directory. Pair one desktop account with one Enmesh maker. When the desktop session ends, remove `request.json` and write `closed.json`.
