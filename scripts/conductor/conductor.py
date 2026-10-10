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
import argparse, asyncio, bisect, colorsys, inspect, json, math, os, random, re, socket, struct, sys, time
import urllib.parse, urllib.request
from collections import deque
from dataclasses import dataclass, field

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
BEATMAPS = os.environ.get('CONDUCTOR_BEATMAPS') or os.path.join(ROOT, 'extracted', 'sounds', 'beatmaps')
DEFAULT_CONFIG = os.path.join(HERE, 'config.json')   # your devices (git-ignored); the example is used until you copy it
if not os.path.exists(DEFAULT_CONFIG): DEFAULT_CONFIG = os.path.join(HERE, 'config.example.json')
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

# ============================================================== palettes
WHITEISH = (0.8, 0.8, 0.8)

def make_palette(colour=None, palette=None):
    """A palette = 2-4 never-red colours. `palette` (list of rgb) wins; a single colour becomes [B, B-toward-blue]
    (the v1 A/B pair). Every colour is re-checked (red -> pink) and duplicates are dropped."""
    if colour is not None and len(colour) and isinstance(colour[0], (list, tuple)):
        palette, colour = colour, None
    if palette:
        cols = [never_red(c) for c in palette]
    else:
        p = colour_pair(colour); cols = [p['B'], p['A']]
    out = []
    for c in cols:
        if not any(max(abs(a - b) for a, b in zip(c, o)) < 0.02 for o in out): out.append(tuple(c))
    if len(out) == 1: out.append(colour_pair(out[0])['A'])
    return out

def vividness(rgb):
    _, s, v = colorsys.rgb_to_hsv(*rgb); return s * v

def section_leads(secs, pal):
    """Lead palette index per section: rotates at every section boundary; a chorus takes the most vivid colour."""
    best = max(range(len(pal)), key=lambda i: vividness(pal[i]))
    return [best if s['label'] == 'chorus' else k % len(pal) for k, s in enumerate(secs)]

def _lin(c): return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
def _enc(c): return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055

def rgb_fade_is_red_free(a, b, linear_light=False, steps=20):
    """A straight RGB fade a->b (ESPHome/OBK duty space; linear_light=True ~ Hue's xy line) never looks red."""
    for k in range(steps + 1):
        f = k / steps
        if linear_light:
            c = tuple(_enc(_lin(x) + (_lin(y) - _lin(x)) * f) for x, y in zip(a, b))
        else:
            c = tuple(x + (y - x) * f for x, y in zip(a, b))
        if is_red(c): return False
    return True

def safe_mix(a, b, f):
    """Colour a fraction f of the way from a to b without passing red (via a pale grey if the direct mix would)."""
    lerp = lambda x, y, g: tuple(p + (q - p) * g for p, q in zip(x, y))
    if rgb_fade_is_red_free(a, b): return desat_red(lerp(a, b, f))
    return desat_red(lerp(a, WHITEISH, 2 * f) if f < 0.5 else lerp(WHITEISH, b, 2 * f - 1))

# ============================================================== timeline
@dataclass(order=True)
class Cmd:
    t: float                                   # song time (s) the command should take effect
    seq: int
    device: str = field(compare=False)         # 'lifx:<name>' | 'galaxy:<name>' | 'lamp' | 'hatch'
    op: str = field(compare=False)             # 'setcolor' | 'waveform' | 'obk' | 'lamp' | 'hatch'
    args: dict = field(compare=False, default_factory=dict)
    tag: str = field(compare=False, default='')   # flash | decay | base | drift | leg | jump | pulse | level | lamp | hatch | session
    @property
    def dtype(self): return self.device.split(':')[0]

class _Seq:
    def __init__(self, start=0): self.n = start
    def __call__(self): self.n += 1; return self.n

def section_finder(secs):
    starts = [s['start'] for s in secs]
    def at(t):
        i = max(0, bisect.bisect_right(starts, t) - 1)
        return i, secs[i]
    return at

def beat_levels(label, E, prog):
    verse = dict(base=0.35 + 0.25 * E, down=0.45 + 0.25 * E, acc=0.32 + 0.18 * E)
    chorus = dict(base=0.50 + 0.30 * E, down=0.62 + 0.18 * E, acc=0.48 + 0.20 * E)
    if label == 'chorus': return chorus
    if label == 'build': return {k: verse[k] + (chorus[k] - verse[k]) * prog for k in verse}
    return verse

