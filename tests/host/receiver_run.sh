#!/usr/bin/env bash
# Builds receiver_test.cpp and night_test.cpp with the firmware's own receiver and runs their scenarios side by side (about a
# minute: they play in real time).   tests/host/receiver_run.sh [scenario [seconds]]      one of them, with everything it says
set -euo pipefail
cd "$(dirname "$0")"
R=$(cd ../.. && pwd); OUT=${TMPDIR:-/tmp}/hatch-receiver-test-$(id -u)-$(basename "$R"); mkdir -p "$OUT"      # one for each copy of the project
L=$R/components/cspot_lib; C=$R/components/hatch_rest/cspot/cspot; X=$C/bell/external
FLAGS=(-w -O1 -g -Ireceiver/stubs -I. -I"$L/gen" -I"$C/include" -I"$C" -I"$C/bell/main/utilities/include" -I"$C/bell/main/io/include" -I"$C/bell/main/platform"
  -I"$X/nanopb" -I"$X/tremor" -I"$X/cJSON" -I"$X/fmt/include" -I"$X/nlohmann_json/include" -I"$L/bridge"
  -DPB_ENABLE_MALLOC -DFMT_HEADER_ONLY -DBELL_CODEC_VORBIS -DBELL_DISABLE_REGEX -DUSE_DEFAULT_STDLIB=1)
# Compiles only what has changed, or includes something that has (the .d files say what).
fresh() { local o=$1 f; [ -s "$o" ] && [ -s "${o%.o}.d" ] || return 1; for f in $(sed 's/^[^:]*://; s/\\$//' "${o%.o}.d"); do [ "$o" -nt "$f" ] || return 1; done; }
cc() { local o=$OUT/$(basename "$1").o c=(gcc); [[ $1 = *.c ]] || c=(g++ -std=c++20 -include cstdint -include cstring -include unistd.h)
  fresh "$o" || { rm -f "$o"; "${c[@]}" "${@:2}" "${FLAGS[@]}" -MMD -MF "${o%.o}.d" -c "$1" -o "$o"; }; }
rm -f "$OUT"/{t,n} "$OUT"/*.log
for f in "$X"/nanopb/pb_{common,decode,encode}.c "$L"/gen/protobuf/*.pb.c $(ls "$X"/tremor/*.c | grep -v example) \
  "$L"/hatch_spotify_cspot.cc "$L"/cspot_patched/{SpircHandler,TrackQueue,TrackPlayer}.cpp "$C"/src/{PlaybackState,TrackReference,Utils,TimeProvider}.cpp \
  "$C"/bell/main/utilities/{NanoPBHelper,NanoPBExtensions,BellLogger}.cpp receiver/{semaphore,fake}.cpp receiver_test.cpp; do cc "$f" & done
cc night_test.cpp -Ireceiver/device -Ishelf_stubs -I"$R/components/hatch_rest" & wait
g++ $(ls "$OUT"/*.o | grep -v night_test) -lpthread -o "$OUT/t" & g++ $(ls "$OUT"/*.o | grep -v receiver_test) -lpthread -o "$OUT/n" & wait
[ -x "$OUT/t" ] && [ -x "$OUT/n" ] || { echo "FAIL it does not build"; exit 1; }
export TONE=$OUT/tone.ogg
[ -s "$TONE" ] || ffmpeg -v error -y -f lavfi -i "sine=frequency=440:duration=8:sample_rate=44100" -ac 2 -c:a libvorbis "$TONE"
of() { case $1 in night-*) echo "$OUT/n";; *) echo "$OUT/t";; esac; }
if [ $# -gt 0 ]; then exec "$(of "$1")" "$@"; fi
run() { "$(of "$1")" "$@" > "$OUT/$1${2:-}.log" 2>&1 || echo "     (exit $?)"; tail -1 "$OUT/$1${2:-}.log"; }
for s in all-good first-gone second-gone middle-gone last-gone all-gone ends-while-loading second-list back-at-end next-on-last skip-onto skip-slow pause-blocked \
  pause-loading stop-after app-second-gone app-last-gone; do run $s & done
for t in 5 8 9 10.5 12 13; do run list-over $t & done
for t in 6 8 10 12; do run app-changes-list $t & done
for t in 0.4 1.0 2.0 3.0 4.0 4.3 4.4 4.45 4.5 4.55 4.6 4.7 6; do run stop-at $t & done
for t in 4.6 4.7 4.76 4.82 4.88 5.0; do run stop-slow $t & done
for s in tap-tap-stop tap-tap-water over-music empty-over-music water-in-fade announcement again-over-story; do run night-$s & done
for t in 8.9 9.5 10.5 11.4; do run night-tap-over-list $t & done
for t in 20 25 27 29; do run night-pause-in-stall $t & done
for t in 1 2.8 6; do run night-two-announcements $t & done
for t in 4.5 4.58 4.65 4.75; do run night-water-at-start $t 10 & done
for t in 4.55 4.6 4.7 4.8 4.85; do run night-water-at-start $t 300 & done
for t in 56500 56700 56900; do run night-late-list $t 300 & done; run night-other-list &
wait
! grep -l "^FAIL" "$OUT"/*.log > /dev/null
