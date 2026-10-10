#!/usr/bin/env python3
"""Render text to WAV with HA's Piper (tts.piper, en_US-lessac-medium) for the nursery Hatch, ALWAYS passing it
through the kid-words table first (/config/hatch/kid_words.json, the parent 2026-10-02: every text HA speaks or shows on
the Hatch is kid-versioned). Render only; nothing is played. Output 22.05 kHz mono WAV (the laptop converts to 48 k).
usage: hatch_tts.py <out_dir> <id>=<text> [...]      or   hatch_tts.py <out_dir> --file lines.tsv (id<TAB>text)"""
import json, os, re, sys, urllib.request
CFG = os.path.expanduser('~/server/configs/homeassistant')
TABLE = json.load(open(os.path.join(CFG, 'hatch/kid_words.json')))['words']
T = open(os.path.expanduser('~/.config/ha-token')).read().strip(); H = 'http://localhost:8123'

def kidify(text):
    for k in sorted(TABLE, key=len, reverse=True):              # "shut up" before "up"-anything; whole words only,
        pat = r'(?<![\w-])' + re.escape(k) + r'(?![\w-])'       # never inside "pee-pee" (hyphen counts as part of a word)
        text = re.sub(pat, lambda m: match_case(m.group(0), TABLE[k]), text, flags=re.I)
    return re.sub(r'\s{2,}', ' ', re.sub(r'\s+([,.!?])', r'\1', text)).strip()

def match_case(src, repl):
    return repl.capitalize() if src[:1].isupper() and repl else repl

def render(text):
    req = urllib.request.Request(H + '/api/tts_get_url', method='POST', headers={'Authorization': f'Bearer {T}', 'Content-Type': 'application/json'},
                                 data=json.dumps({'engine_id': 'tts.piper', 'message': text, 'options': {'preferred_format': 'wav'}}).encode())
    url = json.load(urllib.request.urlopen(req, timeout=60))['url'].replace('http://homeassistant.local:8123', H)
    return urllib.request.urlopen(url, timeout=60).read()

if __name__ == '__main__':
    out = sys.argv[1]; os.makedirs(out, exist_ok=True)
    pairs = [l.split('\t', 1) for l in open(sys.argv[3]).read().splitlines() if '\t' in l] if sys.argv[2:3] == ['--file'] else [a.split('=', 1) for a in sys.argv[2:]]
    failed = []
    for cid, text in pairs:
        k = kidify(text)
        try:
            data = render(k)
            assert data[:4] == b'RIFF'
            open(os.path.join(out, f'{cid.strip()}.wav'), 'wb').write(data)
            print(f'{cid.strip():10s} {len(data):7d} B  {k}' + ('' if k == text else f'   (was: {text})'))
        except Exception as e:
            failed.append(cid); print(f'{cid} FAILED {e}')
    print('failed:', failed or 'none')
