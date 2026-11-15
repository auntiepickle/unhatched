#!/usr/bin/env python3
"""Release test K1: summarise one night of the device monitor's log (scripts/hatch-monitor.py).

Night = 18:00 on the given date to 09:00 the next morning (default: last night). Reports reboots and their reasons,
main-loop stalls, warnings and errors by kind, stream starts, refills (#52) with their length, card errors and the
monitor's own disconnects (the laptop may be away; those are not the device's fault). Exit status 1 when something
needs a look: an unexplained reboot, a stall over 2 s, an error line, or a refill of 3 s or more (the speaker holds
about 3 s of audio, so shorter refills are usually not heard).
Usage: scripts/release-test/soak-report.py [YYYY-MM-DD] [--log PATH]"""
import argparse, collections, datetime, os, re, sys

ap = argparse.ArgumentParser()
ap.add_argument('date', nargs='?', help='the evening the night starts (default: yesterday)')
ap.add_argument('--log', default=os.path.expanduser('~/.local/share/hatch-monitor/monitor.log'))
a = ap.parse_args()
day = datetime.date.fromisoformat(a.date) if a.date else datetime.date.today() - datetime.timedelta(days=1)
start = datetime.datetime.combine(day, datetime.time(18, 0))
end = start + datetime.timedelta(hours=15)

LINE = re.compile(r'^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) (.*)$')
lines = []
with open(a.log, errors='replace') as f:
    for raw in f:
        m = LINE.match(raw.rstrip('\n'))
        if not m: continue
        t = datetime.datetime.strptime(m.group(1), '%Y-%m-%d %H:%M:%S')
        if start <= t < end: lines.append((t, m.group(2)))

reboots, stalls, kinds, streams, refills, card_err, drops = [], [], collections.Counter(), [], [], [], 0
reason = None
for t, x in lines:
    if x.startswith('Reset Reason = '): reason = x[len('Reset Reason = '):]
    m = re.match(r'REBOOTED .*\(uptime (\d+) s\)', x)
    if m and int(m.group(1)) > (t - start).total_seconds() + 18 * 3600:
        continue    # monitors before 11-14 flagged stale readings: an uptime longer than the night is no reboot in it
    if x.startswith('REBOOTED'): reboots.append([t, x, None])
    if reboots and reboots[-1][2] is None and x.startswith('Reset Reason = '): reboots[-1][2] = reason
    m = re.match(r'loop stall ([\d.]+) ms', x)
    if m: stalls.append((t, float(m.group(1))))
    m = re.match(r'log \[([WE])\]\[([^\]:]+)', x)
    if m: kinds[f'[{m.group(1)}] {m.group(2)}'] += 1
    if x.startswith('Now Playing = stream'): streams.append(t)
    m = re.search(r'Stream resumed after (\d+) ms of rebuffering', x)
    if m: refills.append((t, int(m.group(1))))
    if x.startswith('Card Ack = error') or 'hatch_card' in x and '[E]' in x: card_err.append((t, x))
    if x.startswith('disconnected:'): drops += 1

def fmt(t): return t.strftime('%H:%M')
planned = ('esphome.ota', 'api', 'http_request')
out = [f'Night of {day} (18:00 to 09:00), {len(lines)} monitor lines']
out.append(f'Reboots: {len(reboots)}' + ''.join(f'\n  {fmt(t)} {r or "reason not seen"}' for t, _, r in reboots))
long_stalls = [(t, ms) for t, ms in stalls if ms >= 1000]
out.append(f'Main-loop stalls over 1 s: {len(long_stalls)}' + ''.join(f'\n  {fmt(t)} {ms:.0f} ms' for t, ms in long_stalls))
out.append(f'Streams started: {len(streams)}' + (f' ({", ".join(fmt(t) for t in streams[:12])})' if streams else ''))
out.append(f'Stream refills (#52): {len(refills)}' + (f' ({", ".join(f"{fmt(t)} {ms / 1000:.1f} s" for t, ms in refills[:12])})' if refills else ''))
out.append(f'Card errors: {len(card_err)}' + ''.join(f'\n  {fmt(t)} {x[:120]}' for t, x in card_err[:8]))
out.append('Warnings and errors by source:' + (''.join(f'\n  {n:4d}  {k}' for k, n in kinds.most_common(12)) if kinds else ' none'))
out.append(f'Monitor disconnects: {drops} (includes the laptop being away or asleep)')

unexplained = [r for r in reboots if not (r[2] and any(p in r[2] for p in planned))]
flag = bool(unexplained or any(ms >= 2000 for _, ms in stalls) or any(k.startswith('[E]') for k in kinds)
            or any(ms >= 3000 for _, ms in refills) or card_err)
if not lines:
    out.append('VERDICT: no data (was the monitor running and connected?)'); flag = True
else:
    out.append('VERDICT: ' + ('look at this night' if flag else 'clean'))
print('\n'.join(out))
sys.exit(1 if flag else 0)