BASE_STRENGTH = 0.45      # the resting colour between flashes sits at 45 % of the flash level (v1's "A at 45 %")
PEAK_DESAT = 0.8          # flash peaks: the flood's own colour, brighter and slightly desaturated

def build_timeline(bm, colour_rgb=None, cfg=None, bulbs=None, session_start=True, palette=None):
    """Pure function: beat map -> sorted list of Cmd (song time). `colour_rgb` may be one colour or a palette (list);
    `palette` overrides; default = the beat map's palette, else its colour. `bulbs` = names of the LIFX floods in use
    (default: all in the config), in rotation order."""
    cfg = cfg or load_config(DEFAULT_CONFIG)
    L, G, LA = cfg['lifx'], cfg['galaxy'], cfg['lamp']
    pal = make_palette(colour_rgb if colour_rgb is not None else bm.get('colour_rgb'),
                       palette if palette is not None else (None if colour_rgb is not None else bm.get('palette')))
    n = len(pal)
    cap = L['max_brightness']; kel = L['kelvin']
    allb = [b for b in L['bulbs'] if bulbs is None or b['name'] in bulbs]
    secs = bm['sections'] or [dict(start=0.0, end=bm['duration_s'], energy=0.5, label='verse')]
    lead = section_leads(secs, pal)
    sec_at = section_finder(secs)
    dur = bm['duration_s']
    ballad = bm.get('mode') == 'ballad' or bm.get('confidence_label') == 'low'
    nx = _Seq(); tl = []

    def colour_of(k, j, r):                       # flood j in section k after r rotation steps
        return pal[(lead[k] + j + r) % n]

    def lifx_set(b, t, rgb, bri, dur_ms, tag, fid=None, desat=1.0):
        h, s, _ = colorsys.rgb_to_hsv(*rgb)
        bri = min(cap, bri * b.get('gain', 1.0))
        tl.append(Cmd(t + b.get('delay_s', 0.0), nx(), 'lifx:' + b['name'], 'setcolor',
                      dict(hsbk=hsbk(h * 360, s * desat, bri, kel), duration_ms=int(dur_ms), fid=fid), tag))

    fid = [0]
    def flash(b, tb, rgb, peak, base, decay_s):
        """Up to a brighter, slightly desaturated peak of the flood's colour on the beat, back down over decay_s."""
        fid[0] += 1; atk = L['attack_s']
        lifx_set(b, tb - atk, rgb, peak, atk * 1000, 'flash', fid[0], desat=PEAK_DESAT)
        lifx_set(b, tb, rgb, base * BASE_STRENGTH, decay_s * 1000, 'decay', fid[0])

    beats = bm['beats']; phase = bm.get('downbeat_phase', 0)
    period_med = (60.0 / bm['tempo_bpm']) if bm.get('tempo_bpm') else 0.5

    # ---- LIFX
    for k, sec in enumerate(secs):
        lab, E = sec['label'], sec['energy']
        if ballad or lab == 'quiet':              # slow cross-fades through the palette, floods offset
            q = (0.20 + 0.40 * E) if ballad else (0.20 + 0.25 * E)
            step = L['ballad_crossfade_s'] if ballad else max(4.0, min(8.0, 8 * period_med))
            t, m = sec['start'], 0
            while t < sec['end'] - 0.5:
                d = min(step, sec['end'] - t)
                for j, b in enumerate(allb):
                    swell = 1.0 if (m + j) % 2 == 0 else 0.6
                    lifx_set(b, t, colour_of(k, j, m), q * swell, d * 1000, 'drift')
                t += step; m += 1
        else:
            lv = beat_levels(lab, E, 0.0)
            for j, b in enumerate(allb):           # resting colours at the section start
                lifx_set(b, sec['start'], colour_of(k, j, 0), lv['base'] * BASE_STRENGTH, 1000, 'base')
    if not ballad and allb:
        nb = len(allb); rot = {}
        for i, tb in enumerate(beats):
            k, sec = sec_at(tb); lab = sec['label']
            if lab == 'quiet' or tb >= dur: continue
            prog = (tb - sec['start']) / max(1e-6, sec['end'] - sec['start'])
            lv = beat_levels(lab, sec['energy'], prog)
            per = beats[i + 1] - tb if i + 1 < len(beats) else period_med
            kk = (i - phase) % 4; bar = (i - phase) // 4
            if kk == 0: rot[k] = rot.get(k, 0) + 1                        # downbeat: colours move one flood along
            r = rot.get(k, 0)
            fill = lab == 'build' and sec['end'] - tb <= 4 * per            # last bar of a build: every beat
            if kk == 0:
                for j, b in enumerate(allb): flash(b, tb, colour_of(k, j, r), lv['down'], lv['base'], max(0.12, 0.5 * per))
            elif lab == 'chorus' or fill:
                j = (kk - 1) % nb                                             # flood_1, flood_2, far...
                flash(allb[j], tb, colour_of(k, j, r), lv['acc'], lv['base'], max(0.12, 0.35 * per))
            elif kk == 2:
                j = bar % nb                                                  # verse: beat 3, rotating per bar
                flash(allb[j], tb, colour_of(k, j, r), lv['acc'], lv['base'], max(0.12, 0.35 * per))

    # ---- galaxy: hue = the section's lead, drifting toward the next palette colour; pulse on downbeats
    gname = 'galaxy:' + G['name']; gfr = []
    def gframe(t, rgb, level, tag):
        gfr.append(Cmd(t, nx(), gname, 'obk', dict(cmd=obk_frame(galaxy_pct(rgb, level, G))), tag))
    glevel = lambda E: G['level_min_pct'] + (G['level_max_pct'] - G['level_min_pct']) * E
    def gcol(k, t):
        s = secs[k]; f = (t - s['start']) / max(1e-6, s['end'] - s['start'])
        return safe_mix(pal[lead[k]], pal[(lead[k] + 1) % n], max(0.0, min(1.0, f)))
    prev = None
    for k, sec in enumerate(secs):
        lab, E = sec['label'], sec['energy']
        if ballad or lab == 'quiet':
            cyc = G['ballad_breath_s'] if ballad else G['quiet_breath_s']
            t = sec['start']
            while t < sec['end'] - 0.05:
                w = 0.5 + 0.5 * math.sin(2 * math.pi * t / cyc)
                gframe(t, gcol(k, t), glevel(E) * (0.65 + 0.35 * w), 'breathe')
                t += G['breathe_step_s']
            prev = None
        else:
            lvl = glevel(E)
            frm = prev if prev is not None else lvl
            for f in (0.0, 0.33, 0.67, 1.0):        # ramp to the section level over ~1.2 s
                t = sec['start'] + 1.2 * f; gframe(t, gcol(k, t), frm + (lvl - frm) * f, 'level')
            t = sec['start'] + 2.0
            while t < sec['end'] - 0.2:              # hue drift frames between pulses
                gframe(t, gcol(k, t), lvl, 'drift'); t += G['drift_step_s']
            for tb in bm['downbeats']:
                if sec['start'] <= tb < sec['end']:
                    c = gcol(k, tb)
                    gframe(tb, c, min(G['cap_pct'], lvl * G['pulse_gain']), 'pulse')
                    gframe(tb + 0.25, c, min(G['cap_pct'], lvl * (1 + (G['pulse_gain'] - 1) * 0.4)), 'pulse_decay')
                    gframe(tb + 0.5, c, lvl, 'pulse_decay')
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

    # ---- Hue lamp (via HA) and the Hatch's own light (callback): the section's lead colour, spaced out
    lo, hi = LA['brightness_range']
    want = [(s['start'], pal[lead[k]], int(round((lo * 0.8) if s['label'] == 'quiet' else lo + (hi - lo) * s['energy'])))
            for k, s in enumerate(secs)]
    def spaced(items, gap):
        out, last_t, last = [], -1e9, None
        for i, (t, rgb, bri) in enumerate(items):
            te = max(t, last_t + gap)
            if i + 1 < len(items) and items[i + 1][0] <= te: continue      # superseded before it could go out
            if (rgb, bri) == last or te >= dur: continue
            out.append((te, rgb, bri, last)); last_t, last = te, (rgb, bri)
        return out
    for te, rgb, bri, last in spaced(want, LA['min_interval_s']):
        # Hue fades along a straight xy line (= linear-light RGB); if that would look red, cut instead of fading
        tr = LA['transition_s'] if last is None or rgb_fade_is_red_free(last[0], rgb, linear_light=True) else 0.0
        tl.append(Cmd(te, nx(), 'lamp', 'lamp', dict(rgb=[int(round(c * 255)) for c in rgb], brightness=bri, transition=tr), 'lamp'))
    for te, rgb, _, last in spaced([(t, rgb, 0) for t, rgb, _ in want], cfg['hatch']['min_interval_s']):
        tl.append(Cmd(te, nx(), 'hatch', 'hatch', dict(
            rgb=[round(c, 3) for c in rgb], fade_ok=last is None or rgb_fade_is_red_free(last[0], rgb)), 'hatch'))

    # a resting colour set within 0.3 s of a flash on the same flood is redundant (the decay sets it)
    fl = {}
    for c in tl:
        if c.dtype == 'lifx' and c.tag == 'flash': fl.setdefault(c.device, []).append(c.t)
    tl = [c for c in tl if not (c.dtype == 'lifx' and c.tag == 'base' and any(abs(c.t - f) < 0.3 for f in fl.get(c.device, [])))]
    tl = fix_red_fades(sorted(tl), cfg, nx)
    return enforce_lifx_limits(tl, cfg)

