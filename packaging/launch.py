"""Local launcher. Never take an executable path or a network address from the UI."""

import argparse
import json
import os
import shutil
import sys
import threading
import webbrowser
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

from workbench.web import JobStore, LocalServer


def installed(command: str, application: str) -> str | None:
    if sys.platform == "darwin":
        path = Path("/Applications") / f"{application}.app" / "Contents" / "MacOS" / application
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    return shutil.which(command)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke-test", action="store_true")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--data-dir", type=Path, default=Path.home() / ".enmesh-studio")
    args = parser.parse_args()
    os.umask(0o077)
    orca = installed("orca-slicer", "OrcaSlicer")
    catalog = os.getenv("STUDIO_ORCA_CATALOG_ROOT")
    root = Path(catalog).expanduser() if catalog else None
    if not root and orca and sys.platform == "darwin":
        candidate = Path(orca).parent.parent / "Resources" / "profiles"
        if candidate.is_dir():
            root = candidate
    store = JobStore(args.data_dir, {}, None, orca, root, os.getenv("STUDIO_ORCA_CATALOG_VERSION", ""),
                     prusa=installed("prusa-slicer", "PrusaSlicer"))
    try:
        with LocalServer(("127.0.0.1", 0), store, local_edit=True) as server:
            url = f"http://127.0.0.1:{server.server_port}/"
            print(f"Enmesh Studio is ready at {url}", flush=True)
            if args.smoke_test:
                thread = threading.Thread(target=server.serve_forever)
                thread.start()
                try:
                    client = build_opener(ProxyHandler({}))
                    for path in ("", "manual.js", "manual.css", "hardware.json", "solid-view.js", "readiness.js",
                                 "api/settings/profiles", "api/session"):
                        with client.open(url + path, timeout=10) as response:
                            body = response.read()
                            if not body or (path == "api/session" and not json.loads(body).get("desktop")):
                                raise RuntimeError("The package lacks a workbench asset")
                finally:
                    server.shutdown()
                    thread.join()
                return
            if not args.no_browser:
                webbrowser.open(url)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        store.close()


if __name__ == "__main__":
    main()
