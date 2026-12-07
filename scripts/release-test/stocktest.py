#!/usr/bin/env python3
"""Stock-library rows S1-S9 (docs/test-runs/stock-library-0.1.1-dev.md) against the live Hatch over the native API.

  stocktest.py snapshot [logfile]          S1 numbers: version, heap, PSRAM, loop time, uptime, reset reason
  stocktest.py run [logfile] [ROWS]        S2 S3 S4 S5 S6 S8 S9 (ROWS: comma list, default all of them)

`run` sets the volume to 0.05 and puts Sound and volume back afterwards (also after a failure or Ctrl-C);
HATCH_RESTORE_SOUND=Water restores that sound instead (after an update, when Sound was turned off for it).
S7 (a Home Assistant stream over a stock MP3) needs HA's stream path and is run with the HA session; `sweeptest.py
handover` does the same with a direct stream.
S9 pulls the plug in software: a restart through the Restart button. A clean restart also flushes the saved sound,
so this checks what changed (a stock loop's index restored and resolved to its card path at boot), not the
10-second save itself (unchanged since rc.6, checked by hand on 11-02).
Reads the key from secrets.yaml and never prints it. HATCH_HOST overrides the address."""
import asyncio, os, re, sys, time
from aioesphomeapi import APIClient, LogLevel

REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
KEY = re.search(r'^api_encryption_key:\s*"?([^"\n]+)"?', open(f'{REPO}/secrets.yaml').read(), re.M).group(1)
HOST = os.environ.get('HATCH_HOST', '192.168.1.4')
TEST_VOL = 0.05
MODE = sys.argv[1] if len(sys.argv) > 1 else 'snapshot'
LOG = open(sys.argv[2] if len(sys.argv) > 2 else '/dev/stdout', 'a')
ROWS = sys.argv[3].split(',') if len(sys.argv) > 3 else ['S2', 'S3', 'S4', 'S5', 'S6', 'S8', 'S9']

# Test items: lengths from the host decode of the same files (scratch decode_all.tsv, 11-15).
PLAIN_ITEM = 'jokes/call/kk_01.wav'                                  # a /Playtime WAV (plain path); length from its log line
STOCK_LOOP, STOCK_LOOP_FILE, STOCK_LOOP_S = 'Rain Roof', 'Sleep_Sounds/Rain_Roof_20191220.wav', 93.08
MP3_A, MP3_A_S = 'RestMini_Sounds/KindnessForAllEvenYou_20210324.mp3', 94.12
MP3_B = 'Restore_Sounds/GreetYourselfintheMorning_20201201.mp3'
MP3_C = 'Restore_Sounds/ThankYouBusyMind_20201201.mp3'


def log(*a):
    s = time.strftime('%H:%M:%S') + ' ' + ' '.join(str(x) for x in a)
    print(s, flush=True); LOG.write(s + '\n'); LOG.flush()


state, names, key, logs = {}, {}, {}, []
ev = asyncio.Event()
WANT = ('Card Play', 'Card Ack', 'Now Playing', 'Sound', 'SD Sound Playing', 'Amp Enable', 'Heap Free', 'Heap Max Block',
        'Loop Time', 'PSRAM Free', 'Uptime', 'Reset Reason', 'Restart')
QUIET = ('Heap Free', 'Heap Max Block', 'Loop Time', 'PSRAM Free', 'Uptime')
samples = []                                                        # (t, name, value) of the debug sensors


def on_state(st):
    n = names.get(st.key)
    if n is None: return
    v = getattr(st, 'state', None)
    if type(st).__name__ == 'MediaPlayerEntityState': v = (str(st.state).split('.')[-1], round(st.volume, 2))
    if n in QUIET: samples.append((time.monotonic(), n, v))
    if state.get(n) != v:
        if n not in QUIET: log(f'   {n} = {v!r}')
        state[n] = v; ev.set()