# ---------------------------------------------------------------- LIFX fade simulation (never red, ever)
def hsbk_lerp(a, b, f):
    d = (((b[0] - a[0]) / 65535 * 360 + 180) % 360) - 180
    return (int(round(((a[0] / 65535 * 360 + d * f) % 360) / 360 * 65535)) % 65536,
            int(round(a[1] + (b[1] - a[1]) * f)), int(round(a[2] + (b[2] - a[2]) * f)), b[3])

class LifxSim:
    """What a bulb shows over time: each SetColor fades from the *current* (possibly mid-fade) colour, hue the
    short way round, saturation/brightness linearly; duration 0 = an instant jump."""
    def __init__(self): self.f = self.to = None; self.t0 = 0.0; self.d = 0.0
    def at(self, t):
        if self.to is None: return None
        if self.d <= 0 or t >= self.t0 + self.d: return self.to
        return hsbk_lerp(self.f, self.to, max(0.0, (t - self.t0) / self.d))
    def set(self, t, target, dur_s):
        cur = self.at(t); self.f = cur if cur is not None else target; self.to = target; self.t0 = t; self.d = dur_s

def lifx_fade_is_red_free(a, b, steps=24):
    """Simulate the bulb's HSBK fade a->b (hue the short way, saturation linear): never red on the way."""
    ha, hb = a[0] / 65535 * 360, b[0] / 65535 * 360
    d = ((hb - ha + 180) % 360) - 180
    for k in range(steps + 1):
        f = k / steps
        h = (ha + d * f) % 360; s = (a[1] + (b[1] - a[1]) * f) / 65535
        if (h < 40 or h > 340) and s > 0.15 + 1e-6: return False
    return True

