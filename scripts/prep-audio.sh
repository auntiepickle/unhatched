#!/usr/bin/env bash
# Prepare a local audio file for the Hatch speaker: one conversion from the best source you have, mono,
# bass below 150 Hz removed, 48 kHz 16-bit FLAC, levelled to the playlist loudness (-17 LUFS).
# Confirmed by ear on the device (2026-10-01). Only use audio you have the rights to.
# NEVER 44.1 kHz (plays at half speed on this unit) and never 24-bit (the decoder rejects it).
#   scripts/prep-audio.sh some/file.mp3 name      # writes extracted/sounds/name.flac
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $# -eq 2 && -f "$1" ]] || { echo "usage: scripts/prep-audio.sh <audio file> <name>"; exit 1; }
mkdir -p extracted/sounds
src="$1"; name="$2"; out="extracted/sounds/${name}.flac"
# Soft start and a 4 s fade-out so the hand-over to the next sound (e.g. back to Water) is never abrupt.
dur=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$src")
fo=$(python3 -c "print(max(0.0, float('$dur') - 4.0))")
ffmpeg -hide_banner -loglevel error -y -i "$src" \
  -af "pan=mono|c0=0.5*c0+0.5*c1,highpass=f=150:poles=2,volume=+3dB,alimiter=limit=0.89:level=false,afade=t=in:d=0.3,afade=t=out:st=${fo}:d=4" \
  -ar 48000 -sample_fmt s16 -c:a flac "$out" </dev/null
# Same loudness as everything else on the playlists (-17 LUFS); peaks alone left some songs 16 dB quieter.
python3 scripts/loudnorm.py "$out" >/dev/null
echo "$out  (copy it to where Home Assistant hosts the Hatch content, e.g. www/hatch/themes/, and run card_export.py)"
