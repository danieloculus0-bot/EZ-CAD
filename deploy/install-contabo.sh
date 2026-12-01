#!/usr/bin/env bash
# Install from a trusted Contabo console or the pinned private deployment route.
set -euo pipefail
sha="${1:?Usage: bash deploy/install-contabo.sh EXACT_COMMIT_SHA}"
[[ "$sha" =~ ^[0-9a-f]{40}$ ]] || { echo 'A full Git commit SHA is required' >&2; exit 1; }
root=/opt/bean-cad
mkdir -p "$root/releases"
exec 9>"$root/.install.lock"
flock -n 9 || { echo 'CAD installation already running' >&2; exit 1; }
if [ -e "$root/current" ] && [ ! -L "$root/current" ]; then
  echo 'Refusing to replace a non-symlink current path' >&2; exit 1
fi
if [ -L "$root/current" ] && [ -x "$root/current/.venv/bin/python" ] && [ "$(git -C "$root/current" rev-parse HEAD)" = "$sha" ]; then
  echo "CAD revision $sha already active; verifying"
  cd "$root/current"
  .venv/bin/python -m unittest discover -s tests -v
  .venv/bin/python -I -m ezcad.agent < examples/verify-block.json
  exit
fi
# Unique final path: virtualenv launchers embed absolute paths. Never modify an active release.
release=$(mktemp -d "$root/releases/$sha.XXXXXX")
chmod 755 "$root" "$root/releases" "$release"
git clone --no-checkout https://github.com/danieloculus0-bot/EZ-CAD.git "$release"
git -C "$release" checkout --detach "$sha"
cd "$release"
test "$(git rev-parse HEAD)" = "$sha"
python3 -m venv .venv
.venv/bin/python -m pip install --disable-pip-version-check .
.venv/bin/python -m unittest discover -s tests -v
receipt=$(mktemp)
link="$root/.current-$$"
trap 'rm -f -- "$receipt" "$link"' EXIT
.venv/bin/python -I -m ezcad.agent < examples/verify-block.json > "$receipt"
.venv/bin/python -c 'import json,sys; r=json.load(open(sys.argv[1])); assert r["ok"] and r["passed"] and r["properties"]["valid"]' "$receipt"
ln -s "$release" "$link"
mv -Tf "$link" "$root/current"
test "$(readlink -f "$root/current")" = "$release"
echo "CAD_RELEASE=$sha"
echo "CAD_INVOKE=$root/current/.venv/bin/python -I -m ezcad.agent"
cat "$receipt"