def _fade_ok(cur, tgt, dur_s): return cur is None or dur_s <= 0 or lifx_fade_is_red_free(cur, tgt)

PALE = int(0.12 * 65535)

def fix_red_fades(tl, cfg, nx):
    """Per flood, simulate what it shows twice: with every command, and with every flash skipped (the scheduler
    drops late flashes). Each bulb's first command gets a 0 ms 'jump' to its hue while dim (the starting colour is
    whatever HA left). A fade that would pass through red becomes, if it is a long fade, three legs via a pale
    version of the colours (pale = saturation 0.12, below the red threshold), else a 0 ms jump to the new hue
    while dim, followed by the original fade (then only brightness changes)."""
    dim = int(cfg['lifx']['jump_brightness'] * 65535)
    lifx = {}
    for c in tl:
        if c.dtype == 'lifx': lifx.setdefault(c.device, []).append(c)
    out = [c for c in tl if c.dtype != 'lifx']
    for dev, cmds in lifx.items():
        A, B = LifxSim(), LifxSim()
        def apply(c):
            d = c.args['duration_ms'] / 1000
            A.set(c.t, c.args['hsbk'], d)
            if c.tag != 'flash': B.set(c.t, c.args['hsbk'], d)
            out.append(c)
        decay = {c.args['fid']: c for c in cmds if c.tag == 'decay'}
        def ok(c):
            d = c.args['duration_ms'] / 1000
            if c.tag == 'flash':             # if the flash is skipped, its decay fades from the old colour instead
                dc = decay.get(c.args['fid'])
                return _fade_ok(A.at(c.t), c.args['hsbk'], d) and (dc is None or _fade_ok(B.at(c.t), dc.args['hsbk'], dc.args['duration_ms'] / 1000))
            return _fade_ok(A.at(c.t), c.args['hsbk'], d) and _fade_ok(B.at(c.t), c.args['hsbk'], d)
        def jump(c):
            h, s, b, k = c.args['hsbk']
            return Cmd(c.t - 0.002, nx(), dev, 'setcolor', dict(hsbk=(h, s, min(b, dim), k), duration_ms=0), 'jump')
        for i, c in enumerate(cmds):
            if i == 0:
                apply(jump(c)); apply(c); continue
            if ok(c):
                apply(c); continue
            d = c.args['duration_ms'] / 1000
            nxt = cmds[i + 1].t if i + 1 < len(cmds) else c.t + d
            span = min(d, nxt - c.t)
            if c.tag in ('drift', 'base') and span >= 0.9:
                cur = A.at(c.t); tgt = c.args['hsbk']; bm_ = (cur[2] + tgt[2]) // 2
                legs = [Cmd(c.t, nx(), dev, 'setcolor', dict(hsbk=(cur[0], min(cur[1], PALE), bm_, tgt[3]), duration_ms=int(span / 3 * 1000)), 'leg'),
                        Cmd(c.t + span / 3, nx(), dev, 'setcolor', dict(hsbk=(tgt[0], min(tgt[1], PALE), bm_, tgt[3]), duration_ms=int(span / 3 * 1000)), 'leg'),
                        Cmd(c.t + 2 * span / 3, c.seq, dev, 'setcolor', dict(c.args, duration_ms=int(span / 3 * 1000)), c.tag)]
                saveA, saveB = (A.f, A.to, A.t0, A.d), (B.f, B.to, B.t0, B.d)
                good, applied = True, []
                for lg in legs:
                    if not ok(lg): good = False; break
                    d2 = lg.args['duration_ms'] / 1000; A.set(lg.t, lg.args['hsbk'], d2); B.set(lg.t, lg.args['hsbk'], d2); applied.append(lg)
                if good:
                    out.extend(applied); continue
                A.f, A.to, A.t0, A.d = saveA; B.f, B.to, B.t0, B.d = saveB
            apply(jump(c)); apply(c)
    return sorted(out)

