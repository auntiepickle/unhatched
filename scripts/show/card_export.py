#!/usr/bin/env python3
"""Export WAV copies of all Playtime audio for the Hatch's SD card (docs/issues/sd-library.md).
The card player only plays PCM WAV, so every song and speech piece is decoded to 16-bit mono WAV at its own rate
(48 kHz here; never 44.1k). Writes extracted/sounds/card/<path>.wav and card/index.txt, one line per file:
<path relative to /Playtime>\t<bytes>\t<crc32 hex>. HA mirrors card/ to /local/hatch/card/; the Hatch's
"Card Sync" downloads from there into /Playtime/ on the clone card. Incremental: unchanged sources are skipped."""
import glob, os, subprocess, zlib
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'); SND = os.path.join(ROOT, 'extracted', 'sounds')
OUT = os.path.join(SND, 'card')
SOURCES = ['themes/*.flac', 'jokes/call/*.flac', 'jokes/duet/*.flac', 'jokes/qa/*.flac', 'learn/*.flac', 'tags/*.flac', 'dubs/*.flac',
           'tts/silly_*.flac', 'tts/little_poo.flac', 'sfx/toot_*.flac', 'scenes/*.flac',
           'stories/*/*.flac', 'stories/*.flac']   # bedtime stories too (10-05: streaming them over the bedroom's weak Wi-Fi stuttered)

def crc32(p):
    c = 0
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''): c = zlib.crc32(b, c)
    return c & 0xFFFFFFFF

lines, built = [], 0
for g in SOURCES:
    for src in sorted(glob.glob(os.path.join(SND, g))):
        rel = os.path.relpath(src, SND)[:-5] + '.wav'
        dst = os.path.join(OUT, rel)
        if not os.path.exists(dst) or os.path.getmtime(dst) < os.path.getmtime(src):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            rate = subprocess.check_output(['ffprobe', '-v', 'error', '-select_streams', 'a:0', '-show_entries', 'stream=sample_rate',
                                            '-of', 'csv=p=0', src]).decode().strip()
            rate = '48000' if rate in ('44100', '22050', '11025') else rate          # never the 44.1k family
            if rel.startswith('stories/'): rate = '24000'   # LibriVox sources are 22.05k/64 kbps: 24k loses nothing and
                                                            # fits the card (its FAT partition is the old 16 GB one)
            subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-i', src, '-ac', '1', '-ar', rate,
                            '-sample_fmt', 's16', '-map_metadata', '-1', '-fflags', '+bitexact', dst + '.part.wav'], check=True)
            os.replace(dst + '.part.wav', dst); built += 1
        lines.append(f'{rel}\t{os.path.getsize(dst)}\t{crc32(dst):08x}')
with open(os.path.join(OUT, 'index.txt.part'), 'w') as f: f.write('\n'.join(lines) + '\n')
os.replace(os.path.join(OUT, 'index.txt.part'), os.path.join(OUT, 'index.txt'))
total = sum(int(l.split('\t')[1]) for l in lines)
print(f'{len(lines)} files ({built} built), {total / 1e6:.0f} MB -> {OUT}')
