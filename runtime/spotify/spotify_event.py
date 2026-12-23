#!/usr/bin/env python3
"""librespot --onevent hook: record the player state for the bridge and tell Home Assistant.
librespot runs this once per event with PLAYER_EVENT and event details in the environment."""
import json, os, sys, time, urllib.request
# librespot passes its own stdout to this hook, and with the pipe backend that is the audio: anything printed there
# would land in the PCM stream and misalign it (noise). Send stdout to stderr (librespot's log) before anything else.
try: os.dup2(2, 1); sys.stdout = sys.stderr
except OSError:                                    # no stderr (librespot run by hand with it closed): drop the output (#61)
    os.dup2(os.open(os.devnull, os.O_WRONLY), 1); sys.stdout = open(os.devnull, 'w')
STATE = os.environ.get('SPOTIFY_STATE', '/state')
E = os.environ
ev = E.get('PLAYER_EVENT', '')
if ev in ('preloading', 'preload_next', 'loading', 'sink'):
    raise SystemExit(0)
# seeked and position_correction go to the bridge only (it tracks the play position); no files, no webhook.
info = {'event': ev, 'ts': time.time()}
for k in ('TRACK_ID', 'URI', 'NAME', 'ARTISTS', 'ALBUM', 'DURATION_MS', 'POSITION_MS', 'IS_EXPLICIT', 'VOLUME',
          'CLIENT_NAME', 'USER_NAME', 'ITEM_TYPE', 'SHOW_NAME'):
    if k in E: info[k.lower()] = E[k]
if 'artists' in info: info['artists'] = info['artists'].replace('\n', ', ')
def put(name, obj):
    p = os.path.join(STATE, name)
    with open(p + '.part', 'w') as f: json.dump(obj, f)
    os.replace(p + '.part', p)
try:
    if ev == 'track_changed': put('track.json', info)
    if ev in ('playing', 'paused', 'stopped', 'session_disconnected', 'end_of_track', 'unavailable'): put('player.json', info)
    if ev == 'volume_changed' and E.get('VOLUME', '').isdigit(): put('volume.json', {'volume': int(E['VOLUME']), 'ts': time.time()})
except OSError:
    pass
# The bridge itself (direct mode drives the Hatch from these; it ignores them otherwise).
try:
    req = urllib.request.Request(f"http://127.0.0.1:{E.get('HATCH_STREAM_PORT', '8097')}/event", data=json.dumps(info).encode(),
                                 headers={'Content-Type': 'application/json'}, method='POST')
    urllib.request.urlopen(req, timeout=2).read()
except Exception:
    pass
hook, ha = E.get('HATCH_SPOTIFY_WEBHOOK'), E.get('HATCH_HA_URL', 'http://127.0.0.1:8123').rstrip('/')
if hook and ev in ('playing', 'paused', 'stopped', 'track_changed', 'session_connected', 'session_disconnected',
                   'session_client_changed', 'end_of_track', 'unavailable', 'volume_changed'):
    if ev == 'track_changed':      # the bridge's view, so HA can show it and tell the parent about a muted track
        info['explicit_blocked'] = E.get('HATCH_BLOCK_EXPLICIT', '1') == '1' and E.get('IS_EXPLICIT', '').lower() == 'true'
    try:
        req = urllib.request.Request(f'{ha}/api/webhook/{hook}', data=json.dumps(info).encode(),
                                     headers={'Content-Type': 'application/json'}, method='POST')
        urllib.request.urlopen(req, timeout=3).read()
    except Exception as e:
        print('webhook:', type(e).__name__, flush=True)