def enforce_lifx_limits(tl, cfg):
    """Per bulb: flashes >= min_flash_gap_s apart, at most max_msgs_per_s in any 1 s. Only flashes are ever dropped
    (their decay then is a plain fade), so the never-red fade plan, made for 'flash skipped' too, still holds."""
    L = cfg['lifx']
    drop_f, last_flash = set(), {}
    for c in tl:
        if c.dtype == 'lifx' and c.tag == 'flash':
            if c.t - last_flash.get(c.device, -1e9) < L['min_flash_gap_s']: drop_f.add(c.args['fid'])
            else: last_flash[c.device] = c.t
    # message budget: drop the flashes that would push a bulb over the per-second limit
    for _ in range(3):
        win, over = {}, set()
        for c in tl:
            if c.dtype != 'lifx' or (c.tag == 'flash' and c.args['fid'] in drop_f): continue
            w = win.setdefault(c.device, deque())
            while w and c.t - w[0] >= 1.0: w.popleft()
            if len(w) >= L['max_msgs_per_s'] and c.tag == 'flash': over.add(c.args['fid']); continue
            w.append(c.t)
        if not over: break
        drop_f |= over
    return [c for c in tl if not (c.dtype == 'lifx' and c.tag == 'flash' and c.args['fid'] in drop_f)]

def current_colours(tl, song_now):
    """Each device's latest planned colour at song_now (hsbk for floods, rgb for the galaxy frame string)."""
    cur = {}
    for c in sorted(tl):
        if c.t > song_now: break
        if c.dtype == 'lifx' and c.tag != 'flash': cur[c.device] = c.args['hsbk']
    return cur

