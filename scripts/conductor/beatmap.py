#!/usr/bin/env python3
"""Beat maps for the Playtime theme songs (offline analysis, numpy/scipy only; never plays audio).

For every song in extracted/sounds/themes/manifest.json, writes extracted/sounds/beatmaps/<stem>.json:
  tempo_bpm, confidence (0..1) + confidence_label, beats [s], downbeats [s] (4/4, phase = max low-frequency energy),
  onsets [{t, strength}] (strong transients only), sections [{start, end, energy, label}], first_sound_s, duration_s.

Method
  - decode with ffmpeg to 22.05 kHz mono float (no playback)
  - onset envelope: log-mel (64 bands, 30 Hz-8 kHz) spectral flux, centred 46 ms frames, 11.6 ms hop
  - tempo: windowed autocorrelation of the envelope (8 s windows), averaged, log-normal prior around 120 BPM
  - beats: Ellis (2007) dynamic programming on the envelope (tightness 100), trimmed to the sounding region
  - downbeats: of the four beat phases, the one whose beats carry the most < 150 Hz energy
  - sections: per-bar (or 2 s for ballads) loudness + onset density, agglomerative merge into segments, labelled
  - confidence: pulse clarity (ACF peak) + how well beats line up with the strongest onsets; "Audio Reactive"
    songs in the manifest are capped at low.

Usage (run it niced; the laptop also serves Playtime):
  nice -n 15 beatmap.py                    # all songs in the manifest
  nice -n 15 beatmap.py tiny_chef moana_how_far
  nice -n 15 beatmap.py --validate         # the quality table (tempo, beats, confidence, onset alignment)
  nice -n 15 beatmap.py --view tiny_chef 10 14   # ASCII onset envelope with beat/downbeat marks (spot checks)
"""
import argparse, json, os, subprocess, sys
import numpy as np
from scipy.signal import find_peaks

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
THEMES = os.path.join(ROOT, 'extracted', 'sounds', 'themes')
OUT = os.path.join(ROOT, 'extracted', 'sounds', 'beatmaps')
SR, NFFT, HOP = 22050, 1024, 256
FPS = SR / HOP                       # ~86.1 frames/s
TOL = 0.07                           # "on the beat" tolerance for validation


# ---------------------------------------------------------------- audio + features
def load(path, sr=SR):
    raw = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', path, '-f', 'f32le', '-ac', '1', '-ar', str(sr), '-'],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).astype(np.float64)


def mel_fb(n_mels=64, fmin=30.0, fmax=8000.0):
    mel = lambda f: 2595 * np.log10(1 + f / 700)
    imel = lambda m: 700 * (10 ** (m / 2595) - 1)
    pts = imel(np.linspace(mel(fmin), mel(fmax), n_mels + 2))
    f = np.fft.rfftfreq(NFFT, 1 / SR)
    fb = np.zeros((n_mels, len(f)))
    for i in range(n_mels):
        lo, c, hi = pts[i], pts[i + 1], pts[i + 2]
        fb[i] = np.clip(np.minimum((f - lo) / (c - lo), (hi - f) / (hi - c)), 0, None)
    return fb


