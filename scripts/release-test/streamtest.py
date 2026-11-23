#!/usr/bin/env python3
"""Direct stream starts with the light dim (H5) and the Story Light (H6), docs/test-runs/led-hwdither-0.1.1-dev.5.md.

  streamtest.py LOGFILE H5 [cap_s]     four direct FLAC starts, Story Light switched off (as rc.8 T6's direct rows)
  streamtest.py LOGFILE H6 [cap_s]     two direct FLAC starts, Story Light on

Plays stories straight from Home Assistant's /local (served by Home Assistant, as in rc.8 T6) at volume 0.05 with the
light at the household level (25 % teal, effect None) and stops each after cap_s (default 75 s). Per start it reports
the Loop Time debug sensor's largest value in the first 60 s (the windows holding the start, which may stall up to
~10 s in; the sensor reports the longest loop of each 30 s window) and any rebuffer, error or warning lines; for H6 also the story_light lines.
Refuses to start while a story or card item plays (a loop sound is fine: it is put back). Puts Sound, volume, Story
Light and the light (also its remembered level and colour when off) back as found over a fresh connection, after a
failure, Ctrl-C, SIGTERM or SIGHUP too, and reads them back ("restore OK" / "RESTORE MISMATCH").
Reads the key from secrets.yaml and never prints it. HATCH_HOST overrides the address."""
import asyncio, os, re, signal, sys, time
from aioesphomeapi import APIClient, LogLevel, MediaPlayerCommand

REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
KEY = re.search(r'^api_encryption_key:\s*"?([^"\n]+)"?', open(f'{REPO}/secrets.yaml').read(), re.M).group(1)
HOST = os.environ.get('HATCH_HOST', '192.168.1.4')
LOG = open(sys.argv[1], 'a')
ROW = sys.argv[2]
CAP = float(sys.argv[3]) if len(sys.argv) > 3 else 75.0
TEST_VOL = 0.05
BASE = 'http://192.168.1.41:8123/local/hatch/stories/'
ITEMS = {'H5': ['jacobs-english/018_the_story_of_the_three_bears', 'jacobs-english/006_mr_vinegar',
                'grimm-hunt/058_the_dog_and_the_sparrow', 'grimm-hunt/001_the_frog_king_or_iron_henry'],
         'H6': ['jacobs-english/006_mr_vinegar', 'grimm-hunt/058_the_dog_and_the_sparrow']}[ROW]
DIM = dict(state=True, brightness=0.2509804, color_mode=35, rgb=(0.2235294, 1.0, 0.6666667), color_brightness=1.0,
           effect='None', transition_length=0)
WANT = ('Now Playing', 'Sound', 'Story Light', 'Loop Time', 'Uptime', 'Reset Reason')

state, names, key, logs, loops = {}, {}, {}, [], []
ev = asyncio.Event()


def log(*a):
    s = time.strftime('%H:%M:%S') + ' ' + ' '.join(str(x) for x in a)
    print(s, flush=True); LOG.write(s + '\n'); LOG.flush()


def on_state(st):
    n = names.get(st.key)
    if n is None: return
    t = type(st).__name__
    if t == 'MediaPlayerEntityState': v = (str(st.state).split('.')[-1], round(st.volume, 2))
    elif t == 'LightState': v = (st.state, round(st.brightness, 3), st.effect)
    else: v = getattr(st, 'state', None)
    if n == 'Loop Time': loops.append((time.monotonic(), v)); return
    if state.get(n) != v:
        if n not in ('Uptime',): log(f'   {n} = {v!r}')
        state[n] = v; ev.set()
    if n == 'Light': state['LightRaw'] = st


def on_log(m):
    line = re.sub(r'\x1b\[[0-9;]*m', '', m.message.decode('utf-8', 'replace') if isinstance(m.message, bytes) else m.message)
    logs.append((time.monotonic(), line))
    if re.search(r'story_light|rebuffer|resumed|stall|\[[EW]\]', line): log('   log', line)


async def wait_for(name, pred, timeout):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if name in state and pred(state[name]): return True
        ev.clear()
        try: await asyncio.wait_for(ev.wait(), timeout=max(0.05, end - time.monotonic()))
        except asyncio.TimeoutError: pass
    return name in state and pred(state[name])


def light_kw(Ls):
    """The saved light as a light_command: off lights keep their remembered level and colour too."""
    kw = dict(state=bool(Ls['state']), brightness=Ls['brightness'], color_mode=Ls['mode'], transition_length=0)
    if Ls['mode'] & 0x20: kw.update(rgb=tuple(Ls['rgb']), color_brightness=Ls['color_brightness'])
    else: kw['white'] = Ls['white']
    if Ls['state']: kw['effect'] = Ls['effect'] or 'None'
    return kw