def neutral_timeline(tl, song_now, palette, cfg, bulbs=None):
    """Stop: each flood fades to its *current* planned colour at a calm brightness (same hue, so no red sweep);
    the galaxy goes to the palette's first colour at a calm level. HA restores Room Theme after 'stop'."""
    L, G, n = cfg['lifx'], cfg['galaxy'], cfg['neutral']; nx = _Seq()
    cur = current_colours(tl, song_now) if tl else {}
    out = []
    for b in L['bulbs']:
        dev = 'lifx:' + b['name']
        if (bulbs is not None and b['name'] not in bulbs) or dev not in cur: continue
        h, s, _, k = cur[dev]
        out.append(Cmd(0.0, nx(), dev, 'setcolor', dict(hsbk=(h, s, int(min(L['max_brightness'], n['lifx_brightness'] * b.get('gain', 1.0)) * 65535), k),
                                                         duration_ms=int(n['fade_s'] * 1000)), 'neutral'))
    pal = make_palette(palette)
    out.append(Cmd(0.0, nx(), 'galaxy:' + G['name'], 'obk', dict(cmd=obk_frame(galaxy_pct(pal[0], n['galaxy_pct'], G))), 'neutral'))
    return out

def trim_for_offset(tl, song_now, cfg=None, keep_past=0.3):
    """Joining mid-song (resume, re-plan): drop past commands but re-send each device's latest state now. For a
    flood (whose colour we don't know) the re-sent state is preceded by a 0 ms jump to its hue while dim."""
    dim = int((cfg or {}).get('lifx', {}).get('jump_brightness', 0.15) * 65535)
    out, last_state = [], {}
    for c in tl:
        if c.t >= song_now - keep_past: out.append(c)
        elif c.tag in ('base', 'drift', 'leg', 'level', 'breathe', 'lamp', 'hatch', 'session', 'decay', 'pulse_decay', 'jump'):
            last_state[(c.device, c.tag == 'session')] = c
    first_kept = {}
    for c in out:
        first_kept.setdefault(c.device, c)
    for c in last_state.values():
        tag = 'base' if c.tag in ('decay', 'leg', 'jump') else c.tag
        if c.dtype == 'lifx':
            h, s, b, k = c.args['hsbk']
            out.append(Cmd(song_now - 0.002, c.seq, c.device, 'setcolor', dict(hsbk=(h, s, min(b, dim), k), duration_ms=0), 'jump'))
            fk = first_kept.get(c.device)
            if fk is not None and fk.t < song_now + 0.3:
                continue                                   # a fresh command follows right away
            out.append(Cmd(song_now, c.seq, c.device, c.op, dict(c.args, duration_ms=min(c.args['duration_ms'], 1000)), tag))
        else:
            fk = first_kept.get(c.device)
            gap = {'galaxy': (cfg or {}).get('galaxy', {}).get('min_interval_s', 0.2),
                   'lamp': (cfg or {}).get('lamp', {}).get('min_interval_s', 5.0),
                   'hatch': (cfg or {}).get('hatch', {}).get('min_interval_s', 4.0)}.get(c.dtype, 0.0)
            if tag != 'session' and fk is not None and fk.t - song_now < gap:
                continue                                   # the next one is due soon anyway; keep the spacing
            out.append(Cmd(song_now, c.seq, c.device, c.op, dict(c.args), tag))
    # floods whose first kept command is a fresh one (no past state) also start from an unknown colour
    jumped = {c.device for c in out if c.tag == 'jump' and c.t <= song_now}
    for dev, c in first_kept.items():
        if c.dtype == 'lifx' and dev not in jumped:
            h, s, b, k = c.args['hsbk']
            out.append(Cmd(c.t - 0.002, c.seq, dev, 'setcolor', dict(hsbk=(h, s, min(b, dim), k), duration_ms=0), 'jump'))
    return sorted(out)

