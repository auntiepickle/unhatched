#!/usr/bin/env python3
"""Light conductor: turns a song's beat map into timed light commands for the nursery.

  LIFX floods (LAN UDP 56700)  flash in the song colour B on beats, alternating flood_1 -> flood_2 -> bathroom flood
                               (the "far" accent: softer, ~60 ms later, like spill); quiet parts drift slowly.
  Galaxy projector (OpenBeken) nebula RGB follows the section energy, gentle pulse on downbeats only.
                               Only channels 1-3 and 10-12 are ever written (never stars/motor/power/other channels).
  Hue lamp                     a "lamp" event per section change (>= 5 s apart), sent through HA's conductor webhook.

Stdlib only (runs inside scripts/hatch-show.py's interpreter). DRY-RUN by default: commands are printed, nothing is sent.

  conductor.py STEM [--from S --to S]       print the timeline (song time + would-be wall time)
  conductor.py STEM --realtime              run the real asyncio scheduler against dry-run transports
  conductor.py --check-all                  build every beat map's timeline and check all safety rules
  conductor.py STEM --live --config scripts/conductor/config.json
                                            LIVE (refuses without an explicit config and the webhook secret)

Integration (the Playtime show):
  from conductor import Conductor
  cond = Conductor(config_path=..., live=True)            # or live=False for a dry run inside the show
  await cond.start_song(stem, start_wall_time, colour_rgb)  # start_wall_time = wall clock when song position 0 is heard
  await cond.stop_song(); await cond.close()
Room Theme / HA contract: see README.md. The conductor only sends while HA's state file says go (and, per device,
bathroom_flood_on / galaxy_power); the moment go is false (or the state can't be read 3x) it goes silent.
"""
import argparse, asyncio, bisect, colorsys, json, math, os, random, re, socket, struct, sys, time
import urllib.parse, urllib.request
from collections import deque
from dataclasses import dataclass, field

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
BEATMAPS = os.path.join(ROOT, 'extracted', 'sounds', 'beatmaps')
DEFAULT_CONFIG = os.path.join(HERE, 'config.json')
PINK = (1.0, 0.39, 0.67)
BLUE = (0.0, 0.0, 1.0)

# ============================================================== colour rules
def _clamp01(v): return max(0.0, min(1.0, float(v)))

def is_red(rgb, sat_max=0.15):
    """The family's never-red rule: hue < 40 deg or > 340 deg with saturation > 0.15."""
    h, s, _ = colorsys.rgb_to_hsv(*(_clamp01(c) for c in rgb))
    return (h * 360 < 40 or h * 360 > 340) and s > sat_max

def never_red(rgb):
    """Song colours: a reddish colour is swapped for pink."""
    rgb = tuple(_clamp01(c) for c in rgb)
    return PINK if is_red(rgb) else rgb

def desat_red(rgb):
    """Computed in-between colours (fades): pull a reddish colour toward grey instead of jumping to pink."""
    rgb = tuple(_clamp01(c) for c in rgb)
    if not is_red(rgb): return rgb
    h, _, v = colorsys.rgb_to_hsv(*rgb)
    return colorsys.hsv_to_rgb(h, 0.149, v)

def colour_pair(rgb):
    """B = the song colour; A = B blended 35 % toward blue, shown at 45 % strength. Both pass the never-red rule."""
    B = never_red(rgb if rgb else PINK)
    A = never_red(tuple(0.65 * b + 0.35 * bl for b, bl in zip(B, BLUE)))
    return {'A': A, 'B': B, 'A_strength': 0.45, 'B_strength': 1.0}

def hue_arc_is_red_free(h1, h2):
    """LIFX fades hue the short way round. True if that arc (degrees) stays out of the red zone (and isn't ~180 deg
    ambiguous)."""
    d = ((h2 - h1 + 180) % 360) - 180
    if abs(abs(d) - 180) < 10: return False
    return not any(((h1 + d * k / 40) % 360) < 40 or ((h1 + d * k / 40) % 360) > 340 for k in range(41))

def lifx_hs(pair):
    """(hue_deg, sat) for A and B on the bulbs. If a fade A<->B would sweep through red, A borrows B's hue
    (A stays the paler, dimmer partner)."""
    out = {}
    for k in ('A', 'B'):
        h, s, _ = colorsys.rgb_to_hsv(*pair[k]); out[k] = (h * 360, s)
    if not hue_arc_is_red_free(out['A'][0], out['B'][0]):
        out['A'] = (out['B'][0], out['A'][1])
    return out

# ============================================================== LIFX LAN protocol
LIFX_PORT = 56700
SET_COLOR, SET_WAVEFORM, SET_WAVEFORM_OPTIONAL = 102, 103, 119
WAVEFORMS = {'SAW': 0, 'SINE': 1, 'HALF_SINE': 2, 'TRIANGLE': 3, 'PULSE': 4}

def hsbk(hue_deg, sat, bri, kelvin=3500):
    """HSBK as the bulbs want it: hue 0-65535 (= 0-360 deg), sat/bri 0-65535, kelvin 1500-9000."""
    h = int(round((hue_deg % 360) / 360 * 65535))
    return (h, int(round(_clamp01(sat) * 65535)), int(round(_clamp01(bri) * 65535)), int(max(1500, min(9000, kelvin))))

def rgb_to_hsbk(rgb, bri, kelvin=3500):
    h, s, _ = colorsys.rgb_to_hsv(*(_clamp01(c) for c in rgb))
    return hsbk(h * 360, s, bri, kelvin)

def hsbk_is_red(c):
    hd = c[0] / 65535 * 360
    return (hd < 40 or hd > 340) and c[1] / 65535 > 0.15

