#!/usr/bin/env python3
"""Characterise how a set of audio files was mastered (levels, spectrum, loop seam, stereo).

Written to analyse the stock Hatch Rest 2nd-gen microSD sounds; works on any directory.
Needs: python3 + numpy, ffmpeg + ffprobe on PATH.  (numpy is not installed system-wide on the
dev box: `python3 -m venv /tmp/v && /tmp/v/bin/pip install numpy && /tmp/v/bin/python scripts/analyze-audio.py ...`)

  # 1. pull every audio file out of the (read-only) card image, no mount/sudo needed
  analyze-audio.py --extract backups/hatch-sd-20260926.img extracted/card-audio \
                   [--map backups/hatch-sd-20260926.img.map]
  # 2. analyse a directory tree -> DIR/_analysis.json + DIR/_analysis.tsv (+ table on stdout)
  analyze-audio.py extracted/card-audio [-j 8] [--md]
  # 3. re-print a (filtered) table from saved results without re-analysing
  analyze-audio.py extracted/card-audio --from-json extracted/card-audio/_analysis.json --md --only 'Sleep_Sounds/'

The image is only ever opened 'rb'.  Extraction writes DIR/_manifest.json, which records for
every file the byte ranges that ddrescue could not read (zero-filled in the image); the analysis
step picks that up and flags the file.

What is measured per file (all on the decoded PCM at the file's native rate, nothing resampled):
  container  ffprobe codec/rate/channels/bits/bitrate/duration; RIFF chunk walk (order, sizes,
             smpl/cue loop points, bext/LIST text, data-size vs file-size mismatch)
  levels     sample peak, true peak + integrated loudness + LRA (ffmpeg ebur128), RMS, crest,
             DC offset, full-scale sample count (|x| >= 32767) and adjacent full-scale pairs
             (= real clipping), longest run of exact digital silence, bits actually used
  spectrum   Welch PSD (Hann, 50 % overlap, ~3-4 Hz bins) of the mono mid signal:
             band energies, 1/3-octave levels, low-end -3/-10/-30 dB points + slope,
             cumulative-energy 1 %/5 %/95 %/99 % frequencies, HF edge above the noise floor
  loop seam  last->first sample jump as a z-score of the file's own sample-to-sample step,
             same for the slope (2nd difference), head/tail level vs file RMS, fade in/out
             time, level step and 1/3-octave spectral distance across the seam vs the distance
             between neighbouring windows inside the file
  stereo     L/R correlation, L, R, mid, side RMS, mono fold-down loss, loudness of
             (L+R)/2 and of R alone
"""
import argparse, hashlib, json, math, os, re, struct, subprocess, sys, tempfile
from concurrent.futures import ProcessPoolExecutor

TRUE_PEAK_ALL = bool(os.environ.get('ANALYZE_TRUE_PEAK_ALL'))   # set to also true-peak-measure MP3s
AUDIO_EXT = ('.wav', '.mp3', '.flac', '.ogg', '.m4a', '.aac', '.opus', '.tmpwav')
RAW_RE = re.compile(r'___(\d+)$')          # Hatch Rest_Sounds/BIN: headerless G.711 mu-law mono, rate in the name
BANDS = [(0, 100), (100, 200), (200, 1000), (1000, 4000), (4000, 8000), (8000, 1e9)]
BAND_NAMES = ['<100', '100-200', '200-1k', '1k-4k', '4k-8k', '>8k']
THIRD_OCT = [round(1000 * 2 ** (i / 3), 1) for i in range(-17, 14)]   # 19.7 Hz .. 20.2 kHz


def is_audio(name):
    low = name.lower()
    return low.endswith(AUDIO_EXT) or RAW_RE.search(name) is not None


