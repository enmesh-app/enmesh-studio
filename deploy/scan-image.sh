#!/bin/bash
# Scan the local native image, including unfixed findings. No Docker socket in Trivy.
set -euo pipefail
image=${1:?Supply the native image reference}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
docker save -o "$work/image.tar" "$image"
docker run --rm -v "$work:/input:ro" \
  aquasec/trivy:0.76.2@sha256:8f6bb947dbc528902e11f2f5be52f7b519f6a39d5d148f41166f2040499768fb \
  image --scanners vuln --severity HIGH,CRITICAL --list-all-pkgs --format json \
  --input /input/image.tar --no-progress >"$work/report.json"
# An unrecognized OS or missing package database must never count as a clean scan.
jq -er '
  [.Results[] | select(.Type == "python-pkg") | .Packages[].Name | ascii_downcase] as $python |
  if .Metadata.OS.Family != "wolfi" or
    ([.Results[] | select(.Type == "wolfi") | .Packages[]] | length) == 0
  then error("No Wolfi package inventory")
  elif (["authlib", "joserfc", "requests", "cryptography"] - $python | length) != 0
  then error("Incomplete OIDC package inventory") else
    [.Results[].Vulnerabilities[]?] as $found |
    ($found[] | [.Severity, .PkgName, .InstalledVersion, .VulnerabilityID, (.FixedVersion // "no listed fix")] | @tsv),
    "High or critical matches: \($found | length)"
  end' "$work/report.json"
jq -e '[.Results[].Vulnerabilities[]?] | length == 0' "$work/report.json" >/dev/null