def lifx_header(msg_type, payload_len, source, target=None, ack=False, res=False, seq=0):
    """Frame header (8) + frame address (16) + protocol header (12), little-endian, per the LIFX LAN docs.
    target = 6-byte serial 'd0:73:d5:..' (tagged=0) or None (all devices, tagged=1)."""
    tagged = 0 if target else 1
    proto = 1024 | (1 << 12) | (tagged << 13)            # protocol 1024, addressable=1, tagged, origin=0
    frame = struct.pack('<HHI', 36 + payload_len, proto, source & 0xFFFFFFFF)
    tgt = bytes.fromhex(target.replace(':', '')) + b'\0\0' if target else bytes(8)
    if len(tgt) != 8: raise ValueError('target must be a 6-byte serial')
    addr = tgt + bytes(6) + struct.pack('<BB', (1 if res else 0) | (2 if ack else 0), seq & 0xFF)
    return frame + addr + bytes(8) + struct.pack('<HH', msg_type, 0)

def set_color_packet(c, duration_ms, source, target=None, ack=False, seq=0):
    payload = struct.pack('<BHHHHI', 0, *c, int(max(0, duration_ms)))
    return lifx_header(SET_COLOR, len(payload), source, target, ack, False, seq) + payload

def set_waveform_optional_packet(c, period_ms, cycles=1.0, skew_ratio=0.5, waveform='TRIANGLE', transient=True,
                                 set_hsbk=(True, True, True, False), source=1, target=None, seq=0):
    skew = int(round(_clamp01(skew_ratio) * 65535 - 32768))
    payload = struct.pack('<BBHHHHIfhBBBBB', 0, 1 if transient else 0, *c, int(period_ms), float(cycles), skew,
                          WAVEFORMS[waveform], *(1 if f else 0 for f in set_hsbk))
    return lifx_header(SET_WAVEFORM_OPTIONAL, len(payload), source, target, False, False, seq) + payload

# ============================================================== OpenBeken galaxy frames
OBK_FRAME = re.compile(r'^backlog SetChannelFloat 1 (\d+\.\d{2}); SetChannelFloat 2 (\d+\.\d{2}); SetChannelFloat 3 (\d+\.\d{2}); '
                       r'setChannel 10 (\d+); setChannel 11 (\d+); setChannel 12 (\d+)$')

def obk_frame(pct):
    """One galaxy frame = one request: nebula R/G/B duty % on ch1-3 and the same x10 on ch10-12 (HA's mirror)."""
    r, g, b = pct
    return (f'backlog SetChannelFloat 1 {r:.2f}; SetChannelFloat 2 {g:.2f}; SetChannelFloat 3 {b:.2f}; '
            f'setChannel 10 {int(round(r * 10))}; setChannel 11 {int(round(g * 10))}; setChannel 12 {int(round(b * 10))}')

def check_obk(cmd, cap_pct=40.0):
    """Whitelist: 'stopAllScripts' or an exact nebula frame within the cap. Anything else (stars ch4, motor ch5, ch7,
    power ch8, ch9, ch13+, file uploads, ...) raises."""
    if cmd == 'stopAllScripts': return True
    m = OBK_FRAME.match(cmd)
    if not m: raise ValueError(f'OBK command not allowed: {cmd!r}')
    f = [float(v) for v in m.groups()[:3]]; i = [int(v) for v in m.groups()[3:]]
    if any(v > cap_pct + 1e-9 for v in f) or any(v > cap_pct * 10 for v in i):
        raise ValueError(f'OBK frame above the {cap_pct} % cap: {cmd!r}')
    if any(abs(a * 10 - b) > 0.51 for a, b in zip(f, i)): raise ValueError('ch10-12 must mirror ch1-3 x10')
    if is_red(tuple(v / max(f) for v in f)) if max(f) > 0 else False: raise ValueError(f'red galaxy frame: {cmd!r}')
    return True

def obk_url(ip, cmd):
    return f'http://{ip}/cm?cmnd=' + urllib.parse.quote(cmd, safe='')

def galaxy_pct(rgb, level_pct, gcfg):
    """Colour at a brightness (max channel = level %), never red, visible floors applied, capped."""
    rgb = desat_red(rgb)
    m = max(rgb) or 1.0
    while True:
        out = []
        for c, floor in zip(rgb, gcfg['floor_pct']):
            v = min(gcfg['cap_pct'], c / m * level_pct)
            if v > 0 and v < floor: v = floor if v >= floor / 2 else 0.0
            out.append(round(v, 2))
        mx = max(out)
        # very dim colours get distorted by the visible floors; brighten until the mix is not reddish
        if mx == 0 or not is_red(tuple(v / mx for v in out)) or level_pct >= gcfg['cap_pct']:
            return tuple(out)
        level_pct = min(gcfg['cap_pct'], level_pct * 1.25)

# ============================================================== timeline
@dataclass(order=True)
class Cmd:
    t: float                                   # song time (s) the command should take effect
    seq: int
    device: str = field(compare=False)         # 'lifx:<name>' | 'galaxy:<name>' | 'lamp'
    op: str = field(compare=False)             # 'setcolor' | 'waveform' | 'obk' | 'lamp'
    args: dict = field(compare=False, default_factory=dict)
    tag: str = field(compare=False, default='')   # flash | decay | base | drift | pulse | level | breathe | lamp | session
    @property
    def dtype(self): return self.device.split(':')[0]

class _Seq:
    def __init__(self): self.n = 0
    def __call__(self): self.n += 1; return self.n

def section_finder(secs):
    starts = [s['start'] for s in secs]
    def at(t):
        i = max(0, bisect.bisect_right(starts, t) - 1)
        return secs[i]
    return at

def beat_levels(label, E, prog):
    verse = dict(base=0.35 + 0.25 * E, down=0.45 + 0.25 * E, acc=0.32 + 0.18 * E)
    chorus = dict(base=0.50 + 0.30 * E, down=0.62 + 0.18 * E, acc=0.48 + 0.20 * E)
    if label == 'chorus': return chorus
    if label == 'build': return {k: verse[k] + (chorus[k] - verse[k]) * prog for k in verse}
    return verse