# ----------------------------------------------------------------------------- extraction
def extract(img, out, mapfile):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import fat32_ls
    f, rootc, readdir, chain, coff, cl = fat32_ls.parse(img)      # opens the image 'rb'
    bad = []
    if mapfile and os.path.exists(mapfile):
        for line in open(mapfile):
            p = line.split()
            if len(p) == 3 and p[0].startswith('0x') and p[1].startswith('0x') and p[2] != '+':
                bad.append((int(p[0], 16), int(p[0], 16) + int(p[1], 16)))
    manifest = {}

    def walk(c, path):
        for name, attr, first, size in readdir(c):
            p = path + '/' + name
            if attr & 0x10:
                if first:
                    walk(first, p)
                continue
            if not is_audio(name):
                continue
            ch = chain(first) if first else []
            dest = os.path.join(out, p.lstrip('/'))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            left, pos, badr = size, 0, []
            with open(dest, 'wb') as o:
                for cc in ch:
                    if left <= 0:
                        break
                    n = min(cl, left)
                    a = coff(cc)
                    f.seek(a)
                    buf = f.read(n)
                    o.write(buf + b'\0' * (n - len(buf)))
                    for b0, b1 in bad:
                        lo, hi = max(a, b0), min(a + n, b1)
                        if lo < hi:
                            badr.append([pos + lo - a, pos + hi - a])
                    left -= n
                    pos += n
            contig = all(ch[i + 1] == ch[i] + 1 for i in range(len(ch) - 1))
            manifest[p.lstrip('/')] = {'size': size, 'image_offset': coff(first) if first else 0,
                                       'contiguous': contig, 'short_chain': left > 0,
                                       'bad_ranges': badr, 'bad_bytes': sum(b - a for a, b in badr)}
    walk(rootc, '')
    json.dump(manifest, open(os.path.join(out, '_manifest.json'), 'w'), indent=1)
    nb = [k for k, v in manifest.items() if v['bad_bytes'] or v['short_chain']]
    print(f'extracted {len(manifest)} files to {out}; affected by unreadable sectors: {nb or "none"}')


# ----------------------------------------------------------------------------- RIFF walk
def riff_info(path):
    info = {'chunks': []}
    size = os.path.getsize(path)
    with open(path, 'rb') as f:
        head = f.read(12)
        if len(head) < 12 or head[:4] != b'RIFF' or head[8:12] != b'WAVE':
            return None
        info['riff_size'] = struct.unpack('<I', head[4:8])[0]
        pos = 12
        while pos + 8 <= size:
            f.seek(pos)
            cid, csz = struct.unpack('<4sI', f.read(8))
            cid = cid.decode('latin1')
            info['chunks'].append([cid, csz])
            body = f.read(min(csz, 4096)) if cid != 'data' else b''
            if cid == 'fmt ' and len(body) >= 16:
                tag, ch, sr, br, ba, bits = struct.unpack('<HHIIHH', body[:16])
                info['fmt'] = {'tag': tag, 'channels': ch, 'rate': sr, 'byterate': br, 'blockalign': ba, 'bits': bits}
            elif cid == 'data':
                info['data_offset'] = pos + 8
                info['data_size'] = csz
                info['data_truncated_by'] = max(0, pos + 8 + csz - size)
            elif cid == 'smpl' and len(body) >= 36:
                n = struct.unpack('<I', body[28:32])[0]
                info['smpl_loops'] = [list(struct.unpack('<II', body[36 + 24 * i + 8:36 + 24 * i + 16]))
                                      for i in range(n) if 36 + 24 * i + 16 <= len(body)]
            elif cid == 'cue ' and len(body) >= 4:
                info['cue_points'] = struct.unpack('<I', body[:4])[0]
            elif cid == 'bext':
                info['bext'] = {'description': body[:256].split(b'\0')[0].decode('latin1')[:80],
                                'originator': body[256:288].split(b'\0')[0].decode('latin1'),
                                'date': body[320:330].decode('latin1', 'replace')}
            elif cid == 'LIST':
                info['list'] = re.sub(r'[^\x20-\x7e]+', ' ', body[:200].decode('latin1'))[:120]
            elif cid == 'JUNK':
                info['junk_nonzero'] = any(body)
            pos += 8 + csz + (csz & 1)
        info['trailing_bytes'] = max(0, size - pos)
    return info


# ----------------------------------------------------------------------------- helpers
def db(x, floor=-200.0):
    return 20 * math.log10(x) if x > 0 else floor


def db10(x, floor=-200.0):
    return 10 * math.log10(x) if x > 0 else floor


def input_args(path):
    m = RAW_RE.search(os.path.basename(path))
    if m:
        return ['-f', 'mulaw', '-ar', m.group(1), '-ac', '1', '-i', path]
    if path.lower().endswith('.tmpwav'):
        return ['-f', 'wav', '-i', path]
    return ['-i', path]