def validate_timeline(tl, cfg):
    """Every safety rule, as a list of violations (empty = OK)."""
    L, G, LA = cfg['lifx'], cfg['galaxy'], cfg['lamp']
    bad, flashes, msgs, lamp_t, hatch_t, gal_t, simA, simB = [], {}, {}, [], [], [], {}, {}
    for c in sorted(tl):
        if c.dtype == 'lifx':
            hk = c.args['hsbk']; d = c.args['duration_ms'] / 1000
            if hsbk_is_red(hk): bad.append(f'red LIFX colour {hk} at {c.t:.3f}')
            if hk[2] > L['max_brightness'] * 65535 + 1: bad.append(f'LIFX above cap at {c.t:.3f}')
            if c.tag == 'flash':
                p = flashes.get(c.device)
                if p is not None and c.t - p < L['min_flash_gap_s'] - 1e-9: bad.append(f'{c.device} flashes {c.t - p:.3f}s apart at {c.t:.3f}')
                flashes[c.device] = c.t
            w = msgs.setdefault(c.device, deque()); w.append(c.t)
            while c.t - w[0] >= 1.0: w.popleft()
            if len(w) > L['max_msgs_per_s']: bad.append(f'{c.device} > {L["max_msgs_per_s"]} msgs/s at {c.t:.3f}')
            A = simA.setdefault(c.device, LifxSim()); B = simB.setdefault(c.device, LifxSim())
            if not _fade_ok(A.at(c.t), hk, d): bad.append(f'{c.device} fade through red at {c.t:.3f}')
            A.set(c.t, hk, d)
            if c.tag != 'flash':
                if not _fade_ok(B.at(c.t), hk, d): bad.append(f'{c.device} fade through red (flash skipped) at {c.t:.3f}')
                B.set(c.t, hk, d)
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
        elif c.dtype == 'hatch':
            if hatch_t and c.t - hatch_t[-1] < cfg['hatch']['min_interval_s'] - 1e-9: bad.append('hatch colour changes too close')
            if is_red(c.args['rgb']): bad.append(f'red hatch {c.args["rgb"]}')
            hatch_t.append(c.t)
    return bad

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
    if c.op == 'hatch': return f'on_hatch_colour({c.args["rgb"]}, fade_ok={c.args["fade_ok"]})'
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
MANIFEST = os.environ.get('CONDUCTOR_MANIFEST') or os.path.join(ROOT, 'extracted', 'sounds', 'themes', 'manifest.json')

def load_beatmap(stem, beatmap_dir=BEATMAPS):
    """The beat map, with the song's current manifest palette/colour attached (the manifest is the source)."""
    p = os.path.join(beatmap_dir, stem + '.json')
    if not os.path.exists(p): return None
    bm = json.load(open(p))
    try:
        it = next((i for i in json.load(open(MANIFEST))['items'] if os.path.splitext(i['file'])[0] == stem), None)
        if it:
            if it.get('palette'): bm['palette'] = it['palette']
            if it.get('colour_rgb'): bm['colour_rgb'] = it['colour_rgb']
    except (OSError, ValueError):
        pass
    return bm

