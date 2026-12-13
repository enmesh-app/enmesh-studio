"""Start the local web interface."""

import argparse
import os
from pathlib import Path

from .web import APP_NAME, serve


def main() -> None:
    parser = argparse.ArgumentParser(description=f"Run {APP_NAME} on this computer")
    parser.add_argument("--profiles", type=Path, help="Existing JSON file with named local slicer profiles")
    parser.add_argument("--catalog-root", type=Path, default=os.environ.get("STUDIO_ORCA_CATALOG_ROOT"),
                        help="Path to the matching Orca release's resources/profiles JSON directory")
    parser.add_argument("--catalog-version", default=os.environ.get("STUDIO_ORCA_CATALOG_VERSION", ""),
                        help="Release or commit of the installed JSON catalog, recorded with saved profiles")
    parser.add_argument("--data-dir", type=Path, required=True, help="Directory for private jobs")
    parser.add_argument("--solidcraft", default=os.environ.get("STUDIO_SOLIDCRAFT_BIN"),
                        help="Path or command for solidcraft-cli (defaults to auto-discovery or uvx solidcraft)")
    parser.add_argument("--orca", help="Optional path to OrcaSlicer")
    parser.add_argument("--prusa", help="Optional path to PrusaSlicer")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--listen", default="127.0.0.1", help="IPv4 address to bind")
    parser.add_argument("--public-origin", help="Exact HTTPS origin for the authenticated proxy")
    parser.add_argument("--trusted-proxy", help="IP address of the authenticated reverse proxy")
    args = parser.parse_args()
    serve(args.profiles, args.data_dir, args.solidcraft, args.orca, args.port,
          listen=args.listen, public_origin=args.public_origin, trusted_proxy=args.trusted_proxy,
          catalog_root=args.catalog_root, catalog_version=args.catalog_version, prusa=args.prusa)


if __name__ == "__main__":
    main()