def probe(path):
    m = RAW_RE.search(os.path.basename(path))
    if m:
        return {'codec': 'raw_mulaw', 'rate': int(m.group(1)), 'channels': 1, 'bits': 8,
                'bitrate': int(m.group(1)) * 8, 'tags': {}}
    cmd = ['ffprobe', '-v', 'error', '-print_format', 'json', '-show_format', '-show_streams']
    if path.lower().endswith('.tmpwav'):
        cmd += ['-f', 'wav']
    r = subprocess.run(cmd + [path], capture_output=True, text=True)
    try:
        j = json.loads(r.stdout)
        s = [x for x in j['streams'] if x.get('codec_type') == 'audio'][0]
    except Exception:
        return None
    fmt = j.get('format', {})
    tags = dict(fmt.get('tags', {}))
    tags.update(s.get('tags', {}))
    return {'codec': s.get('codec_name'), 'rate': int(s.get('sample_rate', 0)), 'channels': int(s.get('channels', 0)),
            'bits': int(s.get('bits_per_sample') or 0) or int(s.get('bits_per_raw_sample') or 0),
            'bitrate': int(s.get('bit_rate') or fmt.get('bit_rate') or 0),
            'probe_duration': float(s.get('duration') or fmt.get('duration') or 0),
            'tags': {k: str(v)[:60] for k, v in tags.items()}, 'n_streams': len(j['streams'])}


def loudness(path, channels, true_peak=True):
    """ffmpeg ebur128: integrated LUFS, LRA, true peak of the file as-is; for stereo also the
    (L+R)/2 fold-down and the right channel alone (what a mono amp would get)."""
    if channels >= 2:
        fc = ('[0:a:0]asplit=3[a][b][c];[a]ebur128=PEAK:framelog=quiet[o0];'
              '[b]pan=mono|c0=0.5*c0+0.5*c1,ebur128=framelog=quiet[o1];'
              '[c]pan=mono|c0=c1,ebur128=framelog=quiet[o2]')
        maps = ['-map', '[o0]', '-f', 'null', '-', '-map', '[o1]', '-f', 'null', '-', '-map', '[o2]', '-f', 'null', '-']
    else:
        fc = '[0:a:0]ebur128=PEAK:framelog=quiet[o0]'
        maps = ['-map', '[o0]', '-f', 'null', '-']
    fc = fc.replace('PEAK', 'peak=true' if true_peak else 'peak=none')
    r = subprocess.run(['ffmpeg', '-hide_banner', '-nostdin', '-nostats'] + input_args(path) +
                       ['-filter_complex', fc] + maps, capture_output=True, text=True, errors='replace')
    out = {}
    for m in re.finditer(r'\[Parsed_ebur128_(\d+)[^\]]*\] Summary:(.*?)(?=\[Parsed_ebur128|\Z)', r.stderr, re.S):
        blk = m.group(2)
        key = {'0': '', '1': '_mid', '2': '_R'}.get(m.group(1) if channels >= 2 else '0', '')
        if channels >= 2:        # filter indices: asplit=0, ebur=1, pan=2, ebur=3, pan=4, ebur=5
            key = {'1': '', '3': '_mid', '5': '_R'}.get(m.group(1), None)
            if key is None:
                continue
        i = re.search(r'I:\s+(-?[\d.]+|-?inf|nan) LUFS', blk)
        l = re.search(r'LRA:\s+(-?[\d.]+|nan) LU', blk)
        t = re.search(r'Peak:\s+(-?[\d.]+|-?inf|nan) dBFS', blk)
        def num(mm):
            try:
                v = float(mm.group(1))
                return v if math.isfinite(v) else None
            except Exception:
                return None
        out['lufs' + key] = num(i)
        if key == '':
            out['lra'] = num(l)
            out['true_peak_db'] = num(t)
    return out


def third_oct_levels(freqs, psd, df):
    """band power (linear) in 1/3-octave bands; None when the band is above Nyquist or holds no bin."""
    import numpy as np
    res = []
    for fc in THIRD_OCT:
        lo, hi = fc * 2 ** (-1 / 6), fc * 2 ** (1 / 6)
        i0, i1 = np.searchsorted(freqs, lo), np.searchsorted(freqs, hi)
        if hi > freqs[-1] or i1 <= i0:
            res.append(None)
        else:
            res.append(float(psd[i0:i1].sum() * df))
    return res


def seg_bands(x, sr):
    """1/3-octave levels (dB) of a short segment, bands >= 100 Hz only."""
    import numpy as np
    if len(x) < 64:
        return None
    w = np.hanning(len(x))
    p = np.abs(np.fft.rfft(x * w)) ** 2
    fr = np.fft.rfftfreq(len(x), 1 / sr)
    out = []
    for fc in THIRD_OCT:
        if fc < 100:
            continue
        lo, hi = fc * 2 ** (-1 / 6), fc * 2 ** (1 / 6)
        i0, i1 = np.searchsorted(fr, lo), np.searchsorted(fr, hi)
        if hi > fr[-1] or i1 <= i0:
            continue
        out.append(10 * np.log10(p[i0:i1].sum() + 1e-20))
    return np.array(out)


