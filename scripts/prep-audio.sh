#!/usr/bin/env bash
# Prepare any audio (file or YouTube search/URL) for the Hatch speaker, the way that was
# confirmed "perfect" by ear on 2026-10-01: one conversion from the best source, mono,
# bass below 150 Hz removed, 48 kHz 16-bit FLAC. Since firmware 0.1.0-alpha.3 streams are played at half scale
# on the device, so files are prepared 6 dB hotter than before (peak about -1 dBFS): same result at the speaker.
# NEVER 44.1 kHz (plays at half speed on this unit) and never 24-bit (decoder rejects it).
#   scripts/prep-audio.sh "ytsearch1:Hop Little Bunnies song" bunnies
#   scripts/prep-audio.sh some/file.mp3 name
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $# -eq 2 ]] || { echo "usage: scripts/prep-audio.sh <file | URL | ytsearch1:query> <name>"; exit 1; }
mkdir -p extracted/sounds
src="$1"; name="$2"; out="extracted/sounds/${name}.flac"
if [[ ! -f "$src" ]]; then
  rm -f extracted/sounds/${name}_src.*          # a stale download of the same name would be reused otherwise
  yt-dlp -q --no-playlist -f bestaudio -o "extracted/sounds/${name}_src.%(ext)s" "$src" </dev/null   # yt-dlp reads stdin
  src=$(ls extracted/sounds/${name}_src.* | head -1)
fi
# Soft start and a 4 s fade-out so the hand-over to the next sound (e.g. back to Water) is never abrupt.
dur=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$src")
fo=$(python3 -c "print(max(0.0, float('$dur') - 4.0))")
ffmpeg -hide_banner -loglevel error -y -i "$src" \
  -af "pan=mono|c0=0.5*c0+0.5*c1,highpass=f=150:poles=2,volume=+3dB,alimiter=limit=0.89:level=false,afade=t=in:d=0.3,afade=t=out:st=${fo}:d=4" \
  -ar 48000 -sample_fmt s16 -c:a flac "$out" </dev/null
# Same loudness as everything else on the playlists (-17 LUFS); peaks alone left some songs 16 dB quieter.
python3 scripts/loudnorm.py "$out" >/dev/null
echo "$out  ->  scripts/hatch-api.py play http://192.168.1.46:8099/${name}.flac  (serve extracted/sounds on :8099)"
