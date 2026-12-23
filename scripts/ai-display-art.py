#!/usr/bin/env python3
"""Ask a local LLM (Ollama; set OLLAMA_URL, model qwen3:8b) to design a 7-segment animation, preview it, and send it to the Hatch.
Usage: ai-display-art.py "a bunny eating a carrot" [--beat] [--dry-run]
The Hatch plays it in Display mode "Custom" (text entity "Display Art"; format in hatch-rest.yaml)."""
import asyncio, json, os, re, sys, urllib.request
REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
OLLAMA = os.environ.get('OLLAMA_URL', 'http://localhost:11434/api/generate')
SEG = {'a': 0x01, 'b': 0x02, 'c': 0x04, 'd': 0x08, 'e': 0x10, 'f': 0x20, 'g': 0x40}
# A small model can't reason about single segments, so it composes named shapes ("sprites") placed in digit slots;
# this script turns them into segments. Each sprite fills one digit (0..3, left to right).
SPRITES = {
    'bunny': 'bcdefg', 'bunny_crouch': 'cdeg', 'bunny_jump': 'abfg', 'ball_low': 'cdeg', 'ball_high': 'abfg',
    'ball_mid': 'bcg', 'star': 'adg', 'sparkle_a': 'bf', 'sparkle_b': 'ce', 'heart_left': 'abfg', 'heart_right': 'abfg',
    'carrot': 'bcg', 'drop_top': 'a', 'drop_mid': 'g', 'drop_bottom': 'd', 'wave_up': 'abf', 'wave_down': 'cde',
    'fish_tail': 'bcg', 'fish_body': 'cdeg', 'bubble': 'abfg', 'box': 'abcdef', 'eye_open': 'abfg', 'eye_closed': 'g',
    'smile': 'cde', 'mouth_o': 'cdeg', 'sun': 'abcdefg', 'moon_left': 'adef', 'moon_right': 'abcd', 'zz': 'abdeg',
    'bar_1': 'd', 'bar_2': 'dg', 'bar_3': 'adg', 'left_line': 'ef', 'right_line': 'bc', 'dash': 'g', 'blank': ''}
PROMPT = """You animate a tiny 4-slot display on a toddler's nightlight. Each frame places SPRITES into slots 0..3 (left to
right); one sprite per slot; slots not listed are blank. A colon between slot 1 and slot 2 can blink (colon: true/false).
Sprites: {sprites}.
A single capital letter A-Z or digit 0-9 is also allowed as a sprite (shown as a 7-segment character).
Tips: motion = the same sprite moving to the next slot over successive frames; a bunny hop = bunny_crouch in slot N,
then bunny_jump in slot N+1, then bunny in slot N+1. A ball bounce = ball_high / ball_mid / ball_low in turn. Twinkle =
star and sparkle_a/sparkle_b alternating. Keep most slots blank so the motion reads. Loop smoothly.
Animate: {what}
Give 8 to 16 frames, each with "slots" (list of {{"slot": 0-3, "sprite": name}}), "colon" and "ms" (150 to 700)."""
SCHEMA = {"type": "object", "properties": {"frames": {"type": "array", "items": {"type": "object", "properties": {
    "slots": {"type": "array", "items": {"type": "object", "properties": {"slot": {"type": "integer"}, "sprite": {"type": "string"}},
              "required": ["slot", "sprite"]}}, "colon": {"type": "boolean"}, "ms": {"type": "integer"}},
    "required": ["slots", "colon", "ms"]}}}, "required": ["frames"]}
FONT = {c: v for c, v in zip('0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ',
        [0x3f,0x06,0x5b,0x4f,0x66,0x6d,0x7d,0x07,0x7f,0x6f,0x77,0x7c,0x39,0x5e,0x79,0x71,0x3d,0x76,0x30,0x1e,0x75,0x38,
         0x15,0x37,0x3f,0x73,0x6b,0x33,0x6d,0x78,0x3e,0x3e,0x2a,0x76,0x6e,0x5b])}

def sprite_bits(name):
    name = str(name).strip()
    if len(name) == 1 and name.upper() in FONT: return FONT[name.upper()]
    segs = SPRITES.get(name.lower(), '')
    return sum(SEG[ch] for ch in segs)

def generate(what):
    body = {"model": "qwen3:8b", "prompt": PROMPT.format(what=what, sprites=', '.join(SPRITES)), "stream": False,
            "think": False, "options": {"temperature": 0.7}, "format": SCHEMA}
    r = json.load(urllib.request.urlopen(urllib.request.Request(OLLAMA, json.dumps(body).encode(), {"Content-Type": "application/json"}), timeout=600))
    frames = []
    for f in json.loads(r['response'])['frames']:
        d = [0, 0, 0, 0]
        for s in f.get('slots', []):
            k = int(s.get('slot', -1))
            if 0 <= k < 4: d[k] = sprite_bits(s.get('sprite', ''))
        frames.append({'bits': d, 'colon': bool(f.get('colon')), 'ms': f.get('ms', 300)})
    dedup = []                                  # merge identical consecutive frames into one longer frame
    for f in frames:
        if dedup and dedup[-1]['bits'] == f['bits'] and dedup[-1]['colon'] == f['colon']: dedup[-1]['ms'] += f['ms']
        else: dedup.append(f)
    return dedup

def encode(frames, beat):
    out = []
    for f in frames[:18]:
        b = f['bits']
        ms = max(100, min(1500, int(f.get('ms', 300))))
        out.append(''.join(f'{x:02X}' for x in b) + (':' if f.get('colon') else '') + f'/{ms}')
    s = ('!' if beat else '') + ';'.join(out)
    while len(s) > 255: s = s[:s.rfind(';')]
    return s

def render(code):
    """3-row ASCII preview of each frame."""
    rows = []
    for fr in code.lstrip('!').split(';'):
        hexs, ms = fr.split('/'); colon = ':' in hexs; hexs = hexs.replace(':', '')
        ds = [int(hexs[i:i + 2], 16) for i in range(0, 8, 2)]
        t = m = bt = ''
        for i, x in enumerate(ds):
            sep = (':' if colon else ' ') if i == 2 else ' '
            t += sep + ' ' + ('_' if x & 1 else ' ') + ' '
            m += sep + ('|' if x & 0x20 else ' ') + ('_' if x & 0x40 else ' ') + ('|' if x & 2 else ' ')
            bt += sep + ('|' if x & 0x10 else ' ') + ('_' if x & 8 else ' ') + ('|' if x & 4 else ' ')
        rows.append(f'{t}\n{m}\n{bt}   {ms} ms\n')
    return '\n'.join(rows)

async def send(code):
    from aioesphomeapi import APIClient
    key = re.search(r'^api_encryption_key:\s*"?([^"\n]+)"?', open(os.path.join(REPO, 'secrets.yaml')).read(), re.M).group(1)
    c = APIClient(os.environ.get('HATCH_HOST', '192.168.1.4'), 6053, None, noise_psk=key); await c.connect(login=True)
    ents, _ = await c.list_entities_services(); E = {e.name: e for e in ents}
    c.text_command(E['Display Art'].key, code); c.select_command(E['Display'].key, 'Custom')
    await asyncio.sleep(0.7); await c.disconnect()

if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    what = ' '.join(args) or 'a bunny hopping'
    code = encode(generate(what), '--beat' in sys.argv)
    print(render(code)); print(code)
    if '--dry-run' not in sys.argv: asyncio.run(send(code)); print('sent to the Hatch (Display = Custom)')