def build_timeline(bm, colour_rgb=None, cfg=None, bulbs=None, session_start=True):
    """Pure function: beat map -> sorted list of Cmd (song time). `bulbs` = names of the LIFX floods to use
    (default: all in the config); the rotation is built over exactly these."""
    cfg = cfg or load_config(DEFAULT_CONFIG)
    L, G, LA = cfg['lifx'], cfg['galaxy'], cfg['lamp']
    pair = colour_pair(colour_rgb or bm.get('colour_rgb'))
    hs = lifx_hs(pair)
    cap = L['max_brightness']; kel = L['kelvin']
    allb = [b for b in L['bulbs'] if bulbs is None or b['name'] in bulbs]
    secs = bm['sections'] or [dict(start=0.0, end=bm['duration_s'], energy=0.5, label='verse')]
    sec_at = section_finder(secs)
    dur = bm['duration_s']
    ballad = bm.get('mode') == 'ballad' or bm.get('confidence_label') == 'low'
    nx = _Seq(); tl = []

    def lifx_set(b, t, which, level, dur_ms, tag, fid=None):
        h, s = hs[which]
        strength = pair['A_strength'] if which == 'A' else 1.0
        bri = min(cap, level * strength * b.get('gain', 1.0))
        tl.append(Cmd(t + b.get('delay_s', 0.0), nx(), 'lifx:' + b['name'], 'setcolor',
                      dict(hsbk=hsbk(h, s, bri, kel), duration_ms=int(dur_ms), fid=fid), tag))

    fid = [0]
    def flash(b, tb, peak, base, decay_s):
        """A flash in B peaking on the beat, decaying back to A over decay_s."""
        fid[0] += 1
        atk = L['attack_s']
        if L['flash_mode'] == 'waveform':           # one self-restoring TRIANGLE (returns to the current colour)
            period = atk + decay_s
            h, s = hs['B']
            c = hsbk(h, s, min(cap, peak * b.get('gain', 1.0)), kel)
            tl.append(Cmd(tb - period / 2 + b.get('delay_s', 0.0), nx(), 'lifx:' + b['name'], 'waveform',
                          dict(hsbk=c, period_ms=int(period * 1000), waveform='TRIANGLE', fid=fid[0]), 'flash'))
        else:                                        # SetColor up (attack), then SetColor down (decay)
            lifx_set(b, tb - atk, 'B', peak, atk * 1000, 'flash', fid[0])
            lifx_set(b, tb, 'A', base, decay_s * 1000, 'decay', fid[0])

    beats = bm['beats']; phase = bm.get('downbeat_phase', 0)
    period_med = (60.0 / bm['tempo_bpm']) if bm.get('tempo_bpm') else 0.5

    # ---- LIFX
    for sec in secs:
        lab, E = sec['label'], sec['energy']
        if ballad or lab == 'quiet':
            q = (0.20 + 0.40 * E) if ballad else (0.20 + 0.25 * E)
            step = L['ballad_drift_s'] if ballad else max(3.0, min(8.0, 8 * period_med))
            t, j = sec['start'], 0
            while t < sec['end'] - 0.5:
                d = min(step, sec['end'] - t)
                for bi, b in enumerate(allb):
                    lifx_set(b, t, 'B' if (j + bi) % 2 == 0 else 'A', q, d * 1000, 'drift')
                t += step; j += 1
        else:
            lv = beat_levels(lab, E, 0.0)
            for b in allb:                           # base at the section start (dropped if a flash lands there)
                lifx_set(b, sec['start'], 'A', lv['base'], 1000, 'base')
    if not ballad and allb:
        n = len(allb)
        for i, tb in enumerate(beats):
            sec = sec_at(tb); lab = sec['label']
            if lab == 'quiet' or tb >= dur: continue
            prog = (tb - sec['start']) / max(1e-6, sec['end'] - sec['start'])
            lv = beat_levels(lab, sec['energy'], prog)
            per = beats[i + 1] - tb if i + 1 < len(beats) else period_med
            k = (i - phase) % 4; bar = (i - phase) // 4
            fill = lab == 'build' and sec['end'] - tb <= 4 * per            # last bar of a build: every beat
            if k == 0:
                for b in allb: flash(b, tb, lv['down'], lv['base'], max(0.12, 0.5 * per))
            elif lab == 'chorus' or fill:
                flash(allb[(k - 1) % n], tb, lv['acc'], lv['base'], max(0.12, 0.35 * per))   # flood_1, flood_2, far...
            elif k == 2:
                flash(allb[bar % n], tb, lv['acc'], lv['base'], max(0.12, 0.35 * per))      # verse: beat 3, rotating per bar

    # ---- galaxy
    gname = 'galaxy:' + G['name']; gfr = []
    def gframe(t, rgb, level, tag):
        gfr.append(Cmd(t, nx(), gname, 'obk', dict(cmd=obk_frame(galaxy_pct(rgb, level, G))), tag))
    glevel = lambda E: G['level_min_pct'] + (G['level_max_pct'] - G['level_min_pct']) * E
    lerp = lambda a, b, f: tuple(x + (y - x) * f for x, y in zip(a, b))
    prev = None
    for sec in secs:
        lab, E = sec['label'], sec['energy']
        if ballad or lab == 'quiet':                # breathe A<->B, brightness swells with the section energy
            cyc = G['ballad_breath_s'] if ballad else G['quiet_breath_s']
            t = sec['start']
            while t < sec['end'] - 0.05:
                w = 0.5 + 0.5 * math.sin(2 * math.pi * t / cyc)
                gframe(t, lerp(pair['A'], pair['B'], w), glevel(E) * (0.65 + 0.35 * w), 'breathe')
                t += G['breathe_step_s']
        else:
            lvl = glevel(E)
            frm = prev if prev is not None else lvl
            for f in (0.0, 0.33, 0.67, 1.0):        # ramp to the section level over ~1.2 s
                gframe(sec['start'] + 1.2 * f, pair['B'], frm + (lvl - frm) * f, 'level')
            for tb in bm['downbeats']:
                if sec['start'] <= tb < sec['end']:
                    gframe(tb, pair['B'], min(G['cap_pct'], lvl * G['pulse_gain']), 'pulse')
                    gframe(tb + 0.25, pair['B'], min(G['cap_pct'], lvl * (1 + (G['pulse_gain'] - 1) * 0.4)), 'pulse_decay')
                    gframe(tb + 0.5, pair['B'], lvl, 'pulse_decay')
            prev = lvl
    gfr.sort()
    kept = []                                       # >= min_interval_s between requests; pulses win collisions
    for c in gfr:
        if kept and c.t - kept[-1].t < G['min_interval_s']:
            if c.tag == 'pulse' and kept[-1].tag != 'pulse': kept[-1] = c
            continue
        kept.append(c)
    tl += [c for c in kept if c.t < dur]
    if session_start:
        tl.append(Cmd(-0.001, nx(), gname, 'obk', dict(cmd='stopAllScripts'), 'session'))

    # ---- Hue lamp (via HA): one move per section change, >= min_interval_s apart
    lo, hi = LA['brightness_range']
    want = []
    for sec in secs:
        which = 'A' if sec['label'] == 'quiet' or (ballad and sec['energy'] < 0.3) else 'B'
        bri = int(round((lo * 0.8) if sec['label'] == 'quiet' else lo + (hi - lo) * sec['energy']))
        want.append((sec['start'], tuple(int(round(c * 255)) for c in pair[which]), bri))
    last_t, last_state = -1e9, None
    for i, (t, rgb, bri) in enumerate(want):
        te = max(t, last_t + LA['min_interval_s'])
        if i + 1 < len(want) and want[i + 1][0] <= te: continue    # superseded before it could go out
        if (rgb, bri) == last_state or te >= dur: continue
        tl.append(Cmd(te, nx(), 'lamp', 'lamp', dict(rgb=list(rgb), brightness=bri, transition=LA['transition_s']), 'lamp'))
        last_t, last_state = te, (rgb, bri)

    return enforce_lifx_limits(sorted(tl), cfg)

