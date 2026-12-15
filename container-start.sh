#!/bin/sh
set -eu
set -- python -m workbench --data-dir /data --listen "${STUDIO_LISTEN:-127.0.0.1}" --port "${STUDIO_PORT:-8765}"
if [ -n "${STUDIO_PUBLIC_ORIGIN:-}" ] || [ -n "${STUDIO_TRUSTED_PROXY:-}" ]; then
  if [ -z "${STUDIO_PUBLIC_ORIGIN:-}" ] || [ -z "${STUDIO_TRUSTED_PROXY:-}" ]; then
    echo "Set both STUDIO_PUBLIC_ORIGIN and STUDIO_TRUSTED_PROXY." >&2
    exit 1
  fi
  set -- "$@" --public-origin "$STUDIO_PUBLIC_ORIGIN" --trusted-proxy "$STUDIO_TRUSTED_PROXY"
fi
exec "$@"
