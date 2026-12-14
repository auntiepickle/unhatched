#!/usr/bin/env python3
"""Sweeps of the stock card on the live Hatch over the native API, for a day when nobody is home (they take a while).

  sweeptest.py loops LOGFILE           every `Sound` option starts and keeps playing (the twelve Rest WAVs and the stock loops)
  sweeptest.py mp3 LOGFILE [N]         the first N (default all) MP3s of stock_library.json start through `Card Play`, each
                                       replacing the one before (S6's switch, hundreds of times)
  sweeptest.py handover LOGFILE [N]    S7 N times (default 5): a stream over a stock MP3, and a stock MP3 over the stream

Checks the start (the acknowledgement, the firmware's "playing" line) and the first seconds of each item for decoder or
card errors, not how it sounds; afterwards the heap and the longest main loop. Volume 0.05. Puts Sound and volume back
over a fresh connection, also after a failure, Ctrl-C or SIGTERM. The light stays as found: set it dim first for #55.
Reads the key from secrets.yaml and never prints it. HATCH_HOST overrides the address."""
import asyncio, json, os, re, signal, sys, time
from aioesphomeapi import APIClient, LogLevel, MediaPlayerCommand

REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
KEY = re.search(r'^api_encryption_key:\s*"?([^"\n]+)"?', open(f'{REPO}/secrets.yaml').read(), re.M).group(1)
HOST = os.environ.get('HATCH_HOST', '192.168.1.4')
MODE, LOG = sys.argv[1], open(sys.argv[2], 'a')
N = int(sys.argv[3]) if len(sys.argv) > 3 else None
TEST_VOL = 0.05
MP3_A, MP3_B = 'RestMini_Sounds/KindnessForAllEvenYou_20210324.mp3', 'Restore_Sounds/GreetYourselfintheMorning_20201201.mp3'
HA_URL = (os.environ.get('HATCH_HA_URL')                                  # as streamtest.py
          or re.search(r'^ha_url:\s*"?([^"\n]+)"?', open(f'{REPO}/secrets.yaml').read(), re.M).group(1)).rstrip('/')
STREAM = HA_URL + '/local/hatch/stories/jacobs-english/006_mr_vinegar.flac'
BAD = r'card decode failed|did not stop|read error|frames skipped|\[E\](?!\[(i2s_audio\.speaker|component))'
LATE = r'Parent bus is busy'                                        # #43: the speaker starts a second late; counted, not a failure
QUIET = ('Heap Free', 'Heap Max Block', 'PSRAM Free', 'Loop Time', 'Uptime')
WANT = QUIET + ('Card Play', 'Card Ack', 'Now Playing', 'Sound', 'SD Sound Playing', 'Reset Reason')


def log(*a):
    s = time.strftime('%H:%M:%S') + ' ' + ' '.join(str(x) for x in a)
    print(s, flush=True); LOG.write(s + '\n'); LOG.flush()


state, names, key, logs, acks, samples = {}, {}, {}, [], [], []
ev = asyncio.Event()


def on_state(st):
    n = names.get(st.key)
    if n is None: return
    v = getattr(st, 'state', None)
    if type(st).__name__ == 'MediaPlayerEntityState': v = (int(st.state), round(st.volume, 2))
    if n in QUIET: samples.append((time.monotonic(), n, v))
    if n == 'Card Ack' and state.get(n) != v: acks.append(v)
    state[n] = v; ev.set()


def on_log(m):
    line = re.sub(r'\x1b\[[0-9;]*m', '', m.message.decode('utf-8', 'replace') if isinstance(m.message, bytes) else m.message)
    logs.append((time.monotonic(), line)); ev.set()
    if re.search(BAD + r'|rebuffer|' + LATE, line): log('   log', line)


async def until(pred, timeout):
    end = time.monotonic() + timeout
    while not pred():
        left = end - time.monotonic()
        if left <= 0: return False
        ev.clear()
        try: await asyncio.wait_for(ev.wait(), left)
        except asyncio.TimeoutError: pass
    return True