async def restore(saved):
    """Put the saved state back over a new connection (the test's may be gone), each step on its own, then read back."""
    for _ in range(20):
        try:
            c = APIClient(HOST, 6053, None, noise_psk=KEY); await c.connect(login=True); break
        except Exception as e:
            log(f'restore: no connection ({e!r}); retrying'); await asyncio.sleep(3)
    else:
        log(f'RESTORE FAILED: no connection; put back by hand: {saved}'); return False
    st, k = {}, {}
    try:
        ents, _ = await c.list_entities_services()
        for e in ents:
            t = type(e).__name__
            k['Media' if t == 'MediaPlayerInfo' else 'Light' if t == 'LightInfo' else e.name] = e.key
        rev = {v: n for n, v in k.items()}
        c.subscribe_states(lambda x: st.__setitem__(rev.get(x.key), x)); await asyncio.sleep(1.5)
        steps = [('stop', lambda: c.media_player_command(k['Media'], command=MediaPlayerCommand.STOP)),
                 ('story', lambda: c.switch_command(k['Story Light'], saved['story'])),
                 ('light', lambda: c.light_command(k['Light'], **light_kw(saved['light']))),
                 ('volume', lambda: c.media_player_command(k['Media'], volume=saved['volume'])),
                 ('sound', lambda: c.select_command(k['Sound'], saved['sound']))]
        for name, fn in steps:
            try: fn(); await asyncio.sleep(1)
            except Exception as e: log(f'restore {name} failed: {e!r}')
        await asyncio.sleep(3)
        L, M, want = st['Light'], st['Media'], saved['light']
        got = dict(sound=st['Sound'].state, volume=round(M.volume, 2), story=st['Story Light'].state, light_state=L.state,
                   brightness=round(L.brightness, 3), rgb=tuple(round(x, 2) for x in (L.red, L.green, L.blue)),
                   mode=int(L.color_mode))
        exp = dict(sound=saved['sound'], volume=round(saved['volume'], 2), story=saved['story'], light_state=want['state'],
                   brightness=round(want['brightness'], 3), rgb=tuple(round(x, 2) for x in want['rgb']), mode=want['mode'])
        bad = {n: (got[n], exp[n]) for n in exp if got[n] != exp[n]}
        log(('restore OK: ' if not bad else f'RESTORE MISMATCH {bad}: ') + str(got))
        return not bad
    except Exception as e:
        log(f'RESTORE FAILED ({e!r}); put back by hand: {saved}'); return False
    finally:
        await c.disconnect()


async def main():
    task = asyncio.current_task(); loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGHUP): loop.add_signal_handler(sig, task.cancel)   # runs the finally below
    c = APIClient(HOST, 6053, None, noise_psk=KEY); await c.connect(login=True)
    info = await c.device_info()
    ents, _ = await c.list_entities_services()
    for e in ents:
        t = type(e).__name__
        n = 'Media' if t == 'MediaPlayerInfo' else 'Light' if t == 'LightInfo' else e.name
        if n in WANT or n in ('Media', 'Light'): key[n] = e.key; names[e.key] = n
    c.subscribe_states(on_state)
    c.subscribe_logs(on_log, log_level=LogLevel.LOG_LEVEL_INFO)
    for n in ('Media', 'Sound', 'Story Light', 'Light', 'Now Playing'): await wait_for(n, lambda v: True, 5)
    L = state['LightRaw']
    saved = dict(sound=state['Sound'], volume=state['Media'][1], story=state['Story Light'],
                 light=dict(state=L.state, brightness=L.brightness, rgb=(L.red, L.green, L.blue), white=L.white,
                            color_brightness=L.color_brightness, mode=int(L.color_mode), effect=L.effect))
    log(f'{ROW} on {info.project_version}; saved {saved}')
    if str(state['Now Playing']).startswith(('stream', 'card')):
        await c.disconnect(); raise SystemExit(f'something is playing ({state["Now Playing"]}): not starting')
    results = []
    try:
        c.select_command(key['Sound'], 'Off'); await wait_for('Now Playing', lambda v: v == 'idle', 8)
        c.media_player_command(key['Media'], volume=TEST_VOL)
        await wait_for('Media', lambda v: v[1] == TEST_VOL, 5)
        c.light_command(key['Light'], **DIM); await asyncio.sleep(2)
        c.switch_command(key['Story Light'], ROW == 'H6'); await wait_for('Story Light', lambda v: v == (ROW == 'H6'), 5)
        await asyncio.sleep(35)                                           # one quiet Loop Time window before the first start
        for item in ITEMS:
            url = BASE + item + '.flac'
            t0 = time.monotonic(); log(f'start {item} (cap {CAP:.0f} s)')
            c.media_player_command(key['Media'], media_url=url)
            ok = await wait_for('Now Playing', lambda v: str(v).startswith('stream'), 10)
            t_play = time.monotonic() - t0
            await wait_for('Now Playing', lambda v: not str(v).startswith('stream'), CAP)
            ran = time.monotonic() - t0
            if str(state.get('Now Playing')).startswith('stream'):
                c.media_player_command(key['Media'], command=MediaPlayerCommand.STOP)
                await wait_for('Now Playing', lambda v: v == 'idle', 10)
            await asyncio.sleep(max(0, 61 - (time.monotonic() - t0)))   # the Loop Time windows holding the start
            first = [v for t, v in loops if t0 <= t <= t0 + 61 and v is not None]
            stall = max(first) if first else None
            bad = [l for t, l in logs if t >= t0 and re.search(r'rebuffer|\[E\]|frames skipped', l)]
            story = [l for t, l in logs if t >= t0 and 'story_light' in l]
            note = (f'{item}: playing after {t_play:.1f} s, ran {ran:.1f} s, start-window loop max '
                    f'{stall if stall is None else round(stall)} ms, {len(bad)} rebuffer/error lines'
                    + (f', story_light: {[re.sub(r".*story_light[^:]*: ", "", s) for s in story]}' if ROW == 'H6' else ''))
            results.append((ok and stall is not None and stall <= 1000 and not bad
                            and (ROW != 'H6' or any('following the voice' in s for s in story)), stall, note))
            log('  ', note)
            await asyncio.sleep(20)
    finally:
        try: await c.disconnect()
        except Exception: pass
        await restore(saved)
    worst = max((s for _, s, _ in results if s is not None), default=None)
    ok = all(r[0] for r in results) and len(results) == len(ITEMS)
    log(f'RESULT {ROW}: {"PASS" if ok else "FAIL"}; start-window loop max {worst} ms over {len(results)} starts')


asyncio.run(main())