def enforce_lifx_limits(tl, cfg):
    """Per bulb: flashes >= min_flash_gap_s apart (a too-close flash is dropped with its decay); a base set within
    0.3 s of a flash is dropped (the flash's decay sets the base); at most max_msgs_per_s in any 1 s."""
    L = cfg['lifx']
    drop_f, last_flash, flash_t = set(), {}, {}
    for c in tl:
        if c.dtype == 'lifx' and c.tag == 'flash':
            if c.t - last_flash.get(c.device, -1e9) < L['min_flash_gap_s']: drop_f.add(c.args['fid'])
            else: last_flash[c.device] = c.t; flash_t.setdefault(c.device, []).append(c.t)
    out, win = [], {}
    for c in tl:
        if c.dtype == 'lifx':
            if c.args.get('fid') in drop_f: continue
            if c.tag == 'base' and any(abs(c.t - ft) < 0.3 for ft in flash_t.get(c.device, [])): continue
            w = win.setdefault(c.device, deque())
            while w and c.t - w[0] >= 1.0: w.popleft()
            if len(w) >= L['max_msgs_per_s'] and c.tag in ('flash', 'drift', 'base'):
                if c.tag == 'flash': drop_f.add(c.args['fid'])
                continue
            w.append(c.t)
        out.append(c)
    return out

def neutral_timeline(colour_rgb, cfg, bulbs=None):
    """Stop: fade the floods to plain B and the galaxy to a calm B (HA restores Room Theme after 'stop')."""
    pair = colour_pair(colour_rgb); hs = lifx_hs(pair); L, G = cfg['lifx'], cfg['galaxy']; n = cfg['neutral']; nx = _Seq()
    tl = [Cmd(0.0, nx(), 'lifx:' + b['name'], 'setcolor',
              dict(hsbk=hsbk(*hs['B'], min(L['max_brightness'], n['lifx_brightness'] * b.get('gain', 1.0)), L['kelvin']),
                   duration_ms=int(n['fade_s'] * 1000)), 'neutral')
          for b in L['bulbs'] if bulbs is None or b['name'] in bulbs]
    tl.append(Cmd(0.0, nx(), 'galaxy:' + G['name'], 'obk', dict(cmd=obk_frame(galaxy_pct(pair['B'], n['galaxy_pct'], G))), 'neutral'))
    return tl

def trim_for_offset(tl, song_now, keep_past=0.3):
    """Joining mid-song (resume, re-plan): drop past commands but re-send each device's latest state command now."""
    out, last_state = [], {}
    for c in tl:
        if c.t >= song_now - keep_past: out.append(c)
        elif c.tag in ('base', 'drift', 'level', 'breathe', 'lamp', 'session', 'decay', 'pulse_decay'):
            last_state[(c.device, c.tag == 'session')] = c
    for c in last_state.values():
        out.append(Cmd(song_now, c.seq, c.device, c.op, dict(c.args), c.tag if c.tag != 'decay' else 'base'))
    return sorted(out)

def validate_timeline(tl, cfg):
    """Every safety rule, as a list of violations (empty = OK)."""
    L, G, LA = cfg['lifx'], cfg['galaxy'], cfg['lamp']
    bad, flashes, msgs, lamp_t, gal_t, last_hsbk = [], {}, {}, [], [], {}
    for c in sorted(tl):
        if c.dtype == 'lifx':
            hk = c.args['hsbk']
            if hsbk_is_red(hk): bad.append(f'red LIFX colour {hk} at {c.t:.3f}')
            if hk[2] > L['max_brightness'] * 65535 + 1: bad.append(f'LIFX above cap at {c.t:.3f}')
            if c.tag == 'flash':
                p = flashes.get(c.device)
                if p is not None and c.t - p < L['min_flash_gap_s'] - 1e-9: bad.append(f'{c.device} flashes {c.t - p:.3f}s apart at {c.t:.3f}')
                flashes[c.device] = c.t
            w = msgs.setdefault(c.device, deque()); w.append(c.t)
            while c.t - w[0] >= 1.0: w.popleft()
            if len(w) > L['max_msgs_per_s']: bad.append(f'{c.device} > {L["max_msgs_per_s"]} msgs/s at {c.t:.3f}')
            prev = last_hsbk.get(c.device)
            if prev is not None and not lifx_fade_is_red_free(prev, hk): bad.append(f'{c.device} fade through red at {c.t:.3f}')
            last_hsbk[c.device] = hk
        elif c.dtype == 'galaxy':
            try: check_obk(c.args['cmd'], G['cap_pct'])
            except ValueError as e: bad.append(str(e))
            if gal_t and c.t - gal_t[-1] < G['min_interval_s'] - 1e-9 and c.tag != 'session':
                bad.append(f'galaxy requests {c.t - gal_t[-1]:.3f}s apart at {c.t:.3f}')
            if c.tag != 'session': gal_t.append(c.t)
        elif c.dtype == 'lamp':
            if lamp_t and c.t - lamp_t[-1] < LA['min_interval_s'] - 1e-9: bad.append(f'lamp events {c.t - lamp_t[-1]:.2f}s apart')
            if is_red(tuple(v / 255 for v in c.args['rgb'])): bad.append(f'red lamp {c.args["rgb"]}')
            lamp_t.append(c.t)
    return bad

