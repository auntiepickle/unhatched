#!/usr/bin/env python3
"""Direct stream starts with the light dim (H5) and the Story Light (H6), docs/test-runs/led-hwdither-0.1.1-dev.5.md.

  streamtest.py LOGFILE H5 [cap_s]     four direct FLAC starts, Story Light switched off (as rc.8 T6's direct rows)
  streamtest.py LOGFILE H6 [cap_s]     two direct FLAC starts, Story Light on
  streamtest.py LOGFILE AB [cap_s]     #56 A/B, test build hatch-rest.streamtest.yaml: eight direct FLAC starts, the
                                       reader alternately on core 0 (0.1.1) and where ESPHome puts it; reports the
                                       Loop Time and the build's "Main loop held" lines per placement
  streamtest.py LOGFILE D1             #60, test build: a long direct FLAC story, its connection cut at 40 s; it must
                                       come back (Range) and play to its full length
  streamtest.py LOGFILE D2             #60, test build: the same with cuts at 3 (while the buffer first fills), 40,
                                       50 (within 30 s of a comeback) and 120 s
  streamtest.py LOGFILE D3             #60, test build: the Spotify bridge's live MP3 (silence when idle), cut at 40 s;
                                       it must come back live; stopped at 80 s
  streamtest.py LOGFILE F1             a long direct FLAC story played to its normal end (any build)
  streamtest.py LOGFILE L1             an hour of the bridge's live MP3 with the light dim, no cut (any build);
                                       reconnects to the Hatch as D4 does
  streamtest.py LOGFILE D4             #60, any build: a long direct FLAC story played to its end while Home Assistant
                                       drops the Hatch's Wi-Fi (by hand); reconnects to the Hatch as needed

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
# Home Assistant's address: HATCH_HA_URL, else secrets.yaml's ha_url (as the firmware build). The Spotify bridge runs
# on the same host, port 8097, unless HATCH_BRIDGE_URL says otherwise.
HA_URL = os.environ.get('HATCH_HA_URL') or re.search(r'^ha_url:\s*"?([^"\n]+)"?', open(f'{REPO}/secrets.yaml').read(), re.M).group(1)
HA_URL = HA_URL.rstrip('/')
BASE = HA_URL + '/local/hatch/stories/'
H5 = ['jacobs-english/018_the_story_of_the_three_bears', 'jacobs-english/006_mr_vinegar',
      'grimm-hunt/058_the_dog_and_the_sparrow', 'grimm-hunt/001_the_frog_king_or_iron_henry']
LONG = ('jacobs-english/006_mr_vinegar', 484.3)            # rc.8 T6: played 485.8 s
BRIDGE = os.environ.get('HATCH_BRIDGE_URL') or re.sub(r':\d+$', '', HA_URL) + ':8097/spotify.mp3'
ITEMS = {'H5': H5, 'H6': ['jacobs-english/006_mr_vinegar', 'grimm-hunt/058_the_dog_and_the_sparrow'],
         'AB': H5 + H5}.get(ROW, [])
DIM = dict(state=True, brightness=0.2509804, color_mode=35, rgb=(0.2235294, 1.0, 0.6666667), color_brightness=1.0,
           effect='None', transition_length=0)
WANT = ('Now Playing', 'Sound', 'Story Light', 'Loop Time', 'Uptime', 'Reset Reason', 'Reader On Core 0',
        'Test Cut Stream', 'Stream Comebacks', 'Loop Holds')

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
    if re.search(r'story_light|rebuffer|resumed|stall|[Ss]tream back|\[[EW]\]', line): log('   log', line)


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
        if 'Reader On Core 0' in k:                                       # test build: back to the 0.1.1 placement
            steps.append(('reader', lambda: c.switch_command(k['Reader On Core 0'], True)))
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


async def drop_row(c):
    """D1-D3 (test build): cut the stream's connection on purpose and check that it comes back (#60)."""
    if ROW == 'D3':
        url, length, cuts, cap = BRIDGE, None, [40], 80
    else:
        url, length = BASE + LONG[0] + '.flac', LONG[1]
        cuts, cap = ([40] if ROW == 'D1' else [3, 40, 50, 120]), LONG[1] + 90
    if 'Test Cut Stream' not in key:
        raise SystemExit('no "Test Cut Stream" button: flash the test build (hatch-rest.streamtest.yaml)')
    await wait_for('Stream Comebacks', lambda v: True, 5)
    before = state.get('Stream Comebacks') or 0
    t0 = time.monotonic(); log(f'start {url} (cuts at {cuts} s, cap {cap:.0f} s)')
    c.media_player_command(key['Media'], media_url=url)
    ok = await wait_for('Now Playing', lambda v: str(v).startswith('stream'), 10)
    ended_early = False
    for at in cuts:
        while time.monotonic() - t0 < at and not ended_early:
            ended_early = not str(state.get('Now Playing')).startswith('stream')
            await asyncio.sleep(0.5)
        if ended_early: break
        log(f'   cut at {time.monotonic() - t0:.1f} s'); c.button_command(key['Test Cut Stream'])
    if not ended_early:
        await wait_for('Now Playing', lambda v: not str(v).startswith('stream'), max(1, cap - (time.monotonic() - t0)))
    ran = time.monotonic() - t0
    still = str(state.get('Now Playing')).startswith('stream')
    if still:
        c.media_player_command(key['Media'], command=MediaPlayerCommand.STOP)
        await wait_for('Now Playing', lambda v: v == 'idle', 10)
    await asyncio.sleep(4)                                                # the counter updates every 2 s
    since = [l for t, l in logs if t >= t0]
    back = [l for l in since if re.search(r'[Ss]tream back', l)]
    dropped = [l for l in since if 'dropped' in l]
    errs = [l for l in since if '[E]' in l]
    rebuf = [l for l in since if 'rebuffering' in l]
    comebacks = round((state.get('Stream Comebacks') or 0) - before)
    full = (still and ran >= cap - 1) if ROW == 'D3' else (not still and abs(ran - (length + 1.5)) < 6)
    ok = ok and full and len(back) == len(cuts) and comebacks == len(cuts) and not errs
    log(f'RESULT {ROW}: {"PASS" if ok else "FAIL"}; ran {ran:.1f} s' + ('' if ROW == 'D3' else f' for a {length} s file')
        + f', {len(dropped)} drops, {len(back)} comebacks logged, counter +{comebacks}, {len(rebuf)} rebuffers,'
        f' {len(errs)} errors')


