#!/usr/bin/env python3
"""Read-only snapshot of the Hatch over the ESPHome native API (nothing is changed on the device).
  hatch-status.py            firmware build time + the playback, light, display and health states
  hatch-status.py --idle     prints IDLE, or BUSY <why> (card playing, stream, unreachable); exit 1 when busy
  hatch-status.py --logs N   stream the device log for N seconds
  hatch-status.py --echo     Echo round trip: how long until a state written to the Echo entity comes back
Reads the API key from secrets.yaml (never prints it). HATCH_HOST overrides the address; a comma-separated list is tried in order (the first that completes the
encrypted handshake wins)."""
import asyncio, os, re, sys, time
from aioesphomeapi import APIClient, MediaPlayerState
HOSTS = [h.strip() for h in os.environ.get('HATCH_HOST', '192.168.1.4').split(',') if h.strip()]
KEY = re.search(r'^api_encryption_key:\s*"?([^"\n]+)"?', open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'secrets.yaml')).read(), re.M).group(1)
SHOW = ('Sound', 'SD Sound Playing', 'Card Play', 'Card Ack', 'Now Playing', 'Echo', 'Display', 'Clock Display', 'Amp Enable',
        'Uptime', 'Reset Reason', 'WiFi Signal', 'Loop Time', 'Heap Free', 'PSRAM Free', 'Card Sync Status')
async def main():
    a = sys.argv[1:]
    c = err = None
    for h in HOSTS:
        c = APIClient(h, 6053, None, noise_psk=KEY)
        try: await asyncio.wait_for(c.connect(login=True), 20); err = None; break
        except Exception as e:
            err = e
            try: await c.disconnect()
            except Exception: pass
    if err is not None:
        print('BUSY unreachable %s' % type(err).__name__ if '--idle' in a else 'unreachable: %r' % err); sys.exit(1)
    try:
        ents, _ = await c.list_entities_services(); E = {e.name: e for e in ents}; st = {}
        mp = next((e for e in ents if type(e).__name__ == 'MediaPlayerInfo'), None)
        c.subscribe_states(lambda s: st.__setitem__(s.key, s))
        if '--logs' in a:
            c.subscribe_logs(lambda m: print(time.strftime('%T'), re.sub(r'\x1b\[[0-9;]*m', '', m.message.decode(errors='ignore'))[:200], flush=True), log_level=4)
            await asyncio.sleep(float(a[a.index('--logs') + 1]) if len(a) > a.index('--logs') + 1 else 20); return
        await asyncio.sleep(3)
        g = lambda n: getattr(st.get(E[n].key), 'state', None) if n in E else None
        m = st.get(mp.key) if mp else None
        if '--idle' in a:
            if g('SD Sound Playing'): print('BUSY card sound=%s now=%s' % (g('Sound'), g('Now Playing'))); sys.exit(1)
            if m is not None and m.state != MediaPlayerState.IDLE: print('BUSY media=%s' % m.state.name); sys.exit(1)
            if m is None and g('SD Sound Playing') is None: print('BUSY no-state'); sys.exit(1)
            print('IDLE'); return
        if '--echo' in a and 'Echo' in E:
            tag = 'ping:%d' % (int(time.time()) % 100000); t0 = time.time(); c.text_command(E['Echo'].key, tag)
            while time.time() - t0 < 5 and g('Echo') != tag: await asyncio.sleep(0.02)
            print('echo', 'back in %.0f ms' % ((time.time() - t0) * 1000) if g('Echo') == tag else 'NOT back in 5 s'); return
        d = await c.device_info(); print('firmware built', d.compilation_time, '| esphome', d.esphome_version)
        if m is not None: print('media', m.state.name, '| volume %.2f' % m.volume, '| muted', m.muted)
        L = st.get(E['Light'].key) if 'Light' in E else None
        if L is not None: print('light', 'on' if L.state else 'off', 'bri %.2f rgb (%.2f,%.2f,%.2f) white %.2f effect %r' % (L.brightness, L.red, L.green, L.blue, L.white, L.effect))
        for n in SHOW:
            if n in E and st.get(E[n].key) is not None: print(n, '=', g(n))
    finally:
        try: await c.disconnect()
        except Exception: pass
asyncio.run(main())