# ----------------------------------------------------------------------------- per-file analysis
def analyse(args):
    root, rel, manifest = args
    import numpy as np
    path = os.path.join(root, rel)
    row = {'path': rel, 'size': os.path.getsize(path)}
    try:
        return _analyse(np, path, row, manifest)
    except Exception as e:                       # never lose the whole run to one odd file
        row['error'] = f'{type(e).__name__}: {e}'
        return row


def _analyse(np, path, row, manifest):
    if manifest:
        row['bad_bytes'] = manifest.get('bad_bytes', 0)
        row['bad_ranges'] = manifest.get('bad_ranges', [])
        row['contiguous'] = manifest.get('contiguous')
    if row['size'] == 0:
        row['placeholder'] = 'empty file (0 bytes)'
        return row
    h = hashlib.sha1()
    with open(path, 'rb') as f:
        head16 = f.read(16)
        h.update(head16)
        for blk in iter(lambda: f.read(1 << 20), b''):
            h.update(blk)
    row['sha1'] = h.hexdigest()[:12]
    row['id3v2'] = head16[:3] == b'ID3'
    riff = riff_info(path)
    if riff:
        row['riff'] = riff
    p = probe(path)
    if not p or not p['rate']:
        row['error'] = 'ffprobe could not read an audio stream'
        return row
    row.update(p)
    sr, nch = p['rate'], p['channels']
    if riff and riff.get('data_size') == 0:
        row['placeholder'] = 'header-only WAV (data chunk empty)'
        row['duration'] = 0.0
        return row

    nfft = 1 << max(8, round(math.log2(sr / 4)))        # ~3-4 Hz bins at every rate
    hop = nfft // 2
    win = np.hanning(nfft).astype(np.float32)
    wnorm = float((win.astype(np.float64) ** 2).sum()) * sr
    psd = np.zeros(nfft // 2 + 1)
    nframes_psd = 0
    carry = np.zeros(0, dtype=np.float32)
    keep = int(sr * 5)                                   # head / tail kept for the seam analysis
    head = None
    tail = np.zeros((0, nch), dtype=np.float32)
    n = 0
    peak = np.zeros(nch)
    ssum = np.zeros(nch)
    sqsum = np.zeros(nch)
    lr = 0.0
    mid_sq = side_sq = 0.0
    fs_count = 0
    fs_pairs = 0
    orbits = 0
    zrun = 0; zbest = 0; zbest_at = 0                    # longest run of all-channel exact zeros
    FS = 32767.0 / 32768.0
    errf = tempfile.TemporaryFile()                      # not a pipe: a damaged MP3 logs enough to fill one and deadlock
    proc = subprocess.Popen(['ffmpeg', '-v', 'error', '-nostdin'] + input_args(path) +
                            ['-map', '0:a:0', '-f', 'f32le', '-acodec', 'pcm_f32le', '-'],
                            stdout=subprocess.PIPE, stderr=errf)
    chunk_frames = 1 << 18
    is_pcm16 = p['codec'] in ('pcm_s16le',)
    while True:
        raw = proc.stdout.read(chunk_frames * nch * 4)
        if not raw:
            break
        raw = raw[:len(raw) - len(raw) % (nch * 4)]
        x = np.frombuffer(raw, dtype='<f4').reshape(-1, nch)
        if not len(x):
            continue
        if head is None:
            head = x[:keep].copy()
        elif len(head) < keep:
            head = np.concatenate([head, x[:keep - len(head)]])
        tail = np.concatenate([tail, x])[-keep:]
        ax = np.abs(x)
        peak = np.maximum(peak, ax.max(axis=0))
        xd = x.astype(np.float64)
        ssum += xd.sum(axis=0)
        sqsum += (xd ** 2).sum(axis=0)
        c = ax >= FS
        fs_count += int(c.sum())
        fs_pairs += int((c[1:] & c[:-1]).sum())
        if is_pcm16:
            orbits |= int(np.bitwise_or.reduce(np.rint(x * 32768).astype(np.int32).ravel() & 0xFFFF))
        nz = np.flatnonzero(ax.max(axis=1) > 0)
        if len(nz) == 0:
            zrun += len(x)
        else:
            cand = zrun + int(nz[0])
            if cand > zbest:
                zbest, zbest_at = cand, n - zrun
            if len(nz) > 1:
                gaps = np.diff(nz) - 1
                g = int(gaps.argmax())
                if gaps[g] > zbest:
                    zbest, zbest_at = int(gaps[g]), n + int(nz[g]) + 1
            zrun = len(x) - 1 - int(nz[-1])
        if nch >= 2:
            lr += float((xd[:, 0] * xd[:, 1]).sum())
            mid = (xd[:, 0] + xd[:, 1]) / 2
            mid_sq += float((mid ** 2).sum())
            side_sq += float((((xd[:, 0] - xd[:, 1]) / 2) ** 2).sum())
            m32 = mid.astype(np.float32)
        else:
            m32 = x[:, 0]
        n += len(x)
        buf = np.concatenate([carry, m32])
        nseg = (len(buf) - nfft) // hop + 1 if len(buf) >= nfft else 0
        if nseg > 0:
            fr = np.lib.stride_tricks.sliding_window_view(buf, nfft)[::hop][:nseg]
            spec = np.fft.rfft(fr * win, axis=1)
            psd += (spec.real.astype(np.float64) ** 2 + spec.imag.astype(np.float64) ** 2).sum(axis=0)
            nframes_psd += nseg
            carry = buf[nseg * hop:]
        else:
            carry = buf
    proc.wait()
    errf.seek(0)
    err = errf.read().decode(errors='replace').strip()
    errf.close()
    if err:
        row['decode_warnings'] = err[:300]
        row['decode_error_lines'] = err.count('\n') + 1
    if zrun > zbest:
        zbest, zbest_at = zrun, n - zrun
    if n == 0:
        row['placeholder'] = 'no decodable audio'
        row['duration'] = 0.0
        return row
    if nframes_psd == 0:                                 # shorter than one FFT frame: zero-pad once
        buf = np.zeros(nfft, dtype=np.float64); buf[:len(carry)] = carry
        psd = np.abs(np.fft.rfft(buf * win)) ** 2
        nframes_psd = 1
    psd = psd / nframes_psd / wnorm
    psd[1:-1] *= 2                                        # one-sided density, FS^2/Hz
    freqs = np.fft.rfftfreq(nfft, 1 / sr)
    df = freqs[1]

    row['frames'] = n
    row['duration'] = n / sr
    rms_ch = np.sqrt(sqsum / n)
    dc = ssum / n
    rms_all = float(np.sqrt(sqsum.sum() / (n * nch)))
    row['peak_db'] = db(float(peak.max()))
    row['rms_db'] = db(rms_all)
    row['crest_db'] = row['peak_db'] - row['rms_db']
    row['dc_lsb'] = float(np.abs(dc).max() * 32768)
    row['fullscale_samples'] = fs_count
    row['fullscale_pairs'] = fs_pairs
    row['zero_run_max_s'] = zbest / sr
    row['zero_run_at_s'] = zbest_at / sr
    if is_pcm16:
        tz = 0
        while tz < 16 and not (orbits >> tz) & 1:
            tz += 1
        row['bits_used'] = 16 - tz
    if nch >= 2:
        row['rms_L_db'], row['rms_R_db'] = db(float(rms_ch[0])), db(float(rms_ch[1]))
        denom = math.sqrt(sqsum[0] * sqsum[1])
        row['lr_corr'] = lr / denom if denom > 0 else None
        row['rms_mid_db'] = db(math.sqrt(mid_sq / n))
        row['rms_side_db'] = db(math.sqrt(side_sq / n))
        row['fold_loss_db'] = row['rms_mid_db'] - db(math.sqrt((sqsum[0] + sqsum[1]) / (2 * n)))
        row['lr_identical'] = bool(side_sq == 0)
    # true peak (4x oversampling) is slow; skipped for MP3s unless ANALYZE_TRUE_PEAK_ALL=1
    row.update(loudness(path, nch, true_peak=TRUE_PEAK_ALL or p['codec'] != 'mp3'))

    # ---- spectrum (mono mid) ----
    total = float(psd[1:].sum() * df)
    if total > 0:
        be = []
        for lo, hi in BANDS:
            i0, i1 = np.searchsorted(freqs, lo), np.searchsorted(freqs, hi)
            i0 = max(i0, 1)
            be.append(db10(float(psd[i0:i1].sum() * df) / total) if i1 > i0 and lo < sr / 2 else None)
        row['band_db'] = be                              # dB re total energy
        to = third_oct_levels(freqs, psd, df)
        row['third_oct_db'] = [None if v is None else round(db10(v), 1) for v in to]
        cum = np.cumsum(psd[1:]) * df / total
        for q, name in [(0.01, 'f01'), (0.05, 'f05'), (0.5, 'f50'), (0.95, 'f95'), (0.99, 'f99'), (0.999, 'f999')]:
            row[name] = float(freqs[1:][min(np.searchsorted(cum, q), len(cum) - 1)])
        # low end: 1/3-octave-smoothed density, walk down from the strongest point in 20-1000 Hz
        logf = np.log2(np.maximum(freqs[1:], 1e-9))
        dens = psd[1:]
        cs = np.concatenate([[0], np.cumsum(dens)])
        lo_i = np.searchsorted(logf, logf - 1 / 6)
        hi_i = np.searchsorted(logf, logf + 1 / 6, side='right')
        sm = (cs[hi_i] - cs[lo_i]) / np.maximum(hi_i - lo_i, 1)
        smdb = 10 * np.log10(sm + 1e-30)
        f1 = freqs[1:]
        a, b = np.searchsorted(f1, 20), np.searchsorted(f1, min(1000, sr / 2 * 0.9))
        if b > a:
            pk = a + int(smdb[a:b].argmax())
            ref = smdb[pk]
            row['lf_peak_hz'] = float(f1[pk])

            def down(thr):
                i = pk
                while i > 0 and smdb[i] > ref - thr:
                    i -= 1
                return float(f1[i]) if smdb[i] <= ref - thr else None
            row['lo3_hz'], row['lo10_hz'], row['lo30_hz'] = down(3), down(10), down(30)
            if row['lo10_hz'] and row['lo30_hz'] and row['lo30_hz'] < row['lo10_hz']:
                row['lo_slope_db_oct'] = 20 / math.log2(row['lo10_hz'] / row['lo30_hz'])
            i20, i60 = np.searchsorted(f1, 20), np.searchsorted(f1, 60)
            row['sub60_db'] = db10(float(dens[i20:i60].sum() * df) / total)
        # high end: 300-Hz-smoothed density.  hf_edge = highest frequency still 15 dB above the
        # theoretical 16-bit quantisation-noise density; hf_cliff = steepest 1 kHz-wide drop above 2 kHz
        k = max(1, int(300 / df))
        sm2 = np.convolve(psd, np.ones(k) / k, mode='same')
        sm2db = 10 * np.log10(sm2 + 1e-30)
        qfloor = -98.1 - 10 * math.log10(sr / 2)
        top = sm2db[int(len(sm2db) * 0.97):-max(1, k // 2)]
        row['hf_floor_dbfs_hz'] = float(np.median(top)) if len(top) else float(sm2db[-1])
        above = np.flatnonzero(sm2db[:len(sm2db) - k // 2] > qfloor + 15)
        row['hf_edge_hz'] = float(freqs[above[-1]]) if len(above) else 0.0
        row['hf_to_nyquist'] = bool(row['hf_edge_hz'] > sr / 2 - 2 * k * df)
        i2k, span = np.searchsorted(freqs, 2000), int(1000 / df)
        if len(sm2db) - k // 2 - span > i2k:
            drop = sm2db[i2k:len(sm2db) - k // 2 - span] - sm2db[i2k + span:len(sm2db) - k // 2]
            j = int(drop.argmax())
            row['hf_cliff_hz'] = float(freqs[i2k + j + span // 2])
            row['hf_cliff_db'] = float(drop[j])
        row['hf_peak_density_db'] = float(sm2db[np.searchsorted(freqs, 200):].max())
        # density at a few fixed points relative to 1 kHz (EQ shape at a glance)
        ref1k = sm2db[np.searchsorted(freqs, 1000)] if sr / 2 > 1100 else None
        if ref1k is not None:
            row['rel1k_db'] = {str(fq): round(float(sm2db[np.searchsorted(freqs, fq)] - ref1k), 1)
                               for fq in (2000, 3000, 4000, 6000, 8000, 10000, 12000, 14000, 15000, 15500, 16000, 18000, 20000)
                               if fq < sr / 2 - 150}

    # ---- loop seam ----
    hd, tl = head.astype(np.float64), tail.astype(np.float64)
    both = np.concatenate([hd, tl]) if n > len(hd) else hd
    row['first_sample_lsb'] = [int(round(v * 32768)) for v in hd[0]]
    row['last_sample_lsb'] = [int(round(v * 32768)) for v in tl[-1]]
    if len(both) > 8:
        d1 = np.diff(both, axis=0)
        d2 = np.diff(both, n=2, axis=0)
        d1r = np.sqrt((d1 ** 2).mean(axis=0)) + 1e-12
        d2r = np.sqrt((d2 ** 2).mean(axis=0)) + 1e-12
        jump = np.abs(hd[0] - tl[-1])
        row['seam_jump_lsb'] = float(jump.max() * 32768)
        row['seam_jump_z'] = float((jump / d1r).max())                         # 1 = an ordinary sample step
        row['seam_slope_z'] = float((np.abs(hd[0] - (2 * tl[-1] - tl[-2])) / d2r).max())
        row['seam_jump_db_re_rms'] = db(float(jump.max())) - row['rms_db']
    hm, tm = hd.mean(axis=1), tl.mean(axis=1)

    def lvl(v):
        return db(float(np.sqrt((v ** 2).mean()))) - row['rms_db'] if len(v) else None
    w10, w100, w200 = int(sr * 0.01), int(sr * 0.1), int(sr * 0.2)
    row['head_10ms_db'], row['head_100ms_db'] = lvl(hm[:w10]), lvl(hm[:w100])
    row['tail_10ms_db'], row['tail_100ms_db'] = lvl(tm[-w10:]), lvl(tm[-w100:])
    row['lead_zero_s'] = float(np.argmax(np.abs(hd).max(axis=1) > 0) / sr) if np.abs(hd).max() > 0 else len(hd) / sr
    row['trail_zero_s'] = float(np.argmax(np.abs(tl[::-1]).max(axis=1) > 0) / sr) if np.abs(tl).max() > 0 else len(tl) / sr

    def fade_time(v):                                    # time until the 10 ms envelope first gets within 3 dB of file RMS
        nwin = len(v) // w10 if w10 else 0
        if nwin < 2:
            return None
        env = np.sqrt((v[:nwin * w10].reshape(nwin, w10) ** 2).mean(axis=1))
        ok = np.flatnonzero(env >= rms_all * 10 ** (-3 / 20))
        return float(ok[0] * 0.01) if len(ok) else None  # None = never within the 5 s kept
    row['fade_in_s'] = fade_time(hm)
    row['fade_out_s'] = fade_time(tm[::-1])
    if len(hm) >= 4 * w200 and len(tm) >= 4 * w200 and w200 >= 256:
        a, b = seg_bands(tm[-w200:], sr), seg_bands(hm[:w200], sr)
        row['seam_spec_dist_db'] = float(np.abs(a - b).mean())
        row['seam_level_step_db'] = lvl(hm[:w200]) - lvl(tm[-w200:])
        base = []
        for seg in (hm, tm):
            for i in range(0, len(seg) // w200 - 1):
                s1, s2 = seg_bands(seg[i * w200:(i + 1) * w200], sr), seg_bands(seg[(i + 1) * w200:(i + 2) * w200], sr)
                base.append(float(np.abs(s1 - s2).mean()))
        row['inner_spec_dist_db'] = float(np.median(base)) if base else None
    return row


# ----------------------------------------------------------------------------- output
def fmt(v, nd=1):
    if v is None:
        return ''
    if isinstance(v, float):
        return f'{v:.{nd}f}'
    return str(v)


COLS = [('path', 0), ('codec', 0), ('rate', 0), ('channels', 0), ('bits', 0), ('bitrate', 0), ('duration', 2),
        ('peak_db', 2), ('true_peak_db', 1), ('rms_db', 1), ('crest_db', 1), ('lufs', 1), ('lufs_mid', 1), ('lufs_R', 1),
        ('lra', 1), ('dc_lsb', 1), ('fullscale_samples', 0), ('fullscale_pairs', 0), ('bits_used', 0),
        ('lr_corr', 3), ('fold_loss_db', 2), ('lo3_hz', 0), ('lo10_hz', 0), ('lo30_hz', 0), ('lo_slope_db_oct', 0),
        ('lf_peak_hz', 0), ('sub60_db', 1), ('f01', 0), ('f05', 0), ('f50', 0), ('f95', 0), ('f99', 0),
        ('hf_edge_hz', 0), ('hf_floor_dbfs_hz', 0), ('hf_cliff_hz', 0), ('hf_cliff_db', 0), ('seam_jump_lsb', 0), ('seam_jump_z', 1), ('seam_slope_z', 1),
        ('head_10ms_db', 1), ('tail_10ms_db', 1), ('fade_in_s', 2), ('fade_out_s', 2), ('lead_zero_s', 3),
        ('trail_zero_s', 3), ('seam_level_step_db', 1), ('seam_spec_dist_db', 1), ('inner_spec_dist_db', 1),
        ('zero_run_max_s', 3), ('zero_run_at_s', 2), ('bad_bytes', 0), ('sha1', 0), ('placeholder', 0), ('error', 0)]


def loop_verdict(r):
    if r.get('placeholder') or r.get('error') or 'seam_jump_z' not in r:
        return ''
    z, s = r['seam_jump_z'], r.get('seam_slope_z', 0)
    quiet_ends = (r.get('head_10ms_db') or 0) < -20 and (r.get('tail_10ms_db') or 0) < -20
    if quiet_ends:
        return 'faded ends'
    if z <= 3 and s <= 4:
        return 'seamless cut'
    if z <= 6:
        return 'near-seamless'
    return f'click (z={z:.0f})'


def md_table(rows):
    print('| File | Format | Dur s | Peak dBFS | RMS dBFS | LUFS (file / R-only) | Low end −3 / −10 dB Hz | HF edge kHz | Loop seam | Notes |')
    print('|---|---|---|---|---|---|---|---|---|---|')
    for r in rows:
        if r.get('placeholder') or r.get('error'):
            print(f"| `{r['path']}` | {r.get('codec', '')} {r.get('rate', '')} | 0 | | | | | | | {r.get('placeholder') or r.get('error')} |")
            continue
        f = f"{r['codec'].replace('pcm_s16le', 'PCM16').replace('raw_mulaw', 'raw µ-law')} {r['rate'] / 1000:g}k {'st' if r['channels'] == 2 else 'mono'}"
        if r['codec'] == 'mp3':
            f += f" {r['bitrate'] // 1000}k"
        notes = []
        if r.get('fullscale_pairs'):
            notes.append(f"clip pairs {r['fullscale_pairs']}")
        if r.get('bad_bytes'):
            notes.append(f"**{r['bad_bytes']} B unreadable**")
        if r.get('lr_corr') is not None:
            notes.append('L=R' if r.get('lr_identical') else f"corr {r['lr_corr']:.2f}")
        if r.get('decode_error_lines'):
            notes.append(f"**{r['decode_error_lines']} decoder error lines**")
        if r.get('zero_run_max_s', 0) > 0.05:
            notes.append(f"zeros {r['zero_run_max_s']:.2f}s@{r['zero_run_at_s']:.1f}")
        lu = fmt(r.get('lufs')) + (' / ' + fmt(r.get('lufs_R')) if r.get('lufs_R') is not None else '')
        print(f"| `{r['path']}` | {f} | {r['duration']:.1f} | {r['peak_db']:.1f} | {r['rms_db']:.1f} | {lu} | "
              f"{fmt(r.get('lo3_hz'), 0) or '<20'} / {fmt(r.get('lo10_hz'), 0) or '<20'} | {r.get('hf_edge_hz', 0) / 1000:.1f} | {loop_verdict(r)} | {'; '.join(notes)} |")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('dir', help='directory to analyse (or output directory with --extract)')
    ap.add_argument('--extract', metavar='IMAGE', help='first extract all audio files from this FAT32 disk image (read-only)')
    ap.add_argument('--map', help='ddrescue map file of the image, to flag files touching unreadable sectors')
    ap.add_argument('-j', '--jobs', type=int, default=os.cpu_count())
    ap.add_argument('--md', action='store_true', help='print a markdown table instead of TSV')
    ap.add_argument('--only', help='regex: analyse only matching relative paths')
    ap.add_argument('--from-json', metavar='JSON', help='do not analyse; re-print the table from a saved _analysis.json')
    ap.add_argument('--out', help='basename for the .json/.tsv results (default DIR/_analysis)')
    a = ap.parse_args()
    if a.extract:
        os.makedirs(a.dir, exist_ok=True)
        extract(a.extract, a.dir, a.map)
        return
    if a.from_json:
        rows = [r for r in json.load(open(a.from_json)) if not a.only or re.search(a.only, r['path'])]
        if a.md:
            md_table(rows)
        else:
            print('\t'.join(c for c, _ in COLS) + '\tloop')
            for r in rows:
                print('\t'.join(fmt(r.get(c), nd) for c, nd in COLS) + '\t' + loop_verdict(r))
        return
    manifest = {}
    mp = os.path.join(a.dir, '_manifest.json')
    if os.path.exists(mp):
        manifest = json.load(open(mp))
    files = []
    for dp, _, fns in os.walk(a.dir):
        for fn in fns:
            rel = os.path.relpath(os.path.join(dp, fn), a.dir)
            if is_audio(fn) and (not a.only or re.search(a.only, rel)):
                files.append(rel)
    files.sort()
    with ProcessPoolExecutor(a.jobs) as ex:
        rows = list(ex.map(analyse, [(a.dir, f, manifest.get(f)) for f in files], chunksize=1))
    out = a.out or os.path.join(a.dir, '_analysis')
    json.dump(rows, open(out + '.json', 'w'), indent=1)
    with open(out + '.tsv', 'w') as f:
        f.write('\t'.join(c for c, _ in COLS) + '\tloop\n')
        for r in rows:
            f.write('\t'.join(fmt(r.get(c), nd) for c, nd in COLS) + '\t' + loop_verdict(r) + '\n')
    if a.md:
        md_table(rows)
    else:
        sys.stdout.write(open(out + '.tsv').read())
    print(f'# {len(rows)} files -> {out}.json / .tsv', file=sys.stderr)


if __name__ == '__main__':
    main()