class Conductor:
    """One per show process; lives in the show's asyncio loop. Dry-run unless live=True (which needs the config file
    passed explicitly and the webhook secret). No-op whenever HA's Room Theme isn't on/allowed or sleep mode is on."""
    def __init__(self, config_path=None, live=False, *, cfg=None, ha=None, transports=None, out=None,
                 beatmap_dir=BEATMAPS, clock=time.time, on_hatch_colour=None):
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
        self.start_wall = None; self._tl = []
        self.on_hatch_colour = on_hatch_colour     # callback(rgb) or callback(rgb, fade_ok); sync or async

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
        if c.dtype == 'hatch':
            if self.out and not self.live: self.out(c, now, None)
            cb = self.on_hatch_colour
            if cb:
                try:
                    two = len(inspect.signature(cb).parameters) >= 2
                    r = cb(c.args['rgb'], c.args['fade_ok']) if two else cb(c.args['rgb'])
                    if inspect.isawaitable(r):
                        t = asyncio.get_running_loop().create_task(r); self._loops.append(t)
                except Exception as e:
                    self._log(f'on_hatch_colour failed ({type(e).__name__}: {e})')
            return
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
        self._first_song = False; self._tl = tl
        return trim_for_offset(tl, song_now, self.cfg) if song_now > 0 else tl

    def _run(self, tl):
        if self._song_task: self._song_task.cancel()
        self._sched = Scheduler(tl, self.start_wall, self._send, self.cfg['latency_s'], clock=self.clock)
        self._song_task = asyncio.get_running_loop().create_task(self._sched.run())

    def _replan(self):
        """A flood joined/left (bathroom_flood_on changed): rebuild the rotation from now on."""
        self._log(f'floods now {self._active_bulbs()}: re-planning')
        self._run(self._plan(self.clock() - self.start_wall + 0.2))

    async def start_song(self, stem, start_wall_time, colour_rgb=None, palette=None):
        """start_wall_time: wall clock (time.time()) at which song position 0 is heard (a resume at offset x passes
        heard_time - x). Colours: `palette` (list of rgb 0..1) wins, else `colour_rgb` (one rgb, or a list = palette),
        else the manifest palette, else the manifest colour. Returns True if the conductor is running this song."""
        if self._grace: self._grace.cancel(); self._grace = None
        if self._song_task: self._song_task.cancel(); self._song_task = None
        bm = load_beatmap(stem, self.beatmap_dir)
        if bm is None: self._log(f'no beat map for {stem}'); return False
        if not self.session and not await self._open_session(): return False
        self._song = (bm, palette or colour_rgb or bm.get('palette') or bm.get('colour_rgb')); self.start_wall = start_wall_time
        self._run(self._plan(self.clock() - start_wall_time))
        return True

    async def stop_song(self, ramp=True):
        """Song over (or paused/skipped): fade to neutral, then end the HA session after stop_grace_s unless
        another song starts."""
        if self._song_task: self._song_task.cancel(); self._song_task = None
        song, self._song = self._song, None
        if self.session and self.go and ramp and song:
            now = self.clock()
            for c in neutral_timeline(self._tl, now - self.start_wall, song[1], self.cfg, self._active_bulbs()):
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
    ap.add_argument('--colour', help='r,g,b 0..1 (default: the manifest palette)')
    ap.add_argument('--palette', help='r,g,b;r,g,b;... 0..1 (default: the manifest palette)')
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
            bm = load_beatmap(fn[:-5])
            for bulbs in (None, ('flood_1', 'flood_2')):
                tl = build_timeline(bm, None, cfg, bulbs=bulbs)
                bad = validate_timeline(tl, cfg); bad_total += len(bad)
                if bulbs is None:
                    n = {k: sum(1 for c in tl if c.dtype == k) for k in ('lifx', 'galaxy', 'lamp')}
                    fl = sum(1 for c in tl if c.tag == 'flash'); fx = sum(1 for c in tl if c.tag in ('jump', 'leg'))
                    print(f'{fn[:-5]:<20} {bm["mode"]:<6} pal {len(bm.get("palette") or [])} lifx {n["lifx"]:>4} (flashes {fl:>4}, '
                          f'red-avoid {fx:>3})  galaxy {n["galaxy"]:>4}  lamp {n["lamp"]:>2}  violations {len(bad)}' + (f'  e.g. {bad[0]}' if bad else ''))
        print('ALL OK' if not bad_total else f'{bad_total} violations'); return 1 if bad_total else 0
    if not a.stem: ap.error('STEM required')
    bm = load_beatmap(a.stem)
    if bm is None: ap.error(f'no beat map {a.stem}')
    colour = [float(v) for v in a.colour.split(',')] if a.colour else None
    if a.palette: colour = [[float(v) for v in c.split(',')] for c in a.palette.split(';')]
    if not a.realtime and not a.live:
        start = time.time() + 2.0
        bulbs = ('flood_1', 'flood_2') if a.no_bathroom else None
        tl = build_timeline(bm, colour, cfg, bulbs=bulbs)
        tx = {'lifx': LifxTransport(cfg, dry=True, source=0x2A), 'galaxy': GalaxyTransport(cfg, dry=True)}
        pal = make_palette(colour if colour is not None else bm.get('colour_rgb'), None if colour is not None else bm.get('palette'))
        print(f'# {bm["title"]}: {bm["tempo_bpm"]} BPM, mode {bm["mode"]} (confidence {bm["confidence"]} {bm["confidence_label"]}); '
              f'palette {[tuple(round(v, 2) for v in c) for c in pal]}; DRY RUN (nothing sent)')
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
