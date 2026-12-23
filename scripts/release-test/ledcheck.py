#!/usr/bin/env python3
"""LED check (#55) on the test build hatch-rest.ledcheck.yaml: does the light really get 1/16-step duty?

  ledcheck.py [logfile]

Sets the light to warm white at a sweep of low brightnesses (no transition, no effect), presses "LED Check" at
each, and compares the measured PWM high times (MCPWM capture, one tick = one duty step) with the duty register:
with n + k/16 in the register, k of every 16 periods should be one tick longer. Visible: the light goes dim white
for about 15 s; no sound. Puts the light back as found afterwards (also after a failure or Ctrl-C).
Reads the key from secrets.yaml and never prints it. HATCH_HOST overrides the address."""
import asyncio, os, re, sys, time
from aioesphomeapi import APIClient, LogLevel

REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
KEY = re.search(r'^api_encryption_key:\s*"?([^"\n]+)"?', open(f'{REPO}/secrets.yaml').read(), re.M).group(1)
HOST = os.environ.get('HATCH_HOST', '192.168.1.4')
LOG = open(sys.argv[1] if len(sys.argv) > 1 else '/dev/stdout', 'a')
LEVELS = [0.01, 0.03, 0.05, 0.06, 0.07, 0.08, 0.09, 0.10, 0.12, 0.14, 0.17, 0.20]
WHITE, RGB = 7, 35                                   # ESPHome ColorMode: ON_OFF|BRIGHTNESS|WHITE, ON_OFF|BRIGHTNESS|RGB


def log(*a):
    s = time.strftime('%H:%M:%S') + ' ' + ' '.join(str(x) for x in a)
    print(s, flush=True); LOG.write(s + '\n'); LOG.flush()


async def main():
    c = APIClient(HOST, 6053, None, noise_psk=KEY); await c.connect(login=True)
    info = await c.device_info()
    if not info.project_version.endswith('-ledcheck'): raise SystemExit(f'not the ledcheck build: {info.project_version}')
    ents, _ = await c.list_entities_services()
    keys = {('Light' if type(e).__name__ == 'LightInfo' else e.name): e.key for e in ents}
    st, lines = {}, []
    c.subscribe_states(lambda s: st.__setitem__(s.key, s))
    c.subscribe_logs(lambda m: lines.append(re.sub(r'\x1b\[[0-9;]*m', '', m.message.decode('utf-8', 'replace'))),
                     log_level=LogLevel.LOG_LEVEL_INFO)
    await asyncio.sleep(2)
    L = st[keys['Light']]
    saved = dict(state=L.state, brightness=L.brightness, rgb=(L.red, L.green, L.blue), white=L.white, effect=L.effect,
                 mode=int(L.color_mode))
    log(f'{info.project_version}; light was {saved}')
    results = []
    try:
        for b in LEVELS:
            c.light_command(keys['Light'], state=True, brightness=b, white=1.0, color_mode=WHITE, effect='None',
                            transition_length=0)
            await asyncio.sleep(0.8)
            n0 = len(lines)
            c.button_command(keys['LED Check'])
            for _ in range(40):
                await asyncio.sleep(0.1)
                got = [l for l in lines[n0:] if 'ledcheck' in l]
                if len(got) >= 2: break
            got = [l for l in lines[n0:] if 'ledcheck' in l]
            for l in got: log(f'   b={b:.2f}', l[l.index('ch3'):] if 'ch3' in l else l)
            m = re.search(r'reg \d+ = (\d+) \+ (\d+)/16 steps.*?(\d+) periods: (\d+) ticks x(\d+), (\d+) x(\d+), (\d+) x(\d+), wider (\d+)',
                          ' '.join(got))
            if not m: results.append((b, None, 'no measurement')); continue
            n, k, periods, lo, c0, _, c1, _, c2, wider = map(int, m.groups())
            want = k * periods / 16
            # enough periods to see the 16-period cycle, the short periods exactly n steps wide, k/16 of them one longer
            ok = periods >= 64 and lo == n and wider == 0 and c2 == 0 and abs(c1 - want) <= 1.5 and (k > 0 or c1 == 0)
            results.append((b, f'{n}+{k}/16', f'{c1}/{periods} long (want {want:.1f}), lo {lo}, {"OK" if ok else "MISMATCH"}'))
    finally:
        l = saved
        if not l['state']:                         # off, but with the remembered level and colour put back too
            c.light_command(keys['Light'], state=False, brightness=l['brightness'], color_mode=l['mode'], transition_length=0,
                            **({'rgb': l['rgb'], 'color_brightness': 1.0} if l['mode'] & 0x20 else {'white': l['white']}))
        elif l['mode'] & 0x20: c.light_command(keys['Light'], state=True, brightness=l['brightness'], rgb=l['rgb'],
                                               color_brightness=1.0, effect=l['effect'] or 'None', transition_length=0.5,
                                               color_mode=l['mode'])
        else: c.light_command(keys['Light'], state=True, brightness=l['brightness'], white=1.0, effect=l['effect'] or 'None',
                              transition_length=0.5, color_mode=l['mode'])
        await asyncio.sleep(1.5)
        L = st[keys['Light']]
        log(f'light restored: state={L.state} brightness={L.brightness:.3f} rgb=({L.red:.2f},{L.green:.2f},{L.blue:.2f}) '
            f'white={L.white:.2f} mode={int(L.color_mode)} effect={L.effect}')
        await c.disconnect()
    for r in results: log('RESULT', *r)
    bad = [r for r in results if r[1] is None or 'MISMATCH' in r[2]]
    log('LED CHECK', 'PASS' if not bad else f'FAIL ({len(bad)} of {len(results)})')

asyncio.run(main())