def since(t0, pat): return [l for t, l in logs if t >= t0 and re.search(pat, l)]
def sensor(t0, n): return [v for t, nn, v in samples if t >= t0 and nn == n and v is not None]
def np(): return str(state.get('Now Playing'))


async def connect():
    c = APIClient(HOST, 6053, None, noise_psk=KEY); await c.connect(login=True)
    info = await c.device_info(); ents, _ = await c.list_entities_services()
    for e in ents:
        n = 'Media' if type(e).__name__ == 'MediaPlayerInfo' else e.name
        if n in WANT or n == 'Media': key[n] = e.key; names[e.key] = n
    c.subscribe_states(on_state); c.subscribe_logs(on_log, log_level=LogLevel.LOG_LEVEL_INFO)
    await until(lambda: all(n in state for n in ('Media', 'Sound', 'Now Playing')), 8)
    return c, info, ents


async def loops(c, ents):
    out = []
    for s in next(e for e in ents if e.name == 'Sound').options:
        if s == 'Off': continue
        t0 = time.monotonic(); c.select_command(key['Sound'], s)
        # the old loop fades out first (about 4 s), then the new file starts
        ok = await until(lambda: np() == f'loop|{s}' and since(t0, r'playing /sdcard/.*looping'), 20)
        await asyncio.sleep(3)
        bad, line = since(t0, BAD), (since(t0, r'playing /sdcard/.*looping') or ['no "playing" line'])[-1]
        good = ok and state.get('SD Sound Playing') is True and np() == f'loop|{s}' and not bad
        out.append((s, good)); log(f'{"ok  " if good else "FAIL"} {s}: {re.sub(r".*playing /sdcard/", "", line)}' + (f' {bad} now {np()}' if not good else ''))
    return out


async def mp3(c, ents):
    paths = sorted(set(re.findall(r'"([^"]+\.mp3)"', open(f'{REPO}/homeassistant/config/tools/hatch/stock_library.json').read())))[:N]
    out, prev, tail = [], None, time.strftime('%H%M')
    for i, p in enumerate(paths):
        t0, tag = time.monotonic(), f'{tail}m{i}'
        c.text_command(key['Card Play'], f'{p}#{tag}')
        ok = await until(lambda: any(a.endswith('#' + tag) for a in acks), 12)
        ok = ok and await until(lambda: since(t0, r'playing /sdcard/.*: MP3 '), 5)
        await asyncio.sleep(2.5)
        mine, bad = [a for a in acks if a.endswith('#' + tag)], since(t0, BAD)
        handed = prev is None or f'stopped:{prev}' in acks
        good = bool(ok) and mine == [f'playing:{p}#{tag}'] and not bad and handed and np().startswith('card|')
        prev = f'{p}#{tag}'; out.append((p, good))
        if not good: log(f'FAIL {p}: acks {mine}, previous stopped={handed}, errors {bad}, now {np()}')
        elif i % 25 == 0: log(f'ok   {i + 1}/{len(paths)} {p}; heap {state.get("Heap Free")} loop {state.get("Loop Time")}')
    c.text_command(key['Card Play'], f'STOP#{tail}end'); await until(lambda: np() == 'idle', 8)
    out.append(('STOP at the end', np() == 'idle')); return out


