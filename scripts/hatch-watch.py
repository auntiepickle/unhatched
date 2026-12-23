#!/usr/bin/env python3
"""Print timestamped state changes from the Hatch (ESPHome native API) for N seconds.
Usage: hatch-watch.py [seconds=120]   (reads the noise key from secrets.yaml, never prints it)"""
import asyncio, re, sys, os, time
from aioesphomeapi import APIClient
HOST = os.environ.get('HATCH_HOST', '192.168.1.4'); DUR = float(sys.argv[1]) if len(sys.argv) > 1 else 120
key = re.search(r'^api_encryption_key:\s*"?([^"\n]+)"?', open(os.path.join(os.path.dirname(__file__), '..', 'secrets.yaml')).read(), re.M).group(1)
async def main():
    c = APIClient(HOST, 6053, None, noise_psk=key); await c.connect(login=True)
    ents, _ = await c.list_entities_services(); names = {e.key: (type(e).__name__.replace('Info', ''), e.name) for e in ents}
    print("entities:", ', '.join(n for _, n in names.values()), flush=True)
    last = {}
    def cb(st):
        kind, name = names.get(st.key, ('?', str(st.key)))
        v = getattr(st, 'state', None)
        if kind != 'BinarySensor' or last.get(st.key) == v: return
        first = st.key not in last; last[st.key] = v
        print(f"{time.strftime('%H:%M:%S')} {name:<16} {'PRESSED' if v else 'released'}{'  (initial)' if first else ''}", flush=True)
    c.subscribe_states(cb); await asyncio.sleep(DUR); await c.disconnect()
asyncio.run(main())