def lifx_fade_is_red_free(a, b, steps=24):
    """Simulate the bulb's HSBK fade a->b (hue the short way, saturation linear): never red on the way."""
    ha, hb = a[0] / 65535 * 360, b[0] / 65535 * 360
    d = ((hb - ha + 180) % 360) - 180
    for k in range(steps + 1):
        f = k / steps
        h = (ha + d * f) % 360; s = (a[1] + (b[1] - a[1]) * f) / 65535
        if (h < 40 or h > 340) and s > 0.15 + 1e-6: return False
    return True

# ============================================================== transports
def _wall(t): return time.strftime('%H:%M:%S', time.localtime(t)) + f'.{int((t % 1) * 1000):03d}'

def describe(c):
    if c.op == 'setcolor':
        h, s, b, k = c.args['hsbk']
        return f'SetColor(102)   H{h / 65535 * 360:6.1f} S{s / 65535:.2f} B{b / 65535:.2f} K{k} {c.args["duration_ms"]:>5} ms'
    if c.op == 'waveform':
        h, s, b, k = c.args['hsbk']
        return f'SetWaveformOpt(119) {c.args["waveform"]} H{h / 65535 * 360:6.1f} S{s / 65535:.2f} B{b / 65535:.2f} {c.args["period_ms"]} ms'
    if c.op == 'obk': return 'GET /cm?cmnd=' + c.args['cmd']
    if c.op == 'lamp': return 'HA webhook ' + json.dumps(dict(action='lamp', **c.args))
    return repr(c.args)

class LifxTransport:
    """LIFX LAN client. dry=True records/prints the packets instead of sending them."""
    def __init__(self, cfg, dry=True, out=None, source=None, hexdump=False):
        self.L = cfg['lifx']; self.dry = dry; self.out = out; self.hexdump = hexdump
        self.bulbs = {b['name']: b for b in self.L['bulbs']}
        self.source = source if source is not None else random.randint(2, 0xFFFFFFFF)
        self.seq = 0; self.sent = []; self.win = {}; self.sock = None
        if not dry:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); self.sock.setblocking(False)
    def packet(self, c):
        b = self.bulbs[c.device.split(':', 1)[1]]
        self.seq = (self.seq + 1) & 0xFF
        if hsbk_is_red(c.args['hsbk']): raise ValueError('refusing a red LIFX colour')
        if c.op == 'setcolor':
            return set_color_packet(c.args['hsbk'], c.args['duration_ms'], self.source, b.get('serial'), seq=self.seq)
        if c.op == 'waveform':
            return set_waveform_optional_packet(c.args['hsbk'], c.args['period_ms'], waveform=c.args['waveform'],
                                                source=self.source, target=b.get('serial'), seq=self.seq)
        raise ValueError(f'unknown LIFX op {c.op}')
    def send(self, c, now):
        name = c.device.split(':', 1)[1]
        w = self.win.setdefault(name, deque())
        while w and now - w[0] >= 1.0: w.popleft()
        if len(w) >= self.L['max_msgs_per_s']: return False         # hard per-bulb rate guard (HA polls them too)
        pkt = self.packet(c); w.append(now)
        self.sent.append((now, c, pkt))
        if self.dry:
            if self.out: self.out(c, now, pkt.hex() if self.hexdump else None)
        else:
            self.sock.sendto(pkt, (self.bulbs[name]['ip'], self.L['port']))
        return True
    def close(self):
        if self.sock: self.sock.close()

class GalaxyTransport:
    """OpenBeken HTTP client (GET http://<ip>/cm?cmnd=...). Whitelisted commands only; <= 1 request in flight,
    a newer frame replaces a pending one; hard floor of 1/max_rps between requests."""
    def __init__(self, cfg, dry=True, out=None):
        self.G = cfg['galaxy']; self.dry = dry; self.out = out; self.sent = []; self.last = -1e9
        self._busy = False; self._pending = None; self._tasks = set()
    def send(self, c, now):
        check_obk(c.args['cmd'], self.G['cap_pct'])
        if c.tag != 'session' and now - self.last < 1.0 / self.G['max_rps']: return False
        if c.tag != 'session': self.last = now
        url = obk_url(self.G['ip'], c.args['cmd'])
        self.sent.append((now, c, url))
        if self.dry:
            if self.out: self.out(c, now, None)
            return True
        if self._busy: self._pending = url; return True
        t = asyncio.get_running_loop().create_task(self._get(url)); self._tasks.add(t); t.add_done_callback(self._tasks.discard)
        return True
    async def _get(self, url):
        self._busy = True
        try:
            while url:
                try: await asyncio.to_thread(lambda: urllib.request.urlopen(url, timeout=1.5).read())
                except Exception as e: print(f'galaxy: request failed ({type(e).__name__})', file=sys.stderr)
                url, self._pending = self._pending, None
        finally:
            self._busy = False
    def close(self): pass

# ============================================================== Home Assistant (state file + conductor webhook)
def read_secret(path, key):
    """Minimal secrets.yaml reader (key: value). The value is never printed."""
    with open(path) as f:
        for line in f:
            m = re.match(r'^\s*' + re.escape(key) + r'\s*:\s*(.+?)\s*$', line)
            if m: return m.group(1).strip('\'"')
    raise KeyError(key)

