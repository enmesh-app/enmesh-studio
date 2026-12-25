#!/bin/bash
# Collect matching source from the signed Wolfi source index, outside the runtime.
set -euo pipefail
image=${1:?Supply the native image reference}
output=${2:?Supply an output file}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
docker run --rm --network none --entrypoint cat "$image" /lib/apk/db/installed >"$work/installed"
# Include copyleft packages and record the origin and license of every package.
awk -F: '
  /^P:/ {pkg=$2}
  /^V:/ {version=$2}
  /^L:/ {license=substr($0,3)}
  /^o:/ {print pkg, version, $2, license}
' "$work/installed" | sort >"$work/packages.txt"
awk '/GPL|MPL|EPL|CDDL/ {print $3 "-source=" $2}' "$work/packages.txt" | sort -u >"$work/sources"
grep -q '^busybox-source=' "$work/sources"
bootstrap=$(awk '/^FROM cgr.dev\/chainguard\/wolfi-base@sha256:/ {print $2}' Dockerfile)
docker run --rm -v "$work:/input:ro" "$bootstrap" sh -ec '
  mkdir -p /sources/etc/apk
  cp -R /etc/apk/keys /sources/etc/apk/
  echo https://apk.cgr.dev/chainguard/src >/sources/etc/apk/repositories
  xargs apk --root /sources --initdb --no-scripts --no-cache add </input/sources >&2
  cp /input/packages.txt /sources/usr/src/
  tar -C /sources/usr/src -cf - .
' | gzip -1 >"$output"
