#!/usr/bin/env python3
"""Hatch Studio write-back (2026-10-03): merge per-item overrides into /config/www/hatch/overrides.json, served at
/local/hatch/overrides.json and read by HA's Theme Songs scripts (via sensor.hatch_overrides) and the laptop's Playtime.
usage: portal_set.py set <b64 json {"path","field","value"}> | portal_set.py reset <b64 json {"path"}>
Strict validation: path ^[a-z0-9_/.-]+$, no "..", must exist in the mirrored themes/show/card manifests; field in
{enabled, colour_rgb, effect}; enabled = bool; colour_rgb = 3 floats 0..1 with the nursery colour rule (red/orange hue
<40° or >340°, saturation >0.15 → pink 1.0/0.39/0.67); effect in {Beat, Audio Reactive, None}. Atomic write under a lock."""
import base64, colorsys, datetime, fcntl, json, os, re, sys
ROOT = '/config/www/hatch'; OUT = os.path.join(ROOT, 'overrides.json'); LOCK = os.path.join(ROOT, '.overrides.lock')
FIELDS = {'enabled', 'colour_rgb', 'effect'}; EFFECTS = {'Beat', 'Audio Reactive', 'None'}

def known_paths():
    p = set()
    try:
        for it in json.load(open(os.path.join(ROOT, 'themes/manifest.json')))['items']: p.add('themes/' + it['file'])
    except Exception: pass
    try:
        for f in json.load(open(os.path.join(ROOT, 'show/show_manifest.json')))['files']: p.add(f['path']); p.add('show/' + f['path'])
    except Exception: pass
    try:
        for f in json.load(open(os.path.join(ROOT, 'card/card_manifest.json')))['files']: p.add(f['path'])
    except Exception: pass
    return p

def fail(msg): print('REJECTED: ' + msg); sys.exit(2)

mode = sys.argv[1] if len(sys.argv) > 1 else ''
try: req = json.loads(base64.b64decode(sys.argv[2]).decode())
except Exception: fail('bad payload')
path = str(req.get('path', ''))
if not re.match(r'^[a-z0-9_/.-]{1,200}$', path) or '..' in path: fail('bad path')
if path not in known_paths(): fail('unknown path ' + path)
with open(LOCK, 'w') as lk:
    fcntl.flock(lk, fcntl.LOCK_EX)
    try: data = json.load(open(OUT))
    except Exception: data = {'items': {}}
    items = data.setdefault('items', {})
    if mode == 'reset':
        items.pop(path, None)
    elif mode == 'set':
        field, value = req.get('field'), req.get('value')
        if field not in FIELDS: fail('bad field')
        if field == 'enabled':
            if not isinstance(value, bool): fail('enabled must be true/false')
        elif field == 'effect':
            if value not in EFFECTS: fail('bad effect')
        else:
            if not (isinstance(value, list) and len(value) == 3 and all(isinstance(v, (int, float)) and 0 <= v <= 1 for v in value)): fail('colour_rgb must be 3 numbers 0..1')
            h, s, v = colorsys.rgb_to_hsv(*value)
            if s > 0.15 and (h * 360 < 40 or h * 360 > 340): value = [1.0, 0.39, 0.67]     # nursery rule: no red/orange
            value = [round(float(x), 3) for x in value]
        items.setdefault(path, {})[field] = value
    else:
        fail('mode must be set or reset')
    data['updated'] = datetime.datetime.now().astimezone().isoformat(timespec='seconds')
    tmp = OUT + '.tmp'; json.dump(data, open(tmp, 'w'), indent=1); os.replace(tmp, OUT)
print('OK', mode, path, json.dumps(items.get(path, {})))