class HAClient:
    def __init__(self, base_url, state_path, webhook_id, timeout=2.0):
        self.base, self.state_path, self._wid, self.timeout = base_url.rstrip('/'), state_path, webhook_id, timeout
    def __repr__(self): return f'HAClient({self.base}, webhook=<hidden>)'
    async def get_state(self):
        url = f'{self.base}{self.state_path}?t={int(time.time() * 1000)}'
        raw = await asyncio.to_thread(lambda: urllib.request.urlopen(url, timeout=self.timeout).read())
        return json.loads(raw)
    async def post(self, payload):
        req = urllib.request.Request(f'{self.base}/api/webhook/{self._wid}', data=json.dumps(payload).encode(),
                                     headers={'Content-Type': 'application/json'}, method='POST')
        try:
            await asyncio.to_thread(lambda: urllib.request.urlopen(req, timeout=self.timeout).read())
            return True
        except Exception as e:                       # never echo the URL (it carries the webhook id)
            print(f'HA webhook {payload.get("action")}: failed ({type(e).__name__})', file=sys.stderr); return False

class DryRunHA:
    """Stands in for HA: a scripted/simulated state, webhook posts are printed/recorded."""
    def __init__(self, state=None, out=None):
        self.state = dict(go=False, room_theme=True, allowed=True, conductor=False, sleep_mode=False,
                          galaxy_power=True, bathroom_flood_on=True, updated_ts=time.time())
        self.state.update(state or {}); self.posts = []; self.out = out; self.fail = False
        self.go_on_start = True
    async def get_state(self):
        if self.fail: raise OSError('state unavailable')
        return dict(self.state)
    async def post(self, payload):
        self.posts.append((time.time(), dict(payload)))
        if payload['action'] == 'start' and self.go_on_start and self.state['room_theme'] and self.state['allowed'] \
                and not self.state['sleep_mode']:
            self.state.update(go=True, conductor=True)
        if payload['action'] == 'stop': self.state.update(go=False, conductor=False)
        if self.out and payload['action'] != 'lamp': self.out(None, time.time(), 'HA webhook ' + json.dumps(payload))
        return True

# ============================================================== scheduler
class Scheduler:
    """Sends a timeline against the wall clock. Each command goes out at start_wall + t - latency[device type];
    every wait re-reads the wall clock (so sleeps can't accumulate drift, and nudge() can shift the song).
    Stale flashes (late > max_late_s) are skipped; state-setting commands always go out."""
    DROPPABLE = ('flash', 'pulse')
    def __init__(self, timeline, start_wall, send, latency, max_late_s=0.12, clock=time.time):
        self.start_wall, self.send, self.latency, self.max_late, self.clock = start_wall, send, latency, max_late_s, clock
        self.cmds = sorted(timeline, key=lambda c: c.t - latency.get(c.dtype, 0.0))
        self.skipped = 0; self.lateness = []; self.done = False
    def nudge(self, delta_s): self.start_wall += delta_s
    def due(self, c): return self.start_wall + c.t - self.latency.get(c.dtype, 0.0)
    async def run(self):
        for c in self.cmds:
            while True:
                dt = self.due(c) - self.clock()
                if dt <= 0.0005: break
                await asyncio.sleep(min(dt, 0.25))
            late = self.clock() - self.due(c)
            if late > self.max_late and c.tag in self.DROPPABLE:
                self.skipped += 1; continue
            self.lateness.append(late)
            await self.send(c, self.clock())
        self.done = True

# ============================================================== config
def load_config(path=DEFAULT_CONFIG):
    with open(path) as f: cfg = json.load(f)
    cfg['_path'] = os.path.abspath(path)
    return cfg

def require_live(cfg, config_path):
    """--live needs an explicit config with device IPs/serials and the webhook secret."""
    if not config_path: raise SystemExit('refusing --live: pass --config <file> with the device IPs and serials')
    for b in cfg['lifx']['bulbs']:
        if not b.get('ip') or not re.fullmatch(r'([0-9a-f]{2}:){5}[0-9a-f]{2}', b.get('serial', '')):
            raise SystemExit(f'refusing --live: LIFX {b.get("name")} needs ip and serial (aa:bb:cc:dd:ee:ff)')
    if not cfg['galaxy'].get('ip'): raise SystemExit('refusing --live: galaxy ip missing')
    sec = os.path.join(os.path.dirname(cfg['_path']), cfg['ha']['secrets_file'])
    try: wid = read_secret(sec, cfg['ha']['webhook_secret_key'])
    except (OSError, KeyError): raise SystemExit(f'refusing --live: {cfg["ha"]["webhook_secret_key"]} not found in the secrets file')
    if not wid or wid.startswith('!'): raise SystemExit('refusing --live: empty webhook id')
    return wid

# ============================================================== the Conductor (show integration)
def load_beatmap(stem, beatmap_dir=BEATMAPS):
    p = os.path.join(beatmap_dir, stem + '.json')
    return json.load(open(p)) if os.path.exists(p) else None

