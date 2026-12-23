#!/bin/sh
# Writes cspot-hatch.patch: the patched copies in ../cspot_patched and ../bell_patched as a diff against the
# pinned submodule. Run from anywhere.
cd "$(dirname "$0")/.." || exit 1
up=../hatch_rest/cspot/cspot
{
  for f in cspot_patched/*.cpp; do
    diff -u --label "a/cspot/src/$(basename "$f")" --label "b/cspot/src/$(basename "$f")" "$up/src/$(basename "$f")" "$f"
  done
  for f in bell_patched/*.cpp; do
    diff -u --label "a/cspot/bell/main/io/$(basename "$f")" --label "b/cspot/bell/main/io/$(basename "$f")" "$up/bell/main/io/$(basename "$f")" "$f"
  done
} > patches/cspot-hatch.patch
wc -l patches/cspot-hatch.patch