async def handover(c, ents):
    out, tail = [], time.strftime('%H%M')
    for i in range(N or 5):
        t0, a, b = time.monotonic(), f'{MP3_A}#{tail}a{i}', f'{MP3_B}#{tail}b{i}'
        c.text_command(key['Card Play'], a); ok1 = await until(lambda: f'playing:{a}' in acks, 12); await asyncio.sleep(6)
        t1 = time.monotonic(); c.media_player_command(key['Media'], media_url=STREAM)
        ok2 = await until(lambda: np().startswith('stream'), 12); dt = time.monotonic() - t1
        ok3 = await until(lambda: f'stopped:{a}' in acks, 5); await asyncio.sleep(15); ok4 = np().startswith('stream')
        t2 = time.monotonic(); c.text_command(key['Card Play'], b)
        ok5 = await until(lambda: f'playing:{b}' in acks and np().startswith('card|'), 12); dt2 = time.monotonic() - t2
        await asyncio.sleep(8); ok6 = np().startswith('card|')
        c.text_command(key['Card Play'], f'STOP#{tail}s{i}'); ok7 = await until(lambda: np() == 'idle', 10)
        media = state['Media'][0]; bad = since(t0, BAD + '|rebuffer')
        good = all((ok1, ok2, ok3, ok4, ok5, ok6, ok7)) and not bad
        out.append((f'hand-over {i + 1}', good))
        log(f'{"ok  " if good else "FAIL"} {i + 1}: MP3 {ok1}; stream over it {ok2} ({dt:.1f} s), MP3 stopped ack {ok3}, stream still on after 15 s {ok4}; '
            f'MP3 over the stream {ok5} ({dt2:.1f} s), still on {ok6}; idle {ok7}, media state {media}; {bad}')
        await asyncio.sleep(4)
    return out


async def restore(sound, vol):
    for _ in range(20):
        try:
            c, _, _ = await connect(); break
        except Exception as e: log(f'restore: no connection ({e!r}); retrying'); await asyncio.sleep(3)
    else: log(f'RESTORE FAILED: put back by hand: Sound {sound}, volume {vol}'); return
    c.media_player_command(key['Media'], command=MediaPlayerCommand.STOP); await asyncio.sleep(1)
    c.media_player_command(key['Media'], volume=vol); await asyncio.sleep(1)
    c.select_command(key['Sound'], sound); await asyncio.sleep(8)
    ok = state['Sound'] == sound and abs(state['Media'][1] - vol) < 0.011
    log(f'{"restore OK" if ok else "RESTORE MISMATCH"}: Sound={state["Sound"]} volume={state["Media"][1]} Now Playing={np()}')
    await c.disconnect()


async def main():
    task = asyncio.current_task()
    for sig in (signal.SIGTERM, signal.SIGHUP): asyncio.get_running_loop().add_signal_handler(sig, task.cancel)
    c, info, ents = await connect()
    sound, vol = state['Sound'], state['Media'][1]
    log(f'{MODE} on {info.project_version}: Sound={sound} volume={vol} now={np()}')
    if np().startswith(('stream', 'card')): await c.disconnect(); raise SystemExit(f'something is playing ({np()}): not starting')
    t0, out = time.monotonic(), []
    try:
        await asyncio.sleep(12); h0 = (state.get('Heap Free'), state.get('Heap Max Block'), state.get('PSRAM Free'))
        c.media_player_command(key['Media'], volume=TEST_VOL); await until(lambda: state['Media'][1] == TEST_VOL, 5)
        c.select_command(key['Sound'], 'Off'); await until(lambda: np() == 'idle', 10)   # the sound already looping would not start again
        out = await dict(loops=loops, mp3=mp3, handover=handover)[MODE](c, ents)
        if MODE == 'loops': c.select_command(key['Sound'], 'Off'); await until(lambda: np() == 'idle', 10)
        await asyncio.sleep(35)                                     # a debug update after the last item
        log(f'late speaker starts (#43): {len(since(t0, LATE))}; heap/block/PSRAM {h0} -> {(state.get("Heap Free"), state.get("Heap Max Block"), state.get("PSRAM Free"))}; heap min '
            f'{min(sensor(t0, "Heap Free"), default=None)}, longest loop {max(sensor(t0, "Loop Time"), default=None)} ms, uptime {state.get("Uptime")}')
    finally:
        try: await c.disconnect()
        except Exception: pass
        await restore(sound, vol)
    fails = [n for n, ok in out if not ok]
    log(f'RESULT {MODE}: {"PASS" if out and not fails else "FAIL"}; {len(out) - len(fails)} of {len(out)} ok' + (f'; failed: {fails}' if fails else ''))


asyncio.run(main())