def on_log(m):
    line = re.sub(r'\x1b\[[0-9;]*m', '', m.message.decode('utf-8', 'replace') if isinstance(m.message, bytes) else m.message)
    logs.append((time.monotonic(), line))
    if re.search(r'hatch_sd|decoder|card decode|rebuffer|resumed|stall|frames skipped|\[[EW]\]', line): log('   log', line)


async def wait_for(name, pred, timeout):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if name in state and pred(state[name]): return True
        ev.clear()
        try: await asyncio.wait_for(ev.wait(), timeout=max(0.05, end - time.monotonic()))
        except asyncio.TimeoutError: pass
    return name in state and pred(state[name])


def logs_since(t0, pat):
    return [l for t, l in logs if t >= t0 and re.search(pat, l)]


def sensors_since(t0, n):
    return [v for t, nn, v in samples if t >= t0 and nn == n and v is not None]


results = []
def row(rid, ok, note): results.append((rid, ok, note)); log(f'== {rid}: {"PASS" if ok else "FAIL"}: {note}')


async def connect():
    c = APIClient(HOST, 6053, None, noise_psk=KEY)
    await c.connect(login=True)
    info = await c.device_info()
    ents, _ = await c.list_entities_services()
    for e in ents:
        if e.name in WANT or type(e).__name__ == 'MediaPlayerInfo':
            n = 'Media' if type(e).__name__ == 'MediaPlayerInfo' else e.name
            key[n] = e.key; names[e.key] = n
    c.subscribe_states(on_state)
    c.subscribe_logs(on_log, log_level=LogLevel.LOG_LEVEL_INFO)
    for n in ('Media', 'Sound', 'Now Playing'): await wait_for(n, lambda v: True, 5)
    return c, info


async def snapshot():
    c, info = await connect()
    await asyncio.sleep(12)                                         # one debug update
    log(f'device: {info.project_name} {info.project_version} | compiled {info.compilation_time}')
    log('S1 numbers: ' + ', '.join(f'{n}={state.get(n)}' for n in
        ('Heap Free', 'Heap Max Block', 'PSRAM Free', 'Loop Time', 'Uptime', 'Reset Reason', 'Sound', 'Now Playing', 'Media')))
    await c.disconnect()