class Conductor:
    """One per show process; lives in the show's asyncio loop. Dry-run unless live=True (which needs the config file
    passed explicitly and the webhook secret). No-op whenever HA's Room Theme isn't on/allowed or sleep mode is on."""
    def __init__(self, config_path=None, live=False, *, cfg=None, ha=None, transports=None, out=None,
                 beatmap_dir=BEATMAPS, clock=time.time):
        self.cfg = cfg or load_config(config_path or DEFAULT_CONFIG)
        self.live, self.clock, self.beatmap_dir = live, clock, beatmap_dir
        self.out = out if out is not None else self._print
        if live:
            wid = require_live(self.cfg, config_path)
            H = self.cfg['ha']
            self.ha = ha or HAClient(H['base_url'], H['state_path'], wid)
        else:
            self.ha = ha or DryRunHA(out=self.out)
        self.tx = transports or {'lifx': LifxTransport(self.cfg, dry=not live, out=self.out),
                                 'galaxy': GalaxyTransport(self.cfg, dry=not live, out=self.out)}
        self.state, self.go, self.session = {}, False, False
        self._song = None; self._sched = None; self._song_task = None; self._grace = None; self._loops = []
        self._fails = 0; self._bulbset = None; self._first_song = True; self.log_lines = []
        self.start_wall = None

    def _print(self, c, now, extra):
        song = (now - self.start_wall) if self.start_wall else 0.0
        line = (f'[{_wall(now)} song {song:+8.3f}] ' + (f'{c.device:<22} {describe(c)}  [{c.tag}]' if c else extra)
                + (f'\n      {extra}' if c and extra else ''))
        print(line, flush=True)

    def _log(self, msg): self.log_lines.append(msg); print(f'conductor: {msg}', file=sys.stderr, flush=True)

    # ---------------- gates
    def _active_bulbs(self):
        return tuple(b['name'] for b in self.cfg['lifx']['bulbs']
                     if not b.get('requires_state') or bool(self.state.get(b['requires_state'])))
    def allowed(self, c):
        if not (self.session and self.go): return False
        if c.dtype == 'lifx':
            b = next(b for b in self.cfg['lifx']['bulbs'] if 'lifx:' + b['name'] == c.device)
            return not b.get('requires_state') or bool(self.state.get(b['requires_state']))
        if c.dtype == 'galaxy':
            k = self.cfg['galaxy'].get('requires_state')
            return not k or bool(self.state.get(k))
        return True

    async def _send(self, c, now):
        if not self.allowed(c): return
        if c.dtype == 'lamp':
            if self.out and not self.live: self.out(c, now, None)
            t = asyncio.get_running_loop().create_task(self.ha.post(dict(action='lamp', **c.args)))
            self._loops.append(t); return
        try:
            self.tx[c.dtype].send(c, now)
        except (ValueError, OSError) as e:          # a refused (unsafe) or failed command never stops the song
            self._log(f'{c.device}: not sent ({e})')

    # ---------------- HA session
    async def _fetch(self):
        try:
            st = await self.ha.get_state(); self._fails = 0; return st
        except Exception as e:
            self._fails += 1; self._log(f'state read failed ({type(e).__name__}) x{self._fails}'); return None

    async def _open_session(self):
        st = await self._fetch()
        if not st or not st.get('room_theme') or not st.get('allowed') or st.get('sleep_mode'):
            self._log('Room Theme off / not allowed / sleep: staying idle'); return False
        await self.ha.post({'action': 'start'})
        H = self.cfg['ha']; deadline = self.clock() + H['start_timeout_s']
        while self.clock() < deadline:
            st = await self._fetch()
            if st and st.get('go'):
                self.state, self.go, self.session, self._first_song = st, True, True, True
                self._loops = [asyncio.get_running_loop().create_task(self._poll_loop()),
                               asyncio.get_running_loop().create_task(self._heartbeat_loop())]
                return True
            await asyncio.sleep(0.2)
        self._log('HA did not give go after start: staying idle'); await self.ha.post({'action': 'stop'})
        return False

    async def _poll_loop(self):
        H = self.cfg['ha']
        while self.session:
            await asyncio.sleep(H['poll_s'])
            st = await self._fetch()
            if st is None:
                if self._fails >= H['fail_closed_after']: self._cut('state unavailable'); return
                continue
            self.state = st
            if not st.get('go'): self._cut('go=false'); return
            if self._song and self._active_bulbs() != self._bulbset: self._replan()

    async def _heartbeat_loop(self):
        while self.session:
            await asyncio.sleep(self.cfg['ha']['heartbeat_s'])
            if self.session: await self.ha.post({'action': 'heartbeat'})

    def _cut(self, why):
        """HA said stop (or can't be read): silence at once, leave every device alone, no ramp."""
        self._log(f'cut: {why}; leaving the lights to HA')
        self.go = False; self.session = False
        for t in (self._song_task, self._grace):
            if t: t.cancel()
        me = asyncio.current_task()
        for t in self._loops:
            if t is not me: t.cancel()
        self._song = self._sched = self._song_task = self._grace = None; self._loops = []

    async def _end_session(self):
        if self.session:
            self.session = False
            for t in self._loops: t.cancel()
            self._loops = []
            await self.ha.post({'action': 'stop'})
        self.go = False

    # ---------------- songs
    def _plan(self, song_now):
        bm, colour = self._song
        self._bulbset = self._active_bulbs()
        tl = build_timeline(bm, colour, self.cfg, bulbs=self._bulbset, session_start=self._first_song)
        self._first_song = False
        return trim_for_offset(tl, song_now) if song_now > 0 else tl

    def _run(self, tl):
        if self._song_task: self._song_task.cancel()
        self._sched = Scheduler(tl, self.start_wall, self._send, self.cfg['latency_s'], clock=self.clock)
        self._song_task = asyncio.get_running_loop().create_task(self._sched.run())

    def _replan(self):
        """A flood joined/left (bathroom_flood_on changed): rebuild the rotation from now on."""
        self._log(f'floods now {self._active_bulbs()}: re-planning')
        self._run(self._plan(self.clock() - self.start_wall + 0.2))

    async def start_song(self, stem, start_wall_time, colour_rgb=None):
        """start_wall_time: wall clock (time.time()) at which song position 0 is heard (a resume at offset x passes
        heard_time - x). Returns True if the conductor is running this song."""
        if self._grace: self._grace.cancel(); self._grace = None
        if self._song_task: self._song_task.cancel(); self._song_task = None
        bm = load_beatmap(stem, self.beatmap_dir)
        if bm is None: self._log(f'no beat map for {stem}'); return False
        if not self.session and not await self._open_session(): return False
        self._song = (bm, colour_rgb or bm.get('colour_rgb')); self.start_wall = start_wall_time
        self._run(self._plan(self.clock() - start_wall_time))
        return True

    async def stop_song(self, ramp=True):
        """Song over (or paused/skipped): fade to neutral, then end the HA session after stop_grace_s unless
        another song starts."""
        if self._song_task: self._song_task.cancel(); self._song_task = None
        song, self._song = self._song, None
        if self.session and self.go and ramp and song:
            now = self.clock()
            for c in neutral_timeline(song[1], self.cfg, self._active_bulbs()):
                await self._send(c, now)
        if self.session and not self._grace:
            self._grace = asyncio.get_running_loop().create_task(self._grace_then_end())

    async def _grace_then_end(self):
        try:
            await asyncio.sleep(self.cfg['ha']['stop_grace_s'])
            self._grace = None
            await self._end_session()
        except asyncio.CancelledError:
            pass

    async def close(self):
        await self.stop_song()
        if self._grace: self._grace.cancel(); self._grace = None
        await self._end_session()
        for t in self.tx.values(): t.close()

