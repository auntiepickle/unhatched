#!/usr/bin/env bash
# Builds http_test.cpp against the firmware's web client and runs it. HTTP=<another HTTPClient.cpp> tests that one instead.
set -euo pipefail
cd "$(dirname "$0")"; W=$(mktemp -d); trap 'kill "${P:-0}" 2>/dev/null || true; rm -rf "$W"' EXIT
IO=../../components/hatch_rest/cspot/cspot/bell/main/io; UT=${IO%io}utilities/include
sed 's/#include "TLSSocket.h"/#include <TLSSocket.h>/' $IO/SocketStream.cpp > "$W/SocketStream.cpp"
gcc -c -I$IO/include $IO/picohttpparser.c -o "$W/p.o"
g++ -std=c++17 -g -DBELL_ONLY_CJSON -DBELL_DISABLE_FMT -DBELL_DISABLE_REGEX -fsanitize=address -include cstdint -Ihttp_stubs -I$IO/include -I$UT -I${IO%io}platform \
  http_test.cpp "${HTTP:-../../components/cspot_lib/bell_patched/HTTPClient.cpp}" "$W/SocketStream.cpp" ../../components/cspot_lib/bell_patched/URLParser.cpp "$W/p.o" -o "$W/t"
python3 -I http_server.py > "$W/port" & P=$!
until [ -s "$W/port" ]; do sleep 0.1; done
timeout 60 "$W/t" "$(cat "$W/port")"
