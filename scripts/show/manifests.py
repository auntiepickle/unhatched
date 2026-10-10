#!/usr/bin/env python3
"""Rebuild show_manifest.json and card_manifest.json (path, bytes, sha256) from what is on disk in extracted/sounds.
HA's "sync show" / "sync card" copy and verify against these, so run this AFTER build.py / card_export.py and push
the manifests last. Every entry is hashed from the file as it is now, card/index.txt included (10-09: a hand edit
left index.txt's old hash in card_manifest, so HA's sync kept a stale index).
  scripts/show/manifests.py [--check]     --check: only report what would change"""
import glob, hashlib, json, os, sys
SND = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'extracted', 'sounds')
SHOW_GLOBS = ['jokes/call/*.flac', 'jokes/duet/*.flac', 'jokes/qa/*.flac', 'learn/*.flac', 'learn/index.json', 'tags/*.flac',
              'dubs/*.flac', 'dubs/*.mp3', 'tts/silly_*.flac', 'tts/little_poo.flac', 'scenes/*.flac']   # themes/ and sfx/ have their own sync

def entry(rel):
    h = hashlib.sha256()
    with open(os.path.join(SND, rel), 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''): h.update(b)
    return {'path': rel, 'bytes': os.path.getsize(os.path.join(SND, rel)), 'sha256': h.hexdigest()}

def show_paths():
    return sorted({os.path.relpath(p, SND) for g in SHOW_GLOBS for p in glob.glob(os.path.join(SND, g))})

def card_paths():
    rels = [l.split('\t')[0] for l in open(os.path.join(SND, 'card', 'index.txt')) if l.strip()]
    return ['card/' + r for r in rels] + ['card/index.txt']    # the index itself, hashed as written

def write(name, paths, check):
    old = json.load(open(os.path.join(SND, name)))
    new = dict(old, files=[entry(p) for p in paths])
    before = {f['path']: f for f in old['files']}; after = {f['path']: f for f in new['files']}
    changed = [p for p in after if before.get(p) != after[p]]; gone = [p for p in before if p not in after]
    print(f'{name}: {len(after)} files, {len(changed)} new/changed, {len(gone)} removed' +
          (': ' + ', '.join((changed + gone)[:8]) + (' ...' if len(changed + gone) > 8 else '') if changed or gone else ''))
    if not check and (changed or gone):
        tmp = os.path.join(SND, name + '.part')
        with open(tmp, 'w') as f: json.dump(new, f, indent=1)
        os.replace(tmp, os.path.join(SND, name))

if __name__ == '__main__':
    check = '--check' in sys.argv
    write('show_manifest.json', show_paths(), check)
    write('card_manifest.json', card_paths(), check)