# ============================================================== CLI
def _print_line(c, start_wall):
    print(f'+{c.t:8.3f}s  {_wall(start_wall + c.t)}  {c.device:<22} {describe(c)}  [{c.tag}]')

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('stem', nargs='?')
    ap.add_argument('--config', help='config file (required for --live)')
    ap.add_argument('--from', dest='t0', type=float, default=0.0); ap.add_argument('--to', dest='t1', type=float, default=None)
    ap.add_argument('--colour', help='r,g,b 0..1 (default: the manifest colour)')
    ap.add_argument('--no-bathroom', action='store_true', help='plan as if bathroom_flood_on were false')
    ap.add_argument('--hex', action='store_true', help='print LIFX packet bytes / OBK URLs')
    ap.add_argument('--realtime', action='store_true', help='run the asyncio scheduler (dry-run transports)')
    ap.add_argument('--go-false-at', type=float, help='(--realtime) simulate HA cutting go at this song time')
    ap.add_argument('--check-all', action='store_true', help='validate every beat map timeline against the safety rules')
    ap.add_argument('--live', action='store_true', help='SEND to the real devices (needs --config and the webhook secret)')
    a = ap.parse_args(argv)
    cfg = load_config(a.config or DEFAULT_CONFIG)
    if a.live:
        require_live(cfg, a.config)                 # raises SystemExit with the reason
    if a.check_all:
        bad_total = 0
        for fn in sorted(os.listdir(BEATMAPS)):
            if not fn.endswith('.json'): continue
            bm = json.load(open(os.path.join(BEATMAPS, fn)))
            for bulbs in (None, ('flood_1', 'flood_2')):
                tl = build_timeline(bm, None, cfg, bulbs=bulbs)
                bad = validate_timeline(tl, cfg); bad_total += len(bad)
                if bulbs is None:
                    n = {k: sum(1 for c in tl if c.dtype == k) for k in ('lifx', 'galaxy', 'lamp')}
                    fl = sum(1 for c in tl if c.tag == 'flash')
                    print(f'{fn[:-5]:<20} {bm["mode"]:<6} lifx {n["lifx"]:>4} (flashes {fl:>4})  galaxy {n["galaxy"]:>4}  '
                          f'lamp {n["lamp"]:>2}  violations {len(bad)}' + (f'  e.g. {bad[0]}' if bad else ''))
        print('ALL OK' if not bad_total else f'{bad_total} violations'); return 1 if bad_total else 0
    if not a.stem: ap.error('STEM required')
    bm = load_beatmap(a.stem)
    if bm is None: ap.error(f'no beat map {a.stem}')
    colour = [float(v) for v in a.colour.split(',')] if a.colour else None
    if not a.realtime and not a.live:
        start = time.time() + 2.0
        bulbs = ('flood_1', 'flood_2') if a.no_bathroom else None
        tl = build_timeline(bm, colour, cfg, bulbs=bulbs)
        tx = {'lifx': LifxTransport(cfg, dry=True, source=0x2A), 'galaxy': GalaxyTransport(cfg, dry=True)}
        pair = colour_pair(colour or bm.get('colour_rgb'))
        print(f'# {bm["title"]}: {bm["tempo_bpm"]} BPM, mode {bm["mode"]} (confidence {bm["confidence"]} {bm["confidence_label"]}); '
              f'B={tuple(round(v, 2) for v in pair["B"])} A={tuple(round(v, 2) for v in pair["A"])}x0.45; DRY RUN (nothing sent)')
        for c in tl:
            if c.t < a.t0 or (a.t1 is not None and c.t > a.t1): continue
            _print_line(c, start)
            if a.hex:
                print('      ' + (tx['lifx'].packet(c).hex() if c.dtype == 'lifx' else obk_url(cfg['galaxy']['ip'], c.args['cmd'])
                                  if c.dtype == 'galaxy' else '(HA webhook)'))
        bad = validate_timeline(tl, cfg)
        print(f'# {len(tl)} commands, safety check: ' + ('OK' if not bad else f'{len(bad)} violations: {bad[:3]}'))
        return 0

    async def run():
        cond = Conductor(a.config, live=a.live)
        if not a.live:
            cond.ha.state['bathroom_flood_on'] = not a.no_bathroom
        start = time.time() + 1.0 - a.t0
        ok = await cond.start_song(a.stem, start, colour)
        if not ok: print('conductor idle (Room Theme off / not allowed / no go)'); return 1
        end = start + (a.t1 if a.t1 is not None else bm['duration_s'])
        try:
            while time.time() < end and cond._song_task and not cond._song_task.done():
                if a.go_false_at is not None and not a.live and time.time() - start >= a.go_false_at:
                    cond.ha.state['go'] = False; a.go_false_at = None
                await asyncio.sleep(0.05)
            await cond.stop_song()
            if cond._sched and cond._sched.lateness:
                lt = sorted(cond._sched.lateness)
                print(f'# scheduler lateness: median {1000 * lt[len(lt) // 2]:.1f} ms, max {1000 * lt[-1]:.1f} ms, '
                      f'skipped {cond._sched.skipped}', file=sys.stderr)
        finally:
            await cond.close()
        return 0
    return asyncio.run(run())

if __name__ == '__main__':
    sys.exit(main())
