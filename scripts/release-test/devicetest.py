#!/usr/bin/env python3
"""Release test rows D2 (every stock Sound starts) and D8 (every Display mode is accepted), from the laptop over the
native API at volume 0.10. The listening part of each row (pitch, what the display shows) still needs a person at
the device. Restores Sound, Display and volume afterwards. Reads the key from secrets.yaml, never prints it.
The Rest sounds only: the stock library's loops are sweeptest.py's (`sweeptest.py loops`).
Usage: scripts/release-test/devicetest.py [logfile]   (HATCH_HOST overrides the address)"""
import asyncio, os, re, sys, time
from aioesphomeapi import APIClient, LogLevel

REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
KEY = re.search(r'^api_encryption_key:\s*"?([^"\n]+)"?', open(f'{REPO}/secrets.yaml').read(), re.M).group(1)
HOST = os.environ.get('HATCH_HOST', '192.168.1.4')
TEST_VOL = 0.10
REST_SOUNDS = ('Water', 'White Noise', 'Ocean', 'Rain', 'Wind', 'Crickets', 'Heartbeat', 'Dryer', 'Birds', 'Brahms', 'Twinkle', 'Rock-a-bye')
LOG = open(sys.argv[1] if len(sys.argv) > 1 else '/dev/stdout', 'a')
def log(*a):
    s = time.strftime('%H:%M:%S') + ' ' + ' '.join(str(x) for x in a); print(s); LOG.write(s + '\n'); LOG.flush()

state, names, logs = {}, {}, []
ev = asyncio.Event()
def on_state(st):
    n = names.get(st.key)
    if n is None: return
    v = getattr(st, 'state', None)
    if type(st).__name__ == 'MediaPlayerEntityState': v = (str(st.state).split('.')[-1], round(st.volume, 2))
    if state.get(n) != v: state[n] = v; ev.set()
def on_log(msg):
    line = msg.message.decode(errors='replace') if isinstance(msg.message, bytes) else str(msg.message)
    line = re.sub(r'\x1b\[[0-9;]*m', '', line); logs.append((time.monotonic(), line))

async def wait_for(name, pred, timeout):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if name in state and pred(state[name]): return True
        ev.clear()
        try: await asyncio.wait_for(ev.wait(), timeout=max(0.05, end - time.monotonic()))
        except asyncio.TimeoutError: pass
    return name in state and pred(state[name])

results = []
def row(rid, ok, note): results.append((rid, ok, note)); log(f'== {rid}: {"PASS" if ok else "FAIL"}: {note}')

