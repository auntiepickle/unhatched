#!/usr/bin/env python3
"""Read-only monitor of the Hatch over the ESPHome native API: logs state changes, warnings/errors, reboots and
reconnects, one line per event, to stdout. Reads the API key from secrets.yaml (never prints it).
Run it as a user service (see docs/development.md); HATCH_HOST overrides the address. It may be a comma-separated
list (e.g. the LAN address, then the address a VPN maps it to): the first one that completes the encrypted
handshake is used, so a different device at the same address elsewhere is never mistaken for the Hatch."""
import asyncio, os, re, time
from aioesphomeapi import APIClient
HOSTS = [h.strip() for h in os.environ.get('HATCH_HOST', '192.168.1.4').split(',') if h.strip()]
key = re.search(r'^api_encryption_key:\s*"?([^"\n]+)"?', open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'secrets.yaml')).read(), re.M).group(1)
def p(*a): print(time.strftime('%F %T'), *a, flush=True)
UP = [None, 0.0]                                    # last uptime reading, wall time
RR = [None]                                         # last Reset Reason, kept across reconnects
WATCH = ('Card Sync Status', 'SD Sound Playing', 'Sound', 'Reset Reason', 'Card Play', 'Card Ack', 'Now Playing', 'Display')
async def connect_any():
    err = None
    for h in HOSTS:
        c = APIClient(h, 6053, None, noise_psk=key)
        try: await asyncio.wait_for(c.connect(login=True), 15); return c, h
        except Exception as e:
            err = e
            try: await c.disconnect()
            except Exception: pass
    raise err
async def once():
    c, h = await connect_any(); p('connected' + (' via ' + h if len(HOSTS) > 1 else ''))
    ents, _ = await c.list_entities_services(); names = {e.key: e.name for e in ents}; last = {}
    def on(s):
        n = names.get(s.key, '?'); v = getattr(s, 'state', None)
        if 'MediaPlayer' in type(s).__name__: v = (s.state.name, round(getattr(s, 'volume', 0) or 0, 2)); n = 'media'
        elif n == 'Uptime':                          # compare across reconnects too (a power-up drops the API)
            now = time.time()
            # A reboot shows as uptime going backwards, or as less uptime than the time since the last reading. (Until
            # 11-14 this compared against the last reading plus wall time, and a stale reading delivered after the
            # laptop woke up looked like a reboot: false flags on 11-07, 11-10 and 11-14, uptime proving no reboot.)
            if UP[0] is not None and (v + 5 < UP[0] or v + 120 < now - UP[1]): p('REBOOTED / POWERED UP (uptime %.0f s)' % v)
            UP[0], UP[1] = v, now; return
        elif n == 'Loop Time':
            if v and v > 200: p('loop stall', v, 'ms')
            return
        elif n == 'Reset Reason':                    # re-sent on every reconnect: only a change means a new boot reason
            if v != RR[0]: p(n, '=', v); RR[0] = v
            return
        elif n not in WATCH: return
        if last.get(n) != v: p(n, '=', v); last[n] = v
    c.subscribe_states(on)
    def lg(m):
        t = re.sub(r'\x1b\[[0-9;]*m', '', m.message.decode(errors='ignore'))
        if t.startswith(('[W]', '[E]')) or 'hatch_card' in t or 'hatch_sd' in t or 'media_player.pipeline' in t or 'story_light' in t: p('log', t[:220])
    c.subscribe_logs(lg, log_level=4)
    while c._connection and c._connection.is_connected: await asyncio.sleep(2)
    raise ConnectionError('dropped')
async def main():
    while True:
        try: await once()
        except Exception as e: p('disconnected:', repr(e)[:120]); await asyncio.sleep(5)
asyncio.run(main())
