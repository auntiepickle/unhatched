#!/usr/bin/env python3
"""Mirror the Playtime show's audio from the laptop (http://192.0.2.46:8099/show_manifest.json: files[] = {path, bytes,
sha256}) into HA's www/hatch/show/<path> so the Hatch streams it from the HA host, not the workstation (2026-10-03: the workstation's own
traffic made songs stutter). Skips files whose sha256 already matches, downloads the rest throttled (~2 MB/s, Playtime may
be streaming), verifies sha256, writes atomically, removes files no longer in the manifest. themes/ and sfx/ have their
own syncs (hatch_themes_sync.py, hatch_sfx_sync.py). usage: hatch_show_sync.py [--rate MBps]"""
import hashlib, json, os, re, sys, time, urllib.request

# 2026-10-05 the parent: "we dont want the laptop streaming stuff by default" - unless --http, every request for the workstation's old
# server (http://192.0.2.46:8099/<path>) is read from the same <path> in the SMB staging folder on the HA host
# (/path/to/hatch-card, share //nas/share/hatch-card; --from-dir DIR overrides). HA API calls are untouched.
_OLD_SERVER = 'http://192.0.2.46:8099/'
HTTP = '--http' in sys.argv
if not HTTP:
    _SRC = sys.argv[sys.argv.index('--from-dir') + 1] if '--from-dir' in sys.argv else '/path/to/hatch-card'
    _orig_urlopen = urllib.request.urlopen
    def _staged_urlopen(u, *a, **kw):
        url = u if isinstance(u, str) else u.full_url
        if url.startswith(_OLD_SERVER):
            rel = url[len(_OLD_SERVER):]
            if '..' in rel.split('/'): raise ValueError('unsafe path ' + rel)
            return open(os.path.join(_SRC, rel), 'rb')
        return _orig_urlopen(u, *a, **kw)
    urllib.request.urlopen = _staged_urlopen

B = 'http://192.0.2.46:8099/'
D = os.path.expanduser('~/server/configs/homeassistant/www/hatch/show')
RATE = float(sys.argv[sys.argv.index('--rate') + 1]) * 1e6 if '--rate' in sys.argv else 2e6
if not HTTP: RATE = 1e12   # local disk: no throttle
SAFE = re.compile(r'^[a-z0-9_]+(/[a-z0-9_.-]+)+$')
m = json.loads(urllib.request.urlopen(B + 'show_manifest.json', timeout=30).read())
files = m['files']
keep, ok, fetched, bad, nbytes, t0 = {'show_manifest.json', 'cues.json', 'jokes.json'}, 0, 0, [], 0, time.time()
for f in files:
    p = f['path']
    if not SAFE.match(p) or '..' in p:
        bad.append(p + ' (unsafe path)'); continue
    keep.add(p); dst = os.path.join(D, p)
    if os.path.exists(dst) and hashlib.sha256(open(dst, 'rb').read()).hexdigest() == f['sha256']:
        ok += 1; continue
    with urllib.request.urlopen(B + p, timeout=120) as r:
        chunks = []
        while True:
            c = r.read(65536)
            if not c: break
            chunks.append(c); nbytes += len(c)
            ahead = nbytes / RATE - (time.time() - t0)
            if ahead > 0: time.sleep(ahead)
    data = b''.join(chunks)
    if hashlib.sha256(data).hexdigest() != f['sha256']:
        bad.append(p + ' (sha256 mismatch)'); continue
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    tmp = os.path.join(os.path.dirname(dst), '.' + os.path.basename(dst) + '.tmp')
    open(tmp, 'wb').write(data); os.replace(tmp, dst); ok += 1; fetched += 1
removed = 0
for root, _, names in os.walk(D):
    for n in names:
        rel = os.path.relpath(os.path.join(root, n), D)
        if rel not in keep and not n.startswith('.'):
            os.remove(os.path.join(root, n)); removed += 1
# raw copies for the Hatch Studio portal's library view (re-copied on every sync): the manifest itself and cues.json
for extra in ('show_manifest.json', 'cues.json', 'jokes.json'):
    try:
        raw = urllib.request.urlopen(B + extra, timeout=30).read(); json.loads(raw)   # must be valid JSON
        tmp = os.path.join(D, '.' + extra + '.tmp'); open(tmp, 'wb').write(raw); os.replace(tmp, os.path.join(D, extra))
    except Exception as e:
        bad.append(f'{extra} ({e})')
el = time.time() - t0
print(f'{ok}/{len(files)} verified ({fetched} fetched, {nbytes/1e6:.1f} MB in {el:.0f} s, ~{nbytes/1e6/max(el,1):.1f} MB/s), {removed} stale removed')
for b in bad: print('PROBLEM:', b)