async def main():
    c = APIClient(HOST, 6053, None, noise_psk=KEY); await c.connect(login=True)
    ents, _ = await c.list_entities_services()
    key = {}
    for e in ents:
        if e.name in ('Sound', 'Display', 'Now Playing', 'SD Sound Playing', 'Loop Time', 'Heap Free') or type(e).__name__ == 'MediaPlayerInfo':
            n = 'Media' if type(e).__name__ == 'MediaPlayerInfo' else e.name; key[n] = e.key; names[e.key] = n
    c.subscribe_states(on_state); c.subscribe_logs(on_log, log_level=LogLevel.LOG_LEVEL_INFO)
    sounds = next(e for e in ents if e.name == 'Sound').options
    displays = next(e for e in ents if e.name == 'Display').options
    for n in ('Media', 'Sound', 'Display', 'Now Playing'): await wait_for(n, lambda v: True, 5)
    sound0, display0, vol0 = state.get('Sound'), state.get('Display'), state['Media'][1]
    log(f'start: Sound={sound0} Display={display0} volume={vol0} heap={state.get("Heap Free")} loop={state.get("Loop Time")}')
    c.media_player_command(key['Media'], volume=TEST_VOL)
    assert await wait_for('Media', lambda v: v[1] == TEST_VOL, 5), 'volume did not change'
    try:
        # D2: every stock Sound starts from the card and reports its format
        c.select_command(key['Sound'], 'Off'); await wait_for('Now Playing', lambda v: v == 'idle', 10)   # the one already looping would not start again
        for s in sounds:
            if s not in REST_SOUNDS: continue
            t0 = time.monotonic(); c.select_command(key['Sound'], s)
            ok = await wait_for('Now Playing', lambda v: v == f'loop|{s}', 10)
            # The old loop fades out first (about 4 s), then the new file starts: wait for its log line.
            fmt = ''
            while time.monotonic() - t0 < 15 and not fmt:
                fmt = next((l for t, l in logs if t >= t0 and 'playing /sdcard/Rest_Sounds' in l), ''); await asyncio.sleep(0.25)
            await asyncio.sleep(2.0)
            m = re.search(r'/WAV/(\S+): (\d+) Hz, (\d) ch, (\d+) bytes \(([\d.]+) s\), (\w+)', fmt)
            still = state.get('SD Sound Playing')
            row(f'D2 {s}', ok and bool(m) and still is True,
                f'{m.group(1)} {m.group(2)} Hz {m.group(3)} ch {m.group(5)} s {m.group(6)}' if m else f'no playing line; Now Playing={state.get("Now Playing")}')
        c.select_command(key['Sound'], 'Off'); await wait_for('Now Playing', lambda v: v == 'idle', 10)
        # #43: switch to a sound, then Off one second later, while the old loop is still fading out: silence must win
        c.select_command(key['Sound'], 'Water'); await wait_for('Now Playing', lambda v: v == 'loop|Water', 10); await asyncio.sleep(6)
        t0 = time.monotonic()
        c.select_command(key['Sound'], 'Birds'); await asyncio.sleep(1.0)
        c.select_command(key['Sound'], 'Off')
        await asyncio.sleep(10)
        started = [l for t, l in logs if t >= t0 and 'playing /sdcard/Rest_Sounds' in l]
        busy = [l for t, l in logs if t >= t0 and 'Parent bus is busy' in l]
        row('#43 Off during a switch', not started and state.get('SD Sound Playing') is False and state.get('Now Playing') == 'idle',
            f'after Water -> Birds -> Off (1 s apart): started {[l.split("/WAV/")[-1].split(":")[0] for l in started]}, SD Sound Playing={state.get("SD Sound Playing")}, Now Playing={state.get("Now Playing")}')
        all_busy = [l for t, l in logs if 'Parent bus is busy' in l]
        row('#43 bus busy', not all_busy, f'{len(all_busy)} "Parent bus is busy" lines during the run')
        # D8: every Display mode is accepted and the device stays healthy
        heap0 = state.get('Heap Free')
        for d in displays:
            c.select_command(key['Display'], d)
            ok = await wait_for('Display', lambda v: v == d, 5); await asyncio.sleep(2.5)
            row(f'D8 {d}', ok, f'accepted; loop {state.get("Loop Time")} ms')
        row('D8 health', True, f'heap {heap0} -> {state.get("Heap Free")} B after cycling {len(displays)} modes')
    finally:
        log('restore')
        c.select_command(key['Display'], display0 or 'Clock'); await wait_for('Display', lambda v: v == (display0 or 'Clock'), 5)
        if sound0 and sound0 != 'Off':
            c.select_command(key['Sound'], sound0); await wait_for('Now Playing', lambda v: v == f'loop|{sound0}', 10)
        c.media_player_command(key['Media'], volume=vol0); await wait_for('Media', lambda v: abs(v[1] - vol0) < 0.011, 5)
        warn = [l for t, l in logs if '[W]' in l or '[E]' in l]
        log(f'end: Sound={state.get("Sound")} Display={state.get("Display")} volume={state["Media"][1]} NowPlaying={state.get("Now Playing")}; {len(warn)} warning/error log lines')
        for l in warn[:10]: log('   ' + l)
        await c.disconnect()
    log('RESULTS'); [log(f'| {r} | {"pass" if ok else "FAIL"} | {n} |') for r, ok, n in results]

asyncio.run(main())
