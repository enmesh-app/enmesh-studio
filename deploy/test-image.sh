#!/bin/bash
# Keep the rehearsal on container loopback and a disposable Compose volume.
set -euo pipefail
candidate=${1:?Supply the native Studio image}
work=$(mktemp -d)
project="studio-test-$(basename "$work" | tr -dc 'a-z0-9')-$$"
printf 'services:\n  studio:\n    network_mode: none\n' >"$work/offline.yaml"
compose() {
  docker compose --env-file /dev/null -f compose.yaml -f "$work/offline.yaml" -p "$project" "$@"
}
cleanup() {
  compose down -v
  rm -rf "$work"
}
trap cleanup EXIT
export STUDIO_PUBLIC_ORIGIN='' STUDIO_ENMESH_HUB_PUBLIC_ORIGIN='' STUDIO_TRUSTED_PROXY=''
export STUDIO_IMAGE="$candidate"
start() {
  compose up -d --wait --wait-timeout 90
  compose exec -T studio python -c 'import json, urllib.request
assert json.load(urllib.request.urlopen("http://127.0.0.1:8765/health", timeout=3))["status"] == "ok"'
}
create_project() {
  compose exec -T studio python -c 'import json, urllib.request
url = "http://127.0.0.1:8765"
req = urllib.request.Request(url + "/api/projects", b"{}", {"Content-Type":"application/json", "Origin":url})
with urllib.request.urlopen(req, timeout=5) as response:
    assert response.status == 201
    print(json.load(response)["id"])'
}

start
create_project
# Exercise sign-in and simulated handoffs with the shipped Python libraries.
docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges \
  --tmpfs /tmp:rw,noexec,nosuid,nodev,size=512m -v "$PWD/tests:/app/tests:ro" \
  "$candidate" python -m unittest tests.test_oidc_auth tests.test_printbuddy tests.test_enmesh_hub
compose exec -T studio python - <<'PY'
import importlib.util, os, pathlib, shutil, ssl, tempfile
import authlib, requests
from joserfc.jwk import RSAKey

assert os.getuid() == os.getgid() == 10001
assert os.statvfs("/").f_flag & os.ST_RDONLY
status = dict(line.split(":", 1) for line in pathlib.Path("/proc/self/status").read_text().splitlines())
assert int(status["CapBnd"], 16) == 0 and int(status["NoNewPrivs"]) == 1
assert os.statvfs("/tmp").f_flag & os.ST_NOEXEC
with tempfile.TemporaryFile(dir="/tmp") as f:
    f.write(b"scratch")
assert ssl.create_default_context().get_ca_certs()
assert importlib.util.find_spec("pip") is None
assert not any(map(shutil.which, ("apk", "solidcraft-cli", "orca-slicer")))
PY
compose down -v

# Create a project with the last Debian release, then reuse its volume unchanged.
STUDIO_IMAGE=ghcr.io/enmesh-app/enmesh-studio@sha256:d6ad7d5c8d8cb93972b5bfeed7aea53852886c19f8c2d2a06811ae386aea2994
start
saved=$(create_project)
[[ "$saved" =~ ^[0-9a-f]{32}$ ]]
STUDIO_IMAGE="$candidate"
start
compose exec -T studio python -c 'import json, sys, urllib.request
url = "http://127.0.0.1:8765/api/projects/" + sys.argv[1]
assert json.load(urllib.request.urlopen(url, timeout=5))["id"] == sys.argv[1]' "$saved"
create_project
echo "Clean install and upgrade from 0.1.5 passed"
