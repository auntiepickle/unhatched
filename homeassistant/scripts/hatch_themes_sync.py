#!/usr/bin/env python3
"""Mirror the laptop's Theme Songs (http://192.0.2.46:8099/themes/manifest.json + files, sha256-verified, atomic,
stale files removed) into HA's www/hatch/themes/, regenerate packages/hatch_songs.yaml (hatch_songs.py) and reload
input_select/script/automation — but only when no HA song/story/toot script is running (a script reload stops running
scripts); otherwise it waits (checks every 30 s, up to 2 h). Downloads are throttled (~2 MB/s, --rate MBps). usage: hatch_themes_sync.py [--rate 2]"""
import hashlib, json, os, subprocess, sys, time, urllib.request

# 2026-10-05 the parent: "we dont want the laptop streaming stuff by default" - unless --http, every request for the laptop's old
# server (http://192.0.2.46:8099/<path>) is read from the same <path> in the SMB staging folder on the Home Assistant host
# (/path/to/hatch-card, share //nas/share/hatch-card; --from-dir DIR overrides). HA API calls are untouched.
_WORKSTATION = 'http://192.0.2.46:8099/'
HTTP = '--http' in sys.argv
if not HTTP:
    _SRC = sys.argv[sys.argv.index('--from-dir') + 1] if '--from-dir' in sys.argv else '/path/to/hatch-card'
    _orig_urlopen = urllib.request.urlopen
    def _staged_urlopen(u, *a, **kw):
        url = u if isinstance(u, str) else u.full_url
        if url.startswith(_WORKSTATION):
            rel = url[len(_WORKSTATION):]
            if '..' in rel.split('/'): raise ValueError('unsafe path ' + rel)
            return open(os.path.join(_SRC, rel), 'rb')
        return _orig_urlopen(u, *a, **kw)
    urllib.request.urlopen = _staged_urlopen

B = 'http://192.0.2.46:8099/themes/'
D = os.path.expanduser('~/server/configs/homeassistant/www/hatch/themes')
T = open(os.path.expanduser('~/.config/ha-token')).read().strip(); H = 'http://localhost:8123/api'
BUSY = ['script.hatch_play_songs', 'script.hatch_play_song', 'script.hatch_bedtime_stories', 'script.hatch_play_next_story', 'script.hatch_play_story', 'script.hatch_toot']

def ha(path, data=None):
    req = urllib.request.Request(H + path, data=json.dumps(data).encode() if data is not None else None, method='POST' if data is not None else 'GET',
                                 headers={'Authorization': f'Bearer {T}', 'Content-Type': 'application/json'})
    return json.load(urllib.request.urlopen(req, timeout=30))

RATE = float(sys.argv[sys.argv.index('--rate') + 1]) * 1e6 if '--rate' in sys.argv else 2e6
if not HTTP: RATE = 1e12   # local disk: no throttle   # bytes/s; Playtime may be streaming
_sent = [0, time.time()]
def fetch(url):
    chunks = []
    with urllib.request.urlopen(url, timeout=300) as r:
        while True:
            c = r.read(65536)
            if not c: break
            chunks.append(c); _sent[0] += len(c)
            ahead = _sent[0] / RATE - (time.time() - _sent[1])
            if ahead > 0: time.sleep(ahead)
    return b''.join(chunks)
m = json.loads(urllib.request.urlopen(B + 'manifest.json', timeout=30).read())
keep, ok, new = {'manifest.json'}, 0, []
for it in m['items']:
    keep.add(it['file']); p = os.path.join(D, it['file'])
    if os.path.exists(p) and hashlib.sha256(open(p, 'rb').read()).hexdigest() == it['sha256']:
        ok += 1; continue
    data = fetch(B + it['file'])
    if hashlib.sha256(data).hexdigest() != it['sha256']:
        print('MISMATCH (not saved):', it['file']); continue
    tmp = os.path.join(D, '.' + it['file'] + '.tmp'); open(tmp, 'wb').write(data); os.replace(tmp, p); ok += 1
    new.append(f"{it['title']} {it.get('colour_rgb')}")
open(os.path.join(D, 'manifest.json'), 'w').write(json.dumps(m, indent=1))
for f in os.listdir(D):
    if f not in keep and not f.startswith('.'): os.remove(os.path.join(D, f)); print('removed stale', f)
print(f'{ok}/{len(m["items"])} verified; new/changed: ' + ('; '.join(new) or 'none'))
print(subprocess.run([os.path.expanduser('~/scripts/hatch_songs.py')], capture_output=True, text=True).stdout.strip())
for i in range(240):
    busy = [e for e in BUSY if ha(f'/states/{e}')['state'] == 'on']
    if not busy: break
    if i == 0: print('waiting for', ', '.join(busy), 'to finish before reloading')
    time.sleep(30)
else:
    sys.exit('still busy after 2 h; not reloaded')
for d in ('input_select', 'script', 'automation'):
    ha(f'/services/{d}/reload', {})
time.sleep(2)
print('reloaded;', len(ha('/states/input_select.nursery_hatch_song')['attributes']['options']), 'songs in the picker')
