#!/usr/bin/env bash
# Prepare any audio (file or YouTube search/URL) for the Hatch speaker, the way that was
# confirmed "perfect" by ear on 2026-10-01: one conversion from the best source, mono,
# bass below 150 Hz removed, ~5 dB peak headroom, 48 kHz 16-bit FLAC.
# NEVER 44.1 kHz (plays at half speed on this unit) and never 24-bit (decoder rejects it).
#   scripts/prep-audio.sh "ytsearch1:Hop Little Bunnies song" bunnies
#   scripts/prep-audio.sh some/file.mp3 name
set -euo pipefail
src="$1"; name="$2"; out="extracted/sounds/${name}.flac"
if [[ ! -f "$src" ]]; then
  yt-dlp -q --no-playlist -f bestaudio -o "extracted/sounds/${name}_src.%(ext)s" "$src"
  src=$(ls extracted/sounds/${name}_src.* | head -1)
fi
ffmpeg -hide_banner -loglevel error -y -i "$src" \
  -af "pan=mono|c0=0.5*c0+0.5*c1,highpass=f=150:poles=2,volume=-3dB,alimiter=limit=0.7:level=false" \
  -ar 48000 -sample_fmt s16 -c:a flac "$out"
echo "$out  ->  scripts/hatch-api.py play http://192.168.1.46:8099/${name}.flac  (serve extracted/sounds on :8099)"
