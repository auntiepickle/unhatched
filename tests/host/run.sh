#!/usr/bin/env bash
# Host test of the card player's producer (MP3 / 44.1 kHz WAV -> 48 kHz mono), built against the same micro-mp3 and
# esp-audio-libs sources the firmware uses. Needs one firmware build first (for .esphome/build/*/managed_components)
# plus g++ and ffmpeg. Test signals are generated here; no card audio is needed or kept.
#   tests/host/run.sh [file.mp3|file.wav ...]   extra files are decoded too (output in the work dir, not checked)
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
MC=${MC:-$(ls -d "$ROOT"/.esphome/build/*/managed_components 2>/dev/null | head -1)}
[ -d "$MC/esphome__micro-mp3" ] || { echo "no managed_components with micro-mp3; build the firmware once (MC=...)"; exit 2; }
W=${W:-$(mktemp -d)}
MP3=$MC/esphome__micro-mp3; EAL=$MC/esphome__esp-audio-libs
echo "work dir: $W"

gcc -std=c11 -O2 -c "$EAL"/src/dsp/dsps_dotprod_f32_ansi.c -o "$W/dotprod.o"
g++ -std=c++17 -O2 -g -pthread -I"$ROOT/tests/host/stubs" -I"$ROOT/components/hatch_rest" \
  -I"$MP3/include" -I"$MP3/src" -I"$MP3/src/opencore-mp3dec" -I"$EAL/include" -I"$EAL/src" \
  "$ROOT/tests/host/producer_test.cpp" "$MP3"/src/*.cpp "$MP3"/src/opencore-mp3dec/*.cpp \
  "$EAL"/src/resample/*.cpp "$EAL"/src/quantization_utils.cpp "$EAL"/src/memory_utils.cpp \
  "$W/dotprod.o" -o "$W/producer_test"

# Dominant frequency (Hz) and length (s) of a mono 48 kHz WAV, by zero crossings.
measure() { python3 -I - "$1" <<'EOF'
import sys, wave, array
w = wave.open(sys.argv[1]); assert w.getframerate() == 48000 and w.getnchannels() == 1
a = array.array('h', w.readframes(w.getnframes()))
mid = a[len(a)//4: 3*len(a)//4]
z = sum(1 for i in range(1, len(mid)) if (mid[i-1] < 0) != (mid[i] < 0))
hz = z / 2 / (len(mid) / 48000); peak = max(abs(x) for x in mid)
# Clicks: the largest step between samples after the first 50 ms, against a clean sine's (2 pi f / fs x peak).
body = a[2400:len(a) - 480]
jump = max(abs(body[i] - body[i-1]) for i in range(1, len(body)))
print(f"{hz:.1f} {len(a) / 48000:.3f} {peak} {jump / (6.2832 * hz / 48000 * peak):.2f}")
EOF
}
fail=0
check() {  # name file expected_hz expected_s [offset] [loop_s]
  local name=$1 f=$2 hz=$3 secs=$4 off=${5:-0} loop=${6:-0}
  "$W/producer_test" "$f" "$W/$name.out.wav" "$off" "$loop" 2>"$W/$name.log" || { echo "FAIL $name: $(tail -1 "$W/$name.log")"; fail=1; return; }
  read -r got_hz got_s peak jump < <(measure "$W/$name.out.wav")
  if python3 -c "import sys; h,s,j,eh,es=map(float,sys.argv[1:]); sys.exit(0 if abs(h-eh)<eh*0.01 and abs(s-es)<0.15 and j<1.3 else 1)" "$got_hz" "$got_s" "$jump" "$hz" "$secs"; then
    echo "ok   $name: ${got_hz} Hz, ${got_s} s (peak $peak, max step ${jump}x a clean sine's)"
  else
    echo "FAIL $name: ${got_hz} Hz / ${got_s} s / step ${jump}x, expected ${hz} Hz / ${secs} s / < 1.3x"; fail=1
  fi
}
q() { ffmpeg -hide_banner -loglevel error -y "$@"; }
q -f lavfi -i "sine=frequency=1000:sample_rate=44100:duration=20" -ac 2 -c:a pcm_s16le "$W/t44s.wav"
q -f lavfi -i "sine=frequency=440:sample_rate=44100:duration=20" -ac 1 -c:a pcm_s16le "$W/t44m.wav"
q -f lavfi -i "sine=frequency=1000:sample_rate=44100:duration=30" -ac 2 -c:a libmp3lame -b:a 128k "$W/t44.mp3"
q -f lavfi -i "sine=frequency=1000:sample_rate=48000:duration=30" -ac 2 -c:a libmp3lame -b:a 128k "$W/t48.mp3"
q -f lavfi -i "sine=frequency=500:sample_rate=44100:duration=30" -ac 1 -c:a libmp3lame -b:a 64k "$W/t44m.mp3"
q -f lavfi -i "sine=frequency=1000:sample_rate=44100:duration=30" -ac 2 -c:a libmp3lame -b:a 128k -id3v2_version 3 \
  -metadata title=x -metadata artist=y "$W/t44id3.mp3"

check wav44_stereo   "$W/t44s.wav" 1000 20
check wav44_mono     "$W/t44m.wav" 440 20
check wav44_offset   "$W/t44s.wav" 1000 15 5
check wav44_loop     "$W/t44s.wav" 1000 50 0 50
check mp3_44_stereo  "$W/t44.mp3" 1000 30
check mp3_48_stereo  "$W/t48.mp3" 1000 30
check mp3_44_mono    "$W/t44m.mp3" 500 30
check mp3_id3        "$W/t44id3.mp3" 1000 30
check mp3_offset     "$W/t44.mp3" 1000 20 10
check mp3_loop       "$W/t44.mp3" 1000 70 0 70

for f in "$@"; do
  b=$(basename "$f"); "$W/producer_test" "$f" "$W/$b.out.wav" 2>&1 | tail -2
done
[ $fail = 0 ] && echo "all passed" || { echo "FAILED"; exit 1; }
