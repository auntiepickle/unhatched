#!/usr/bin/env bash
# Builds and runs evening_test.cpp with the address sanitizer.
set -euo pipefail
cd "$(dirname "$0")"; W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
g++ -std=c++20 -g -O1 -Wall -fsanitize=address,undefined -I../../components/hatch_rest evening_test.cpp -o "$W/t"
"$W/t"
