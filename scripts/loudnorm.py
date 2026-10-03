#!/usr/bin/env python3
"""Two-pass EBU R128 loudness normalisation for Hatch audio (linear gain, no pumping), in place.
All prepared music/speech should sit at the same loudness so nothing on a playlist jumps out or disappears.
Usage: loudnorm.py [--target -17] file.flac ...   (writes 48 kHz mono 16-bit FLAC, true peak <= -1.5 dBTP)"""
import json, os, re, shutil, subprocess, sys, tempfile
args = sys.argv[1:]; target = -17.0
if args[:1] == ['--target']: target = float(args[1]); args = args[2:]
for f in args:
    af1 = f'loudnorm=I={target}:TP=-1.5:LRA=20:print_format=json'
    err = subprocess.run(['ffmpeg', '-hide_banner', '-i', f, '-af', af1, '-f', 'null', '-'], capture_output=True, text=True).stderr
    m = json.loads(re.search(r'\{[^{}]*"input_i"[^{}]*\}', err, re.S).group(0))
    af2 = (f'loudnorm=I={target}:TP=-1.5:LRA=20:linear=true:measured_I={m["input_i"]}:measured_TP={m["input_tp"]}'
           f':measured_LRA={m["input_lra"]}:measured_thresh={m["input_thresh"]}:offset={m["target_offset"]},aresample=48000')
    with tempfile.TemporaryDirectory() as td:
        wav = os.path.join(td, 'n.wav')
        subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-i', f, '-af', af2, '-ac', '1', '-sample_fmt', 's16', wav], check=True)
        part = os.path.join(td, 'n.flac')   # encode aside, then swap in: a file being streamed keeps its old copy
        subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-i', wav, '-c:a', 'flac', part], check=True)
        shutil.move(part, f + '.part'); os.replace(f + '.part', f)
    print(f"{os.path.basename(f)}: {float(m['input_i']):.1f} -> {target} LUFS", flush=True)
