#!/usr/bin/env python3
"""On-demand Piper render for the nursery Hatch (runs inside the HA container via shell_command.hatch_tts_render,
called by the local-only webhook automation in packages/hatch_tts_webhook.yaml). 2026-10-02, for the laptop's joke batches.
args: <dir> <id> <text_base64> [voice] [speed]. dir/id must match ^[a-z0-9_]{1,40}$; text ≤ 300 chars after decoding.
voice (2026-10-02, the parent: "better AI voice", dialogues in different voices): a Kokoro-82M voice (kokoro-fastapi CPU,
127.0.0.1:8880, compose/kokoro), validated against the server's own English voice list; default af_heart;
"lessac" = the old Piper voice. speed (2026-10-03, the parent: "the speech is a little fast"): Kokoro's native
speed, 0.7-1.2, default 1.0 (ignored for lessac). Kokoro output is 24 kHz 16-bit mono (requested as raw PCM; its streamed WAV header
carries a bogus length).
The text goes through /config/hatch/kid_words.json first (the parent: every text spoken on the Hatch is kid-versioned).
Talks to Piper over Wyoming at 127.0.0.1:10200 (no HA token). Writes /config/www/hatch/tts/<dir>/<id>.wav atomically."""
import base64, json, os, re, socket, sys, wave
ROOT = '/config/www/hatch/tts'
SAFE = re.compile(r'^[a-z0-9_]{1,40}$')

def kidify(text):
    table = json.load(open('/config/hatch/kid_words.json'))['words']
    for k in sorted(table, key=len, reverse=True):
        rep = table[k]
        text = re.sub(r'(?<![\w-])' + re.escape(k) + r'(?![\w-])', lambda m: rep.capitalize() if m.group(0)[:1].isupper() and rep else rep, text, flags=re.I)
    return re.sub(r'\s{2,}', ' ', re.sub(r'\s+([,.!?])', r'\1', text)).strip()

KOKORO = 'http://127.0.0.1:8880'
DEFAULT_VOICE = 'af_heart'

def kokoro_voices():
    import urllib.request
    v = json.load(urllib.request.urlopen(KOKORO + '/v1/audio/voices', timeout=10))['voices']
    names = [x if isinstance(x, str) else (x.get('id') or x.get('name')) for x in v]
    return {n for n in names if re.match(r'^[ab][fm]_[a-z_]+$', n) and '_v0' not in n}

def kokoro(text, voice, speed=1.0):
    import urllib.request
    req = urllib.request.Request(KOKORO + '/v1/audio/speech', method='POST', headers={'Content-Type': 'application/json'},
                                 data=json.dumps({'model': 'kokoro', 'input': text, 'voice': voice, 'response_format': 'pcm', 'speed': speed}).encode())
    return 24000, 2, 1, urllib.request.urlopen(req, timeout=60).read()

def read_event(f):
    header = json.loads(f.readline())
    data = header.get('data') or {}
    if header.get('data_length'): data.update(json.loads(f.read(header['data_length'])))
    payload = f.read(header['payload_length']) if header.get('payload_length') else b''
    return header['type'], data, payload

def synth(text):
    s = socket.create_connection(('127.0.0.1', 10200), timeout=30); f = s.makefile('rb')
    s.sendall((json.dumps({'type': 'synthesize', 'data': {'text': text, 'voice': {'name': 'en_US-lessac-medium'}}}) + '\n').encode())
    rate, width, ch, pcm = 22050, 2, 1, bytearray()
    while True:
        t, d, p = read_event(f)
        if t == 'audio-start': rate, width, ch = d.get('rate', rate), d.get('width', width), d.get('channels', ch)
        elif t == 'audio-chunk': pcm += p
        elif t == 'audio-stop': break
        elif t == 'error': raise RuntimeError(d)
    s.close(); return rate, width, ch, bytes(pcm)

d, i, b64 = sys.argv[1], sys.argv[2], sys.argv[3]
voice = (sys.argv[4] if len(sys.argv) > 4 and sys.argv[4] else DEFAULT_VOICE)
try:
    speed = float(sys.argv[5]) if len(sys.argv) > 5 and sys.argv[5] else 1.0
except ValueError:
    sys.exit('bad speed')
if not 0.7 <= speed <= 1.2: sys.exit('speed out of range 0.7-1.2')
if not (SAFE.match(d) and SAFE.match(i)): sys.exit('bad id/dir')
text = base64.b64decode(b64).decode('utf-8')
if not 0 < len(text) <= 300: sys.exit('bad text length')
text = kidify(text)
if voice == 'lessac':
    rate, width, ch, pcm = synth(text)
else:
    if voice not in kokoro_voices(): sys.exit(f'unknown voice {voice}')
    rate, width, ch, pcm = kokoro(text, voice, speed)
out = os.path.join(ROOT, d); os.makedirs(out, exist_ok=True)
tmp = os.path.join(out, f'.{i}.tmp')
with wave.open(tmp, 'wb') as w: w.setnchannels(ch); w.setsampwidth(width); w.setframerate(rate); w.writeframes(pcm)
os.replace(tmp, os.path.join(out, f'{i}.wav'))
print(f'{d}/{i}.wav {voice} x{speed} {len(pcm)} bytes: {text}')
