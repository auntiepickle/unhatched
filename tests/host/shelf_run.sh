#!/usr/bin/env bash
# Builds and runs shelf_test.cpp with the address sanitizer.
set -euo pipefail
cd "$(dirname "$0")"; W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
g++ -std=c++20 -g -O1 -Wall -Wno-parentheses -fsanitize=address,undefined -Ishelf_stubs -I../../components/cspot_lib/bridge -I../../components/hatch_rest shelf_test.cpp -o "$W/t"
ASAN_OPTIONS=detect_leaks=0 "$W/t"      # setup() runs twice here, once on the device