async def play_through():
    """D4: a long direct FLAC story played to its end while Home Assistant drops the Hatch's Wi-Fi (asked for by hand
    when this logs "start"). The API connection goes with the Wi-Fi: reconnect, carry on, and check that the story
    kept playing and the Hatch did not restart."""
    if ROW == 'L1':                                                      # an hour of the live stream, then stop it
        url, length, cap = BRIDGE, None, 3600
    else:
        url, length = BASE + LONG[0] + '.flac', LONG[1]
        cap = length + 150
    stopped = asyncio.Event()

    async def on_stop(expected):
        stopped.set()

    async def open_():
        for _ in range(90):
            cc = APIClient(HOST, 6053, None, noise_psk=KEY)
            try:
                stopped.clear()
                await asyncio.wait_for(cc.connect(on_stop=on_stop, login=True), 10)
                cc.subscribe_states(on_state); cc.subscribe_logs(on_log, log_level=LogLevel.LOG_LEVEL_INFO)
                return cc
            except Exception as e:
                log(f'   no API connection ({type(e).__name__}); retrying')
                try: await cc.disconnect()
                except Exception: pass
                await asyncio.sleep(2)
        raise SystemExit('D4: no API connection for 3+ min')

    cc = await open_()
    await asyncio.sleep(2)
    up0, m0 = state.get('Uptime'), time.monotonic()
    before = state.get('Stream Comebacks')
    t0 = time.monotonic()
    log(f'start {url} for {cap} s' if ROW == 'L1' else f'start {LONG[0]} ({length} s)'
        + ('; ask Home Assistant for the Wi-Fi drop now' if ROW == 'D4' else ', played to its end'))
    cc.media_player_command(key['Media'], media_url=url)
    ok = await wait_for('Now Playing', lambda v: str(v).startswith('stream'), 10)
    drops = 0
    while time.monotonic() - t0 < cap:
        if stopped.is_set():
            drops += 1; log(f'   API connection lost at {time.monotonic() - t0:.1f} s')
            try: await cc.disconnect()
            except Exception: pass
            cc = await open_(); log(f'   API back at {time.monotonic() - t0:.1f} s'); await asyncio.sleep(2)
            continue
        if not str(state.get('Now Playing')).startswith('stream'): break
        await asyncio.sleep(0.5)
    ran = time.monotonic() - t0
    still = str(state.get('Now Playing')).startswith('stream')
    if still:
        cc.media_player_command(key['Media'], command=MediaPlayerCommand.STOP)
        await wait_for('Now Playing', lambda v: v == 'idle', 10)
    await asyncio.sleep(4)
    up1 = state.get('Uptime')
    rebooted = up0 is None or up1 is None or up1 + 60 < up0 + (time.monotonic() - m0)
    since = [l for t, l in logs if t >= t0]
    comebacks = None if before is None else round((state.get('Stream Comebacks') or 0) - before)
    try: await cc.disconnect()
    except Exception: pass
    errors = [l for l in since if '[E]' in l]
    if ROW == 'L1':
        full = still and ran >= cap - 1
        verdict = 'PASS' if ok and full and not rebooted and not errors else 'FAIL'
    else:
        full = not still and abs(ran - (length + 1.5)) < 10
        if ROW == 'F1':                                                  # a normal end, nothing dropped on purpose
            verdict = 'PASS' if ok and full and not rebooted and not errors else 'FAIL'
        else:
            verdict = 'NO DROP (not a test)' if drops == 0 else ('PASS' if ok and full and not rebooted else 'FAIL')
    log(f'RESULT {ROW}: {verdict}; ran {ran:.1f} s' + ('' if length is None else f' for a {length} s file') + f', {drops} API drops, '
        f'{"rebooted" if rebooted else "no reboot"}, comebacks {comebacks}, '
        f'{len([l for l in since if "rebuffering" in l])} rebuffers seen, {len(errors)} errors seen, '
        f'{len([l for l in since if "Main loop held" in l or "took a long time" in l])} long-loop warnings seen')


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
        if 'Reader On Core 0' in key and ROW != 'AB':                   # test build: the 0.1.1 placement (AB leaves it off)
            c.switch_command(key['Reader On Core 0'], True); await wait_for('Reader On Core 0', lambda v: v is True, 5)
        await asyncio.sleep(35)                                           # one quiet Loop Time window before the first start
        if ROW in ('D1', 'D2', 'D3'):
            await drop_row(c); return
        if ROW in ('D4', 'L1', 'F1'):
            await c.disconnect(); await play_through(); return
        for i, item in enumerate(ITEMS):
            url = BASE + item + '.flac'
            place = None
            if ROW == 'AB':                                               # core 0 first, then ESPHome's placement
                place = i % 2 == 0
                c.switch_command(key['Reader On Core 0'], place)
                await wait_for('Reader On Core 0', lambda v: v == place, 5)
            t0 = time.monotonic()
            log(f'start {item} (cap {CAP:.0f} s)' + ('' if place is None else f', reader {"core 0" if place else "unpinned"}'))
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
            held = [re.sub(r'.*Main loop held ', '', l) for t, l in logs if t0 <= t <= t0 + 61 and 'Main loop held' in l]
            note = (f'{item}: playing after {t_play:.1f} s, ran {ran:.1f} s, start-window loop max '
                    f'{stall if stall is None else round(stall)} ms, {len(bad)} rebuffer/error lines'
                    + (f', story_light: {[re.sub(r".*story_light[^:]*: ", "", s) for s in story]}' if ROW == 'H6' else '')
                    + ('' if place is None else f', reader {"core 0" if place else "unpinned"}, holds: {held or "none"}'))
            results.append((ok and stall is not None and stall <= 1000 and not bad
                            and (ROW != 'H6' or any('following the voice' in s for s in story)), stall, note, place))
            log('  ', note)
            await asyncio.sleep(20)
    finally:
        try: await c.disconnect()
        except Exception: pass
        await restore(saved)
    if ROW not in ('H5', 'H6', 'AB'): return
    worst = max((s for _, s, _, _ in results if s is not None), default=None)
    ok = all(r[0] for r in results) and len(results) == len(ITEMS)
    log(f'RESULT {ROW}: {"PASS" if ok else "FAIL"}; start-window loop max {worst} ms over {len(results)} starts')
    if ROW == 'AB':
        for place in (True, False):
            v = [round(s) for _, s, _, p in results if p is place and s is not None]
            log(f'   reader {"core 0  " if place else "unpinned"}: start-window loop max {v} ms')


asyncio.run(main())
