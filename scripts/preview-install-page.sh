#!/usr/bin/env bash
# Preview the install page (static/) on this computer, with the locally built release image behind the button.
# Build the image first: esphome compile unhatched.factory.yaml
# Usage: scripts/preview-install-page.sh [port]      (serves on http://127.0.0.1:<port>/, this computer only)
#        scripts/preview-install-page.sh --no-release [port]    the page as it looks before any release exists
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
norelease=0; [ "${1:-}" = "--no-release" ] && { norelease=1; shift; }
port=${1:-8765}
site=builds/_site-preview; build=.esphome/build/hatch-rest/build
rm -rf "$site"; mkdir -p "$site"; cp -r static/. "$site/"
if [ "$norelease" = 0 ]; then
  [ -f "$build/firmware.factory.bin" ] || { echo "No image in $build: run 'esphome compile unhatched.factory.yaml' first"; exit 1; }
  version=$(sed -n 's/^ *version: "\(.*\)"$/\1/p' unhatched.yaml | head -1)
  cp "$build/firmware.factory.bin" "$site/unhatched-$version.factory.bin"
  cp "$build/firmware.ota.bin" "$site/unhatched-$version.ota.bin"
  VERSION=$version SITE=$site python3 - <<'PY'
import hashlib, json, os
v, site = os.environ["VERSION"], os.environ["SITE"]
md5 = hashlib.md5(open(f"{site}/unhatched-{v}.ota.bin", "rb").read()).hexdigest()
manifest = {"name": "Unhatched", "version": v, "home_assistant_domain": "esphome", "new_install_prompt_erase": True,
            "new_install_improv_wait_time": 0,
            "builds": [{"chipFamily": "ESP32", "parts": [{"path": f"unhatched-{v}.factory.bin", "offset": 0}],
                        "ota": {"path": f"unhatched-{v}.ota.bin", "md5": md5, "summary": f"Unhatched {v}",
                                "release_url": f"https://github.com/auntiepickle/unhatched/releases/tag/v{v}"}}]}
json.dump(manifest, open(f"{site}/unhatched.manifest.json", "w"), indent=2)
PY
  echo "Preview with the local image, version $version"
else
  echo "Preview without a release (the page says there is nothing to install)"
fi
echo "Open http://127.0.0.1:$port/ in Chrome or Edge. Ctrl-C stops it."
exec python3 -m http.server "$port" --bind 127.0.0.1 --directory "$site"