def features(x):
    """Centred STFT frames -> onset envelope, low-band (<150 Hz) energy dB, frame RMS dB."""
    xp = np.pad(x, NFFT // 2)
    frames = np.lib.stride_tricks.sliding_window_view(xp, NFFT)[::HOP]
    nfr = len(frames)
    win = np.hanning(NFFT)
    fb = mel_fb()
    f = np.fft.rfftfreq(NFFT, 1 / SR)
    low = f < 150
    env = np.zeros(nfr); lowdb = np.zeros(nfr); rmsdb = np.zeros(nfr)
    prev = None
    for s in range(0, nfr, 2048):                                   # chunked: bounded memory
        fr = frames[s:s + 2048]
        P = np.abs(np.fft.rfft(fr * win, axis=1)) ** 2
        M = 10 * np.log10(P @ fb.T + 1e-10)
        if prev is not None: M = np.vstack([prev, M])
        flux = np.maximum(0, np.diff(M, axis=0)).mean(axis=1)
        if prev is None: flux = np.concatenate([[0], flux])
        env[s:s + len(fr)] = flux
        prev = M[-1:]
        lowdb[s:s + len(fr)] = 10 * np.log10(P[:, low].sum(axis=1) + 1e-10)
        rmsdb[s:s + len(fr)] = 10 * np.log10(np.mean(fr ** 2, axis=1) + 1e-12)
    # mel dB has an 80 dB floor effect on silence; remove slow trend so sustained loudness doesn't count as onsets
    trend = np.convolve(env, np.ones(int(FPS)) / int(FPS), mode='same')
    env = np.maximum(0, env - 0.5 * trend)
    return env, lowdb, rmsdb


# ---------------------------------------------------------------- tempo + beats
def tempo_estimate(env, lo_bpm=55, hi_bpm=200, prior_bpm=120, prior_oct=1.0):
    win = int(8 * FPS); hop = int(1 * FPS)
    maxlag = int(60 * FPS / lo_bpm) + 2
    e = env - env.mean()
    acc = np.zeros(maxlag + 1); n = 0
    if len(e) < win:
        win = len(e)
    for s in range(0, max(1, len(e) - win + 1), hop):
        seg = e[s:s + win] * np.hanning(win)
        F = np.fft.rfft(seg, 2 * win)
        a = np.fft.irfft(np.abs(F) ** 2)[:maxlag + 1]
        if a[0] > 0:
            acc += a / a[0]; n += 1
    acc /= max(n, 1)
    lags = np.arange(len(acc), dtype=float); lags[0] = 1
    bpm = 60 * FPS / lags
    prior = np.exp(-0.5 * (np.log2(bpm / prior_bpm) / prior_oct) ** 2)
    valid = (bpm >= lo_bpm) & (bpm <= hi_bpm)
    score = np.where(valid, np.maximum(acc, 0) * prior, -np.inf)
    L = int(np.argmax(score))
    # parabolic refinement on the raw ACF
    if 1 <= L < len(acc) - 1:
        y0, y1, y2 = acc[L - 1], acc[L], acc[L + 1]
        d = 0.5 * (y0 - y2) / (y0 - 2 * y1 + y2) if (y0 - 2 * y1 + y2) != 0 else 0
        Lf = L + float(np.clip(d, -0.5, 0.5))
    else:
        Lf = float(L)
    clarity = float(max(0.0, acc[L]))                       # normalised ACF height at the beat period
    rng = acc[valid]
    peakiness = float((acc[L] - np.median(rng)) / (rng.max() - np.median(rng) + 1e-9)) if valid.any() else 0.0
    return 60 * FPS / Lf, clarity, peakiness


def track_beats(env, bpm, tightness=100.0):
    """Ellis 2007 DP beat tracker (the librosa algorithm, re-implemented)."""
    period = 60 * FPS / bpm
    std = env.std()
    oenv = env / std if std > 0 else env
    t = np.arange(-int(period), int(period) + 1)
    w = np.exp(-0.5 * (t * 32.0 / period) ** 2)
    local = np.convolve(oenv, w, mode='same')
    n = len(local)
    back = -np.ones(n, dtype=int)
    cum = np.zeros(n)
    win = np.arange(-int(round(2 * period)), -int(round(period / 2)) + 1)
    txcost = -tightness * np.log(-win / period) ** 2
    first = True
    thr = 0.01 * local.max()
    for i in range(n):
        z = i + win
        ok = z >= 0
        if not ok.any():
            cum[i] = local[i]; continue
        cand = cum[z[ok]] + txcost[ok]
        k = int(np.argmax(cand))
        cum[i] = local[i] + cand[k]
        if first and local[i] < thr:
            back[i] = -1
        else:
            back[i] = z[ok][k]; first = False
    # last beat: last local max of cum above half the median of local maxima
    mx = np.flatnonzero((cum[1:-1] > cum[:-2]) & (cum[1:-1] >= cum[2:])) + 1
    if len(mx) == 0:
        return np.array([]), local
    med = np.median(cum[mx])
    last = int(mx[cum[mx] >= 0.5 * med][-1])
    beats = [last]
    while back[beats[-1]] >= 0:
        beats.append(int(back[beats[-1]]))
    beats = np.array(beats[::-1])
    # trim weak leading/trailing beats (librosa style)
    if len(beats):
        thresh = 0.5 * np.sqrt(np.mean(local[beats] ** 2))
        strong = np.flatnonzero(local[beats] >= thresh)
        if len(strong):
            beats = beats[strong[0]:strong[-1] + 1]
    return beats, local


def refine(beats, env, radius=2):
    """Snap each beat to the envelope maximum within +/- radius frames (~23 ms)."""
    out = []
    for b in beats:
        lo, hi = max(0, b - radius), min(len(env), b + radius + 1)
        out.append(lo + int(np.argmax(env[lo:hi])))
    return np.array(out, dtype=int)


def choose_downbeat_phase(beats, lowdb, env):
    """Phase (0..3) whose beats carry the most low-frequency energy; ties broken by onset strength."""
    if len(beats) < 8:
        return 0, 0.0
    lowz = (lowdb - lowdb.mean()) / (lowdb.std() + 1e-9)
    envz = env / (env.std() + 1e-9)
    def at(arr, b):  # mean in [-2, +5] frames around the beat (~-23..+58 ms)
        return np.array([arr[max(0, i - 2):i + 6].max() for i in b])
    lb, ob = at(lowz, beats), at(envz, beats)
    scores = []
    for p in range(4):
        sel = slice(p, None, 4)
        scores.append(lb[sel].mean() + 0.15 * ob[sel].mean())
    scores = np.array(scores)
    order = np.argsort(scores)[::-1]
    margin = float(scores[order[0]] - scores[order[1]])
    return int(order[0]), margin


# ---------------------------------------------------------------- onsets + sections
def strong_onsets(env, first_sound_f):
    base = np.convolve(env, np.ones(int(0.4 * FPS)) / int(0.4 * FPS), mode='same')
    pk, _ = find_peaks(env, height=base * 1.4 + 1e-9, distance=int(0.06 * FPS))
    pk = pk[pk >= first_sound_f]
    if len(pk) == 0:
        return [], np.array([])
    ref = np.percentile(env[pk], 98)
    s = np.clip(env[pk] / (ref + 1e-9), 0, 1)
    keep = s >= max(0.3, np.percentile(s, 60))               # strong transients only (~top 40 %)
    return [dict(t=round(float(i / FPS), 3), strength=round(float(v), 2)) for i, v in zip(pk[keep], s[keep])], pk


def sections(rmsdb, all_peaks, blocks, dur, first_sound_s, min_len_s=8.0, merge_thr=0.14):
    """blocks: list of (start, end) seconds. Returns [{start, end, energy, label}]."""
    pk_t = all_peaks / FPS
    L, D = [], []
    for a, b in blocks:
        fa, fb_ = int(a * FPS), max(int(a * FPS) + 1, int(b * FPS))
        p = 10 ** (rmsdb[fa:fb_] / 10)
        L.append(10 * np.log10(p.mean() + 1e-12))
        D.append(np.sum((pk_t >= a) & (pk_t < b)) / max(b - a, 1e-3))
    L, D = np.array(L), np.array(D)
    def norm(v):
        lo, hi = np.percentile(v, 10), np.percentile(v, 95)
        return np.clip((v - lo) / (hi - lo + 1e-9), 0, 1)
    E = 0.7 * norm(L) + 0.3 * norm(D)
    E = np.where(L < -45, 0.0, E)                                     # silence is silence
    # agglomerative merge of adjacent segments
    segs = [[i, i + 1] for i in range(len(blocks))]
    mean = lambda s: float(E[s[0]:s[1]].mean())
    length = lambda s: blocks[s[1] - 1][1] - blocks[s[0]][0]
    while len(segs) > 1:
        diffs = [abs(mean(segs[i]) - mean(segs[i + 1])) for i in range(len(segs) - 1)]
        shorts = [i for i, s in enumerate(segs) if length(s) < min_len_s]
        if shorts:
            i = shorts[int(np.argmin([length(segs[j]) for j in shorts]))]
            if i == 0: j = 0
            elif i == len(segs) - 1: j = i - 1
            else: j = i - 1 if diffs[i - 1] <= diffs[i] else i
        else:
            j = int(np.argmin(diffs))
            if diffs[j] >= merge_thr: break
        segs[j] = [segs[j][0], segs[j + 1][1]]; del segs[j + 1]
    out = []
    for k, s in enumerate(segs):
        e = mean(s)
        a, b = blocks[s[0]][0], blocks[s[1] - 1][1]
        nxt = mean(segs[k + 1]) if k + 1 < len(segs) else None
        seg = E[s[0]:s[1]]
        rise = float(np.polyfit(np.arange(len(seg)), seg, 1)[0] * (len(seg) - 1)) if len(seg) >= 3 else 0.0
        if e < 0.3 or b <= first_sound_s + 0.01:
            lab = 'quiet'
        elif e >= 0.68:
            lab = 'chorus'
        elif nxt is not None and nxt >= 0.68 and (rise >= 0.2 or length(s) <= 12.0):
            lab = 'build'
        else:
            lab = 'verse'
        out.append(dict(start=round(a, 3), end=round(b, 3), energy=round(e, 2), label=lab))
    out[0]['start'] = 0.0; out[-1]['end'] = round(dur, 3)
    if first_sound_s > 0.5 and out[0]['start'] < first_sound_s < out[0]['end'] - 1.0:
        lead = dict(start=0.0, end=round(first_sound_s, 3), energy=0.0, label='quiet')
        out[0]['start'] = round(first_sound_s, 3); out.insert(0, lead)
    # tidy: neighbours with the same label and similar energy become one section
    tidy = [out[0]]
    for s in out[1:]:
        p = tidy[-1]
        if s['label'] == p['label'] and abs(s['energy'] - p['energy']) < 0.2:
            wa, wb = p['end'] - p['start'], s['end'] - s['start']
            p['energy'] = round((p['energy'] * wa + s['energy'] * wb) / (wa + wb), 2); p['end'] = s['end']
        else:
            tidy.append(s)
    return tidy, E


# ---------------------------------------------------------------- reference onsets (validation only)
def reference_onsets(x48):
    """Independent check: the scratchpad's beat_analysis.reference_onsets (48 kHz log spectral flux, 10 ms hop)."""
    n, hop, sr = 2048, 480, 48000
    t_all, s_all = [], []
    frames = np.lib.stride_tricks.sliding_window_view(x48, n)[::hop]
    f = np.fft.rfftfreq(n, 1 / sr); band = (f > 40) & (f < 8000)
    flux = [np.zeros(1)]; prev = None
    for s in range(0, len(frames), 2048):
        S = np.log1p(100 * np.abs(np.fft.rfft(frames[s:s + 2048] * np.hanning(n), axis=1)))[:, band]
        if prev is not None: S = np.vstack([prev, S])
        flux.append(np.maximum(0, np.diff(S, axis=0)).sum(axis=1)); prev = S[-1:]
    flux = np.concatenate(flux)
    med = np.convolve(flux, np.ones(31) / 31, mode='same')
    peaks, _ = find_peaks(flux, height=med * 1.5 + np.percentile(flux, 60) * 0.3, distance=10)
    return (peaks * hop + n / 2) / sr, flux[peaks]


def alignment(beats_s, ref_t, ref_s, period):
    """% of the strongest reference onsets (top 25 %) within 70 ms of a beat, vs. chance for this tempo."""
    if len(beats_s) == 0 or len(ref_t) == 0:
        return 0.0, 0.0, 0.0
    strong = ref_t[ref_s >= np.percentile(ref_s, 75)]
    strong = strong[(strong >= beats_s[0] - period) & (strong <= beats_s[-1] + period)]
    if len(strong) == 0:
        return 0.0, 0.0, 0.0
    d = np.min(np.abs(strong[:, None] - beats_s[None, :]), axis=1)
    hit = float(np.mean(d <= TOL))
    chance = min(1.0, 2 * TOL / period)
    # beat precision: beats with any reference onset within 70 ms
    db = np.min(np.abs(beats_s[:, None] - ref_t[None, :]), axis=1)
    return hit, chance, float(np.mean(db <= TOL))


# ---------------------------------------------------------------- per song
def analyse(item, validate=False):
    path = os.path.join(THEMES, item['file'])
    x = load(path)
    dur = len(x) / SR
    env, lowdb, rmsdb = features(x)
    sm = np.convolve(10 ** (rmsdb / 10), np.ones(5) / 5, mode='same')
    loud = np.flatnonzero(10 * np.log10(sm + 1e-12) > max(-50.0, rmsdb.max() - 45))
    first_f = int(loud[0]) if len(loud) else 0
    first_sound = first_f / FPS
    bpm, clarity, peakiness = tempo_estimate(env[first_f:])
    period = 60 / bpm
    bf, _ = track_beats(env, bpm)
    bf = refine(bf[bf >= first_f - 2], env) if len(bf) else bf
    beats = bf / FPS
    if len(beats) > 2:                                               # report the tempo the beats actually follow
        d = np.diff(beats); med = float(np.median(d))
        ok = np.flatnonzero(np.abs(d - med) < 0.15 * med)            # regular inter-beat intervals only
        bpm = 60 / float(d[ok].mean()) if len(ok) else 60 / med; period = 60 / bpm   # mean of 11.6 ms-quantised IBIs
    phase, db_margin = choose_downbeat_phase(bf, lowdb, env)
    downbeats = beats[phase::4] if len(beats) else beats
    onsets, all_pk = strong_onsets(env, first_f)

    # alignment of beats with our own strong onsets (always) and with the independent reference (validate)
    on_t = np.array([o['t'] for o in onsets]); on_s = np.array([o['strength'] for o in onsets])
    own_hit, chance, _ = alignment(beats, on_t, on_s, period) if len(on_t) else (0, 0, 0)
    ballad_manifest = item.get('effect') == 'Audio Reactive'
    # confidence: pulse clarity + alignment lift over chance
    lift = (own_hit - chance) / max(1e-6, 1 - chance)
    conf = float(np.clip(0.5 * np.clip(clarity / 0.35, 0, 1) + 0.5 * np.clip(lift / 0.7, 0, 1), 0, 1))
    if ballad_manifest:
        conf = min(conf, 0.35)
    label = 'high' if conf >= 0.65 else 'medium' if conf >= 0.45 else 'low'

    # sections on bar blocks (confident) or 2 s blocks (ballads / low confidence)
    if label != 'low' and len(downbeats) >= 4:
        edges = [0.0] + [d for d in downbeats if d > 0.05] + [dur]
        blocks = [(a, b) for a, b in zip(edges[:-1], edges[1:]) if b - a > 0.05]
    else:
        n = max(1, int(round(dur / 2.0)))
        e = np.linspace(0, dur, n + 1); blocks = list(zip(e[:-1], e[1:]))
    secs, _ = sections(rmsdb, all_pk, blocks, dur, first_sound, min_len_s=8.0 if label != 'low' else 10.0)

    bm = dict(
        title=item['title'], file=item['file'], effect=item.get('effect'), colour_rgb=item.get('colour_rgb'),
        duration_s=round(dur, 3), first_sound_s=round(first_sound, 3),
        tempo_bpm=round(bpm, 2), confidence=round(conf, 2), confidence_label=label,
        mode='ballad' if label == 'low' else 'beat',
        downbeat_phase=phase, downbeat_margin=round(db_margin, 2),
        analysis=dict(pulse_clarity=round(clarity, 3), acf_peakiness=round(peakiness, 2),
                      strong_onsets_on_beat=round(own_hit, 3), chance=round(chance, 3),
                      method='log-mel flux 22.05k/hop 256, windowed ACF tempo + Ellis DP (tightness 100), '
                             'downbeat = max <150 Hz energy phase'),
        beats=[round(float(b), 3) for b in beats],
        downbeats=[round(float(b), 3) for b in downbeats],
        onsets=onsets, sections=secs,
    )
    if validate:
        x48 = load(path, 48000)
        rt, rs = reference_onsets(x48)
        hit, ch, prec = alignment(beats, rt, rs, period)
        bm['analysis'].update(ref_strong_on_beat=round(hit, 3), ref_chance=round(ch, 3), beat_precision=round(prec, 3))
    return bm, env


def view(stem, t0, t1):
    """ASCII onset envelope with beat (|) and downbeat (#) marks, one row per frame (~11.6 ms)."""
    item = next(i for i in manifest() if i['file'].startswith(stem))
    bm = json.load(open(os.path.join(OUT, stem + '.json')))
    env, _, _ = features(load(os.path.join(THEMES, item['file'])))
    f0 = int(t0 * FPS); t0 = f0 / FPS                  # row times are frame times (not t0 + k/FPS)
    seg = env[f0:int(t1 * FPS)]
    top = seg.max() + 1e-9
    beats, downs = np.array(bm['beats']), np.array(bm['downbeats'])
    print(f"{stem} {t0}-{t1}s  tempo {bm['tempo_bpm']} BPM  (# = downbeat, | = beat, * = strong onset)")
    on = np.array([o['t'] for o in bm['onsets']])
    print("(rows: envelope peaks >= 15 % of the window max, plus every beat; 'off' = ms from the nearest beat)")
    for k, v in enumerate(seg):
        t = t0 + k / FPS
        near = lambda arr: len(arr) and np.min(np.abs(arr - t)) < 0.5 / FPS
        is_pk = 0 < k < len(seg) - 1 and v >= seg[k - 1] and v > seg[k + 1] and v >= 0.15 * top
        mark = '#' if near(downs) else '|' if near(beats) else ' '
        if not (is_pk or mark != ' '):
            continue
        star = '*' if near(on) else ' '
        off = 1000 * float(np.min(np.abs(beats - t))) if len(beats) else 0
        print(f"{t:7.3f} {mark}{star} off {off:4.0f} ms {'=' * int(50 * v / top)}")


def manifest():
    return json.load(open(os.path.join(THEMES, 'manifest.json')))['items']


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('songs', nargs='*', help='stems (default: every song in the manifest)')
    ap.add_argument('--validate', action='store_true', help='also score beats against independent reference onsets')
    ap.add_argument('--view', nargs=3, metavar=('STEM', 'T0', 'T1'))
    a = ap.parse_args()
    if a.view:
        view(a.view[0], float(a.view[1]), float(a.view[2])); return
    os.makedirs(OUT, exist_ok=True)
    items = [i for i in manifest() if not a.songs or os.path.splitext(i['file'])[0] in a.songs]
    rows = []
    for it in items:
        stem = os.path.splitext(it['file'])[0]
        bm, _ = analyse(it, validate=a.validate)
        with open(os.path.join(OUT, stem + '.json'), 'w') as f:
            json.dump(bm, f, indent=1)
        an = bm['analysis']
        labs = ''.join(s['label'][0].upper() for s in bm['sections'])
        row = (f"{stem:<20} {it['effect'][:5]:<5} {bm['tempo_bpm']:>6.1f} {len(bm['beats']):>4} {len(bm['downbeats']):>3} "
               f"{bm['confidence']:>4.2f} {bm['confidence_label']:<6} clar {an['pulse_clarity']:.2f} "
               f"own {100 * an['strong_onsets_on_beat']:>3.0f}%")
        if a.validate:
            row += (f" ref {100 * an['ref_strong_on_beat']:>3.0f}% (chance {100 * an['ref_chance']:>2.0f}%)"
                    f" prec {100 * an['beat_precision']:>3.0f}%")
        row += f" first {bm['first_sound_s']:.2f}s  dbm {bm['downbeat_margin']:.2f}  {labs}"
        print(row, flush=True); rows.append(row)


if __name__ == '__main__':
    main()