async def run():
    c, info = await connect()
    log(f'device: {info.project_name} {info.project_version} | compiled {info.compilation_time}')
    sound0, vol0 = os.environ.get('HATCH_RESTORE_SOUND') or state.get('Sound'), state['Media'][1]
    log(f'start: Sound={sound0} volume={vol0} NowPlaying={state.get("Now Playing")}')
    c.media_player_command(key['Media'], volume=TEST_VOL)
    assert await wait_for('Media', lambda v: v[1] == TEST_VOL, 5), 'volume did not change'

    def sound(opt): c.select_command(key['Sound'], opt)

    async def card(req, tag, timeout=10):
        t0 = time.monotonic(); c.text_command(key['Card Play'], f'{req}#{tag}')
        ok = await wait_for('Card Ack', lambda v: v.endswith('#' + tag) and v.split(':')[0] in ('playing', 'error'), timeout)
        return ok and state['Card Ack'].startswith('playing:'), time.monotonic() - t0

    async def until_done(tag, secs):
        t0 = time.monotonic()
        ok = await wait_for('Card Ack', lambda v: v.endswith('#' + tag) and not v.startswith('playing:'), secs)
        return ok and state['Card Ack'].startswith('done:'), time.monotonic() - t0

    plain_lag = None
    try:
        if 'S2' in ROWS:
            sound('Off'); await wait_for('Now Playing', lambda v: v == 'idle', 8); await asyncio.sleep(1.5)
            t0 = time.monotonic(); sound('Water')
            ok_np = await wait_for('Now Playing', lambda v: v == 'loop|Water', 8); await asyncio.sleep(2)
            plain = logs_since(t0, r'playing /sdcard/Rest_Sounds/WAV/002_waterstreamsmallclose16\.wav: 32000 Hz, 1 ch, \d+ bytes .*looping')
            dec = logs_since(t0, r'decoder|-> 48 kHz')
            t_req = time.monotonic()
            ok_p, _ = await card(PLAIN_ITEM, 's2'); await asyncio.sleep(0.5)
            m = [re.search(r'\(([\d.]+) s\)', l) for l in logs_since(t_req, re.escape(PLAIN_ITEM) + r': \d+ Hz, \d ch, \d+ bytes')]
            length = float(m[-1].group(1)) if m and m[-1] else None
            ok_d, dt = await until_done('s2', (length or 30) + 20)
            plain_lag = dt - length if length else None
            row('S2', ok_np and len(plain) == 1 and not dec and ok_p and ok_d and plain_lag is not None and abs(plain_lag) < 4,
                f'Water: {plain[:1]} decoder lines {dec}; {PLAIN_ITEM} ({length} s): done after {dt:.1f} s (lag {plain_lag})')

        if 'S3' in ROWS or 'S8' in ROWS:
            t0 = time.monotonic(); sound(STOCK_LOOP)
            ok_np = await wait_for('Now Playing', lambda v: v == f'loop|{STOCK_LOOP}', 10); await asyncio.sleep(2)
            line = logs_since(t0, re.escape(STOCK_LOOP_FILE) + r': WAV 44100 Hz, 2 ch -> 48 kHz mono \([\d.]+ s\), looping')
            secs = 3 * STOCK_LOOP_S + 5 if 'S3' in ROWS else 40
            log(f'   {STOCK_LOOP} for {secs:.0f} s')
            end = time.monotonic() + secs
            while time.monotonic() < end and state.get('Now Playing') == f'loop|{STOCK_LOOP}': await asyncio.sleep(1)
            bad = logs_since(t0, r'card decode failed|read error|rebuffer|did not stop|\[E\]')
            lt = sensors_since(t0, 'Loop Time'); heap = sensors_since(t0, 'Heap Free'); ps = sensors_since(t0, 'PSRAM Free')
            still = state.get('Now Playing') == f'loop|{STOCK_LOOP}'
            row('S3' if 'S3' in ROWS else 'S8 (WAV)', ok_np and len(line) == 1 and not bad and still,
                f'{line[:1]}; {secs:.0f} s, still looping={still}; errors {bad}; loop time max {max(lt, default=None)} ms, '
                f'heap min {min(heap, default=None)}, PSRAM min {min(ps, default=None)}')

        stack = []
        if 'S4' in ROWS or 'S8' in ROWS:
            t0 = time.monotonic()
            ok_p, t_ack = await card(MP3_A, 's4')
            line = logs_since(t0, re.escape(MP3_A) + r': MP3 44100 Hz, \d ch -> 48 kHz mono')
            ok_d, dt = await until_done('s4', MP3_A_S + 30)
            await asyncio.sleep(1.5)
            stack = logs_since(t0, r'decoder (done|stopped|failed) \(stack')
            lag = dt - MP3_A_S
            ref = plain_lag if plain_lag is not None else 0.0
            lt = sensors_since(t0, 'Loop Time'); heap = sensors_since(t0, 'Heap Free'); ps = sensors_since(t0, 'PSRAM Free')
            if 'S4' in ROWS:
                row('S4', ok_p and ok_d and len(line) == 1 and abs(lag - ref) < 1.5,
                    f'{line[:1]}; playing ack {t_ack:.1f} s, done after {dt:.1f} s for {MP3_A_S} s (lag {lag:+.1f}, plain {ref:+.1f}); {stack}')
            if 'S8' in ROWS:
                row('S8 (MP3)', ok_d and bool(stack) and max(lt, default=0) < 100,
                    f'loop time max {max(lt, default=None)} ms over {len(lt)} samples, heap min {min(heap, default=None)}, '
                    f'heap block min {min(sensors_since(t0, "Heap Max Block"), default=None)}, PSRAM min {min(ps, default=None)}; {stack}')

        if 'S5' in ROWS:
            t0 = time.monotonic()
            ok_p, _ = await card(MP3_A + '@60', 's5')
            ok_d, dt = await until_done('s5', MP3_A_S - 60 + 30)
            want = MP3_A_S - 60 + (plain_lag or 0.0)
            row('S5', ok_p and ok_d and abs(dt - want) < 2.5, f'@60: done after {dt:.1f} s, expected about {want:.1f} s')

        if 'S6' in ROWS:
            t0 = time.monotonic(); acks = []
            def on_ack(st):
                if names.get(st.key) == 'Card Ack': acks.append(st.state)
            c.subscribe_states(on_ack); await asyncio.sleep(4); acks.clear()   # the new subscription first repeats every state
            ok1, _ = await card(MP3_B, 's6a'); await asyncio.sleep(3)
            c.text_command(key['Card Play'], 'STOP#s6b')
            ok2 = await wait_for('Card Ack', lambda v: v == 'stopped:STOP#s6b', 5)
            ok3, _ = await card(MP3_C, 's6c'); await asyncio.sleep(3)
            sound('Water')
            ok4 = await wait_for('Now Playing', lambda v: v == 'loop|Water', 8)
            await asyncio.sleep(3)
            sound('Off')
            ok5 = await wait_for('Now Playing', lambda v: v == 'idle', 8)
            ok6 = await wait_for('Amp Enable', lambda v: v is False, 8)
            await asyncio.sleep(1)
            seq = [a for a in acks if a.endswith(('#s6a', '#s6b', '#s6c'))]
            want = [f'playing:{MP3_B}#s6a', f'stopped:{MP3_B}#s6a', 'stopped:STOP#s6b', f'playing:{MP3_C}#s6c', f'stopped:{MP3_C}#s6c']
            bad = logs_since(t0, r'did not stop|card decode failed|\[E\]')
            row('S6', ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and seq == want and not bad,
                f'acks {seq}; Water {ok4}, idle {ok5}, amp off {ok6}; errors {bad}; decoder lines {logs_since(t0, "decoder ")}')

        if 'S9' in ROWS:
            sound(STOCK_LOOP)
            await wait_for('Now Playing', lambda v: v == f'loop|{STOCK_LOOP}', 10)
            await asyncio.sleep(15)                                 # past the 10 s preferences save
            up0 = state.get('Uptime')
            log('   restart')
            c.button_command(key['Restart'])
            await asyncio.sleep(3)
            try: await c.disconnect()
            except Exception: pass
            state.clear()
            for i in range(30):
                await asyncio.sleep(3)
                try: c, info = await connect(); break
                except Exception as e: log(f'   reconnect: {type(e).__name__}')
            t0 = time.monotonic()
            ok = await wait_for('Now Playing', lambda v: v == f'loop|{STOCK_LOOP}', 30)
            await wait_for('Uptime', lambda v: v is not None, 70)
            row('S9 (restart)', ok and state.get('Sound') == STOCK_LOOP,
                f'before: uptime {up0}; after: Sound={state.get("Sound")}, Now Playing={state.get("Now Playing")}, '
                f'uptime {state.get("Uptime")}, reset reason {state.get("Reset Reason")}')
    finally:
        log('restore')
        if sound0 and state.get('Sound') != sound0:
            c.select_command(key['Sound'], sound0)
            await wait_for('Now Playing', lambda v: v == f'loop|{sound0}' or sound0 == 'Off', 10)
        c.media_player_command(key['Media'], volume=vol0)
        await wait_for('Media', lambda v: abs(v[1] - vol0) < 0.011, 5)
        log(f'end: Sound={state.get("Sound")} volume={state["Media"][1]} NowPlaying={state.get("Now Playing")}')
        await c.disconnect()
    log('RESULTS'); [log(f'| {r} | {"pass" if ok else "FAIL"} | {n} |') for r, ok, n in results]


asyncio.run(snapshot() if MODE == 'snapshot' else run())
