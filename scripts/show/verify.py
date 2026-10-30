#!/usr/bin/env python3
"""Check rendered show audio: 48000 Hz, mono, s16 FLAC, sane duration, -16 LUFS / true peak <= -1.5 dBTP,
and list the silent gaps (silencedetect) so call-and-response pauses can be checked against expectations.
  scripts/show/verify.py                     # all of jokes/, learn/, tags/
  scripts/show/verify.py extracted/sounds/jokes/call/kk_01.flac --gaps"""
import glob, json, os, re, subprocess, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
SOUNDS = os.path.join(ROOT, 'extracted', 'sounds')


def probe(f):
    j = json.loads(subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries',
                                            'stream=codec_name,sample_rate,channels,sample_fmt,bits_per_raw_sample:format=duration',
                                            '-of', 'json', f]))
    s = j['streams'][0]
    return s['codec_name'], int(s['sample_rate']), s['channels'], s['sample_fmt'], float(j['format']['duration'])


def loud_and_gaps(f, min_gap=0.8):
    r = subprocess.run(['ffmpeg', '-hide_banner', '-nostdin', '-i', f, '-af',
                        f'silencedetect=n=-45dB:d={min_gap},ebur128=peak=true', '-f', 'null', '-'], capture_output=True, text=True).stderr
    summ = r[r.rfind('Summary:'):]
    i = float(re.search(r'I:\s+(-?[\d.]+) LUFS', summ).group(1))
    tp = float(re.search(r'Peak:\s+(-?[\d.inf]+) dBFS', summ).group(1))
    gaps = [(float(a), float(b)) for a, b in zip(re.findall(r'silence_start: (-?[\d.]+)', r), re.findall(r'silence_end: ([\d.]+)', r))]
    return i, tp, gaps


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    show_gaps = '--gaps' in sys.argv
    files = args or sorted(glob.glob(f'{SOUNDS}/jokes/*/*.flac') + glob.glob(f'{SOUNDS}/learn/*.flac') + glob.glob(f'{SOUNDS}/tags/*.flac'))
    bad = 0
    for f in files:
        codec, sr, ch, fmt, dur = probe(f)
        i, tp, gaps = loud_and_gaps(f)
        probs = []
        if (codec, sr, ch, fmt) != ('flac', 48000, 1, 's16'):
            probs.append(f'format {codec}/{sr}/{ch}ch/{fmt}')
        if not 2.0 <= dur <= 40:
            probs.append(f'duration {dur:.1f}s')
        if abs(i + 16) > 0.7:
            probs.append(f'loudness {i} LUFS')
        if tp > -1.4:
            probs.append(f'true peak {tp} dBTP')
        bad += bool(probs)
        g = ' '.join(f'{b - a:.1f}@{a:.1f}' for a, b in gaps) if show_gaps else ''
        print(f'{"FAIL" if probs else "ok  "} {os.path.relpath(f, SOUNDS):32} {dur:5.1f}s {i:6.1f} LUFS tp {tp:5.1f}  {"; ".join(probs)} {g}')
    print(f'{len(files)} files, {bad} with problems')
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
