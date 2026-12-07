#!/usr/bin/env python3
"""Release test rows C1, C2 and the #42 case against the live Hatch over the native API (docs/release-test-plan.md).
Sets the volume to 0.10 for the run and restores Sound and volume afterwards. Reads the key from secrets.yaml, never prints it.
Usage: scripts/release-test/cardtest.py [logfile]   (HATCH_HOST overrides the address)"""
import asyncio, re, sys, time, os
from aioesphomeapi import APIClient, MediaPlayerCommand

REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
KEY = re.search(r'^api_encryption_key:\s*"?([^"\n]+)"?', open(f'{REPO}/secrets.yaml').read(), re.M).group(1)
HOST = os.environ.get('HATCH_HOST', '192.168.1.4')
TEST_VOL = 0.10
LOG = open(sys.argv[1] if len(sys.argv) > 1 else '/dev/stdout', 'a')
def log(*a):
    s = time.strftime('%H:%M:%S') + ' ' + ' '.join(str(x) for x in a); print(s); LOG.write(s + '\n'); LOG.flush()

state = {}; names = {}; ev = asyncio.Event()
def on_state(st):
    n = names.get(st.key)
    if n is None: return
    v = getattr(st, 'state', None)
    if type(st).__name__ == 'MediaPlayerEntityState': v = (str(st.state).split('.')[-1], round(st.volume, 2))
    if state.get(n) != v: log(f'   {n} = {v!r}'); state[n] = v; ev.set()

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
        if e.name in ('Card Play', 'Card Ack', 'Now Playing', 'Sound', 'Card Sync Status', 'Echo') or type(e).__name__ == 'MediaPlayerInfo':
            n = 'Media' if type(e).__name__ == 'MediaPlayerInfo' else e.name; key[n] = e.key; names[e.key] = n
    c.subscribe_states(on_state)
    await wait_for('Media', lambda v: True, 5); await wait_for('Sound', lambda v: True, 5); await wait_for('Now Playing', lambda v: True, 5)
    sound0, vol0 = state.get('Sound'), state['Media'][1]
    log(f'start: Sound={sound0} volume={vol0} NowPlaying={state.get("Now Playing")}')
    c.media_player_command(key['Media'], volume=TEST_VOL)
    assert await wait_for('Media', lambda v: v[1] == TEST_VOL, 5), 'volume did not change'
    try:
        async def play(req, tag, expect_play, length, rid):
            req_t = f'{req}#{tag}'; t0 = time.monotonic()
            c.text_command(key['Card Play'], req_t)
            if not expect_play:
                ok = await wait_for('Card Ack', lambda v: v.startswith('error:') and v.endswith('#' + tag), 10)
                row(rid, ok, f'{req_t} -> {state.get("Card Ack")}'); return
            ok1 = await wait_for('Card Ack', lambda v: v.startswith('playing:') and v.endswith('#' + tag), 10)
            t_play = time.monotonic() - t0
            np_ok = await wait_for('Now Playing', lambda v: v.startswith('card|') and v.endswith('|' + tag), 3)
            np = state.get('Now Playing')
            ok2 = await wait_for('Card Ack', lambda v: v.startswith('done:') and v.endswith('#' + tag), length + 20)
            idle = await wait_for('Now Playing', lambda v: v == 'idle', 5)
            row(rid, ok1 and ok2 and np_ok and idle,
                f'{req_t}: playing after {t_play:.1f}s, Now Playing {np!r}, {state.get("Card Ack")}, idle={idle}')
        # C1: a song (offset near the end to keep it short), a story (same), a joke, a toot; each with a tag
        await play('themes/aladdin.wav@150', 'rt-song', True, 15, 'C1 song')
        await play('stories/grimm-hunt/001_the_frog_king_or_iron_henry.wav@493', 'rt-story', True, 20, 'C1 story')   # stories are 24 kHz: this one is 505 s
        await play('jokes/call/kk_01.wav', 'rt-joke', True, 16, 'C1 joke')
        await play('sfx/toot_flutter.wav', 'rt-toot', True, 4, 'C1 toot')
        # C2: offset was covered above; STOP mid-item; a missing file; a bad path
        c.text_command(key['Card Play'], 'jokes/call/kk_02.wav#rt-stop')
        ok = await wait_for('Card Ack', lambda v: v == 'playing:jokes/call/kk_02.wav#rt-stop', 10)
        await asyncio.sleep(2.0)
        c.text_command(key['Card Play'], 'STOP#rt-stop2')
        ok_s = await wait_for('Card Ack', lambda v: v == 'stopped:STOP#rt-stop2', 5)
        acks = [state.get('Card Ack')]
        idle = await wait_for('Now Playing', lambda v: v == 'idle', 5)
        row('C2 STOP', ok and ok_s and idle, f'play ack={ok}, after STOP: {acks}, idle={idle}')
        # #42: an item replaced by another Card Play must still report stopped: with its own tag, before the new playing:
        acks = []
        def on_ack(st):
            if names.get(st.key) == 'Card Ack': acks.append(st.state)
        c.subscribe_states(on_ack); await asyncio.sleep(4); acks.clear()   # the new subscription first repeats every state
        c.text_command(key['Card Play'], 'jokes/call/kk_03.wav#rt-first')
        await wait_for('Card Ack', lambda v: v == 'playing:jokes/call/kk_03.wav#rt-first', 10)
        await asyncio.sleep(1.5)
        c.text_command(key['Card Play'], 'sfx/toot_braap.wav#rt-second')
        await wait_for('Card Ack', lambda v: v == 'done:sfx/toot_braap.wav#rt-second', 15)
        seq = [x for x in acks if x.endswith(('#rt-first', '#rt-second'))]
        want = ['playing:jokes/call/kk_03.wav#rt-first', 'stopped:jokes/call/kk_03.wav#rt-first',
                'playing:sfx/toot_braap.wav#rt-second', 'done:sfx/toot_braap.wav#rt-second']
        row('#42 superseded ack', seq == want, f'acks seen: {seq}')
        await wait_for('Now Playing', lambda v: v == 'idle', 5)
        await play('themes/does_not_exist.wav', 'rt-missing', False, 0, 'C2 missing file')
        await play('../Rest_Sounds/WAV/002_waterstreamsmallclose16.wav', 'rt-badpath', False, 0, 'C2 bad path')
        await play('/etc/passwd', 'rt-abs', False, 0, 'C2 absolute path')
    finally:
        log('restore')
        if sound0 and sound0 != 'Off':
            c.select_command(key['Sound'], sound0)
            await wait_for('Now Playing', lambda v: v == f'loop|{sound0}', 10)
        c.media_player_command(key['Media'], volume=vol0)
        await wait_for('Media', lambda v: abs(v[1] - vol0) < 0.011, 5)
        log(f'end: Sound={state.get("Sound")} volume={state["Media"][1]} NowPlaying={state.get("Now Playing")} CardSync={state.get("Card Sync Status")}')
        await c.disconnect()
    log('RESULTS'); [log(f'| {r} | {"pass" if ok else "FAIL"} | {n} |') for r, ok, n in results]

asyncio.run(main())
