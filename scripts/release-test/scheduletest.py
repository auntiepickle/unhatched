#!/usr/bin/env python3
"""Release test rows W2 (the on-device schedule fires) and BI11 (the Firmware update entity read the manifest), over the
native API at volume 0.10. Sets Bedtime to two minutes from now and Wake Time to four, turns the Schedule on, and
checks what the device does at each; then restores every setting it changed. Reads the key from secrets.yaml.
Usage: scripts/release-test/scheduletest.py [logfile]   (HATCH_HOST overrides the address)"""
import asyncio, datetime, os, re, sys, time
from aioesphomeapi import APIClient

REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
KEY = re.search(r'^api_encryption_key:\s*"?([^"\n]+)"?', open(f'{REPO}/secrets.yaml').read(), re.M).group(1)
HOST = os.environ.get('HATCH_HOST', '192.168.1.4')
TEST_VOL = 0.10
LOG = open(sys.argv[1] if len(sys.argv) > 1 else '/dev/stdout', 'a')
def log(*a):
    s = time.strftime('%H:%M:%S') + ' ' + ' '.join(str(x) for x in a); print(s); LOG.write(s + '\n'); LOG.flush()

state, names = {}, {}
ev = asyncio.Event()
def on_state(st):
    n = names.get(st.key)
    if n is None: return
    t = type(st).__name__
    if t == 'MediaPlayerEntityState': v = (str(st.state).split('.')[-1], round(st.volume, 2))
    elif t == 'LightState': v = ('on' if st.state else 'off', round(st.brightness, 2))
    elif t == 'TimeState': v = None if st.missing_state else f'{st.hour:02d}:{st.minute:02d}:{st.second:02d}'
    elif t == 'UpdateState': v = (str(st.current_state).split('.')[-1], st.current_version, st.latest_version, st.has_progress)
    else: v = getattr(st, 'state', None)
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
        n = {'MediaPlayerInfo': 'Media', 'LightInfo': 'Light'}.get(type(e).__name__, e.name)
        if n in ('Media', 'Light', 'Sound', 'Bedtime Sound', 'Schedule', 'Bedtime', 'Wake Time', 'Clock Display', 'Now Playing', 'Firmware'):
            key[n] = e.key; names[e.key] = n
    c.subscribe_states(on_state)
    for n in ('Media', 'Light', 'Sound', 'Schedule', 'Bedtime', 'Wake Time', 'Clock Display'): await wait_for(n, lambda v: True, 5)
    saved = {n: state.get(n) for n in ('Sound', 'Bedtime Sound', 'Schedule', 'Bedtime', 'Wake Time', 'Clock Display', 'Light')}
    vol0 = state['Media'][1]
    log(f'start: {saved} volume={vol0}')
    c.media_player_command(key['Media'], volume=TEST_VOL)
    assert await wait_for('Media', lambda v: v[1] == TEST_VOL, 5)
    try:
        # BI11: the update entity exists and says what it did with the manifest
        if 'Firmware' in key:
            await wait_for('Firmware', lambda v: True, 5)
            row('BI11 (first release)', 'Firmware' in state, f'update entity state {state.get("Firmware")}; a real update needs a published release')
        else:
            row('BI11', False, 'no Firmware update entity on this build (expected only on hatch-rest.yaml builds, which remove it)')
        # W2: schedule
        now = datetime.datetime.now()
        bt = (now + datetime.timedelta(minutes=2)).replace(second=0); wk = (now + datetime.timedelta(minutes=4)).replace(second=0)
        c.select_command(key['Sound'], 'Off'); await wait_for('Now Playing', lambda v: v == 'idle', 10)
        c.select_command(key['Bedtime Sound'], 'Rain')
        c.datetime_time_command(key['Bedtime'], bt.hour, bt.minute, 0)
        c.datetime_time_command(key['Wake Time'], wk.hour, wk.minute, 0)
        c.switch_command(key['Schedule'], True)
        ok = await wait_for('Bedtime', lambda v: v == bt.strftime('%H:%M:00'), 5) and await wait_for('Schedule', lambda v: v is True, 5)
        log(f'bedtime set to {bt:%H:%M}, wake to {wk:%H:%M}; waiting')
        ok_b = await wait_for('Now Playing', lambda v: v == 'loop|Rain', (bt - datetime.datetime.now()).total_seconds() + 20)
        clock_off = await wait_for('Clock Display', lambda v: v is False, 5)
        light_on = await wait_for('Light', lambda v: v[0] == 'on', 8)
        row('W2 bedtime', ok and ok_b and clock_off and light_on, f'at {time.strftime("%H:%M:%S")}: Now Playing={state.get("Now Playing")}, Clock Display={state.get("Clock Display")}, Light={state.get("Light")}')
        ok_w = await wait_for('Now Playing', lambda v: v == 'idle', (wk - datetime.datetime.now()).total_seconds() + 20)
        clock_on = await wait_for('Clock Display', lambda v: v is True, 5)
        light_off = await wait_for('Light', lambda v: v[0] == 'off', 8)
        row('W2 wake', ok_w and clock_on and light_off, f'at {time.strftime("%H:%M:%S")}: Now Playing={state.get("Now Playing")}, Clock Display={state.get("Clock Display")}, Light={state.get("Light")}')
    finally:
        log('restore')
        c.switch_command(key['Schedule'], bool(saved['Schedule']))
        if saved['Bedtime']: h, m, s_ = map(int, saved['Bedtime'].split(':')); c.datetime_time_command(key['Bedtime'], h, m, s_)
        if saved['Wake Time']: h, m, s_ = map(int, saved['Wake Time'].split(':')); c.datetime_time_command(key['Wake Time'], h, m, s_)
        if saved['Bedtime Sound']: c.select_command(key['Bedtime Sound'], saved['Bedtime Sound'])
        c.switch_command(key['Clock Display'], bool(saved['Clock Display']))
        if saved['Light'] and saved['Light'][0] == 'off': c.light_command(key['Light'], state=False)
        if saved['Sound'] and saved['Sound'] != 'Off':
            c.select_command(key['Sound'], saved['Sound']); await wait_for('Now Playing', lambda v: v == f'loop|{saved["Sound"]}', 12)
        c.media_player_command(key['Media'], volume=vol0); await wait_for('Media', lambda v: abs(v[1] - vol0) < 0.011, 5)
        await asyncio.sleep(1)
        log(f'end: ' + str({n: state.get(n) for n in saved}) + f' volume={state["Media"][1]}')
        await c.disconnect()
    log('RESULTS'); [log(f'| {r} | {"pass" if ok else "FAIL"} | {n} |') for r, ok, n in results]

asyncio.run(main())
