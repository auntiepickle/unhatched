#!/bin/bash
# Builds and runs spotify_lists_test.cpp with the address sanitizer.
set -euo pipefail
cd "$(dirname "$0")"; out="$(mktemp -d)"; trap 'rm -rf "$out"' EXIT
g++ -std=c++17 -g -O1 -Wall -Wextra -Wno-parentheses -fsanitize=address,undefined -I../../components/cspot_lib/bridge spotify_lists_test.cpp -o "$out/t"
"$out/t" "$@"
