#!/usr/bin/env python3
"""Mirror the Hatch SD-card library (WAV copies of all Playtime audio + stories; the card player only plays WAV) into HA's
www/hatch/card/<path below card/>, served at /local/hatch/card/... for the Hatch to copy onto its card while idle.

Source (2026-10-05, the parent: "we dont want the laptop streaming stuff by default"): the SMB staging folder on the HA host,
/path/to/hatch-card (share //nas/share/hatch-card), laid out like the workstation's old :8099:
  card_manifest.json   files[] = {path: "card/...", bytes, sha256}
  card/...             the files
--http uses the workstation's old HTTP server (http://192.0.2.46:8099/, throttled ~2 MB/s, --rate MBps) instead.

Skips files whose sha256 already matches, verifies every copy, writes atomically. Files no longer in the manifest are
removed ONLY when every manifest entry is present and verified (a half-pushed staging folder never deletes anything).
usage: hatch_card_sync.py [--from-dir DIR | --http [--rate MBps]]"""
import hashlib, json, os, re, shutil, sys, time, urllib.request
D = os.path.expanduser('~/server/configs/homeassistant/www/hatch/card')
HTTP = '--http' in sys.argv
SRC = sys.argv[sys.argv.index('--from-dir') + 1] if '--from-dir' in sys.argv else '/path/to/hatch-card'
B = 'http://192.0.2.46:8099/'
RATE = float(sys.argv[sys.argv.index('--rate') + 1]) * 1e6 if '--rate' in sys.argv else 2e6
SAFE = re.compile(r'^card(/[a-z0-9_.-]+)+$')

def sha_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for c in iter(lambda: fh.read(1 << 20), b''): h.update(c)
    return h.hexdigest()

if HTTP:
    m = json.loads(urllib.request.urlopen(B + 'card_manifest.json', timeout=30).read())
else:
    m = json.load(open(os.path.join(SRC, 'card_manifest.json')))
files = m['files']
keep, ok, fetched, bad, nbytes, t0 = {'card_manifest.json'}, 0, 0, [], 0, time.time()
for f in files:
    p = f['path']
    if not SAFE.match(p) or '..' in p:
        bad.append(p + ' (unsafe path)'); continue
    rel = p[len('card/'):]; keep.add(rel); dst = os.path.join(D, rel)
    if os.path.exists(dst) and os.path.getsize(dst) == f.get('bytes', os.path.getsize(dst)) and sha_file(dst) == f['sha256']:
        ok += 1; continue
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    tmp = os.path.join(os.path.dirname(dst), '.' + os.path.basename(dst) + '.tmp')
    if HTTP:
        with urllib.request.urlopen(B + p, timeout=120) as r, open(tmp, 'wb') as out:
            while True:
                c = r.read(65536)
                if not c: break
                out.write(c); nbytes += len(c)
                ahead = nbytes / RATE - (time.time() - t0)
                if ahead > 0: time.sleep(ahead)
    else:
        src = os.path.join(SRC, p)
        if not os.path.isfile(src):
            bad.append(p + ' (missing in staging)'); continue
        shutil.copyfile(src, tmp); nbytes += os.path.getsize(tmp)
    if sha_file(tmp) != f['sha256']:
        os.remove(tmp); bad.append(p + ' (sha256 mismatch)'); continue
    os.chmod(tmp, 0o644); os.replace(tmp, dst); ok += 1; fetched += 1
removed = 0
if not bad and ok == len(files):
    for root, _, names in os.walk(D):
        for n in names:
            rel = os.path.relpath(os.path.join(root, n), D)
            if rel not in keep and not n.startswith('.'):
                os.remove(os.path.join(root, n)); removed += 1
    json.dump(m, open(os.path.join(D, 'card_manifest.json'), 'w'), indent=1)
el = time.time() - t0
print(f'{ok}/{len(files)} verified ({fetched} copied, {nbytes/1e6:.1f} MB in {el:.0f} s, ~{nbytes/1e6/max(el,1):.1f} MB/s), '
      f'{removed} stale removed{"" if not bad else " (stale removal SKIPPED: problems below)"} [source: {"the workstation http" if HTTP else SRC}]')
for b in bad[:20]: print('PROBLEM:', b)
if len(bad) > 20: print(f'... and {len(bad) - 20} more problems')
