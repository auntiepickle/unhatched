#!/usr/bin/env python3
"""Write /config/www/hatch/room_theme_state.json for the light conductor on the workstation (served at
/local/hatch/room_theme_state.json, LAN). usage: state_write.py <base64 JSON object>. Atomic; only known keys."""
import base64, json, os, sys, tempfile, time
KEYS = {'room_theme', 'allowed', 'conductor', 'sleep_mode', 'galaxy_power', 'bathroom_flood_on', 'go'}
OUT = '/config/www/hatch/room_theme_state.json'
try:
    d = json.loads(base64.b64decode(sys.argv[1]).decode())
    assert isinstance(d, dict)
except Exception as e:
    sys.exit(f'bad input: {e}')
out = {k: bool(d[k]) for k in KEYS if k in d}
out['updated'] = time.strftime('%Y-%m-%dT%H:%M:%S%z')
out['updated_ts'] = round(time.time(), 1)
fd, tmp = tempfile.mkstemp(dir=os.path.dirname(OUT), prefix='.rts')
with os.fdopen(fd, 'w') as f:
    json.dump(out, f)
os.chmod(tmp, 0o644)
os.replace(tmp, OUT)
print(json.dumps(out))
