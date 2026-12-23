#!/usr/bin/env python3
"""Mirror the toot sound effects from the SMB staging folder (/path/to/hatch-card/sfx/: toot_*.flac + LICENSES.md;
subfolders are backups and ignored; --from-dir DIR overrides) into HA's www/hatch/sfx/ (atomic, FLAC-checked, stale toot_*
removed), then write the name list into script.hatch_toot (packages/hatch_toot.yaml `toots:`; it picks one at random and
plays sfx/<name>.wav from the SD card, so the card sync must carry the same names) and reload scripts when no HA
song/story/toot runs. The FLACs here are what the Playtime show's toot pool lists. usage: hatch_sfx_sync.py [--from-dir DIR]
(2026-10-10: the laptop's http://…:8099 source is retired; nothing reads it any more.)"""
import json, os, re, shutil, sys, time, urllib.request
SRC = sys.argv[sys.argv.index('--from-dir') + 1] if '--from-dir' in sys.argv else '/path/to/hatch-card/sfx'
D = os.path.expanduser('~/server/configs/homeassistant/www/hatch/sfx')
PKG = os.path.expanduser('~/server/configs/homeassistant/packages/core/hatch_toot.yaml')
T = open(os.path.expanduser('~/.config/ha-token')).read().strip(); H = 'http://localhost:8123/api'
BUSY = ['script.hatch_play_songs', 'script.hatch_play_song', 'script.hatch_bedtime_stories', 'script.hatch_play_next_story',
        'script.hatch_play_story', 'script.hatch_play_item', 'script.hatch_toot']
def ha(path, data=None):
    req = urllib.request.Request(H + path, data=json.dumps(data).encode() if data is not None else None, method='POST' if data is not None else 'GET',
                                 headers={'Authorization': f'Bearer {T}', 'Content-Type': 'application/json'})
    return json.load(urllib.request.urlopen(req, timeout=30))
if not os.path.isdir(SRC): sys.exit(f'no source folder {SRC}')
names = sorted(n for n in os.listdir(SRC) if re.fullmatch(r'toot_[a-z0-9_]+\.flac', n))
if not names: sys.exit(f'no toot_*.flac in {SRC}; nothing changed')
got = []
for n in names:
    data = open(os.path.join(SRC, n), 'rb').read()
    if data[:4] != b'fLaC': print('NOT FLAC, skipped:', n); continue
    tmp = os.path.join(D, '.' + n + '.tmp'); open(tmp, 'wb').write(data); os.replace(tmp, os.path.join(D, n)); got.append(n)
if os.path.exists(os.path.join(SRC, 'LICENSES.md')): shutil.copyfile(os.path.join(SRC, 'LICENSES.md'), os.path.join(D, 'LICENSES.md'))
for f in os.listdir(D):
    if f.startswith('toot_') and f.endswith('.flac') and f not in got: os.remove(os.path.join(D, f)); print('removed stale', f)
stems = [n[:-5] for n in got]
s = open(PKG).read()
s2, k = re.subn(r"(\n\s+toots: )\[[^\]]*\]", lambda m: m.group(1) + "[" + ", ".join(f"'{x}'" for x in stems) + "]", s)
assert k == 1, 'toots: list not found in hatch_toot.yaml'
if s2 == s:
    print(f'{len(got)} toots mirrored; hatch_toot list unchanged, no reload'); sys.exit(0)
open(PKG, 'w').write(s2)
print(f'{len(got)} toots mirrored + LICENSES.md; hatch_toot now picks from: {", ".join(stems)}')
for i in range(240):
    busy = [e for e in BUSY if ha(f'/states/{e}')['state'] == 'on']
    if not busy: break
    if i == 0: print('waiting for', ', '.join(busy))
    time.sleep(30)
ha('/services/script/reload', {}); print('scripts reloaded')
