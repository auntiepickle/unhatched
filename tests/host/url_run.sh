#!/usr/bin/env bash
# Builds and runs url_test.cpp.
set -euo pipefail
cd "$(dirname "$0")"; W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
g++ -std=c++17 -g -DBELL_DISABLE_REGEX -fsanitize=address,undefined -I../../components/hatch_rest/cspot/cspot/bell/main/io/include url_test.cpp ../../components/cspot_lib/bell_patched/URLParser.cpp -o "$W/t"
"$W/t"
