#!/usr/bin/env bash
# Host test of the Spotify path's resampler (44.1 kHz stereo -> 48 kHz mono, components/cspot_lib/bridge/hatch_resample.h):
# output length, tone accuracy across chunk sizes, capped output, downmix and gain. Needs only g++.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
W=${W:-$(mktemp -d)}
g++ -std=c++17 -O2 -Wall -I"$ROOT/components/cspot_lib/bridge" "$ROOT/tests/host/resample_test.cpp" -o "$W/resample_test"
"$W/resample_test"
