#!/usr/bin/env python3
"""Render the nursery Hatch's spoken content (jokes, phonics intermissions, song tags) from scripts/show/content/*.json.

Every spoken line has a ROLE; config.json maps role -> voice. Lines are rendered by the Home Assistant TTS webhook
(Kokoro voices, or the old Piper "lessac"), cached by (voice, text), cleaned up (highpass, loudnorm, 48 kHz mono s16,
silence trimmed) and assembled with the pauses the content asks for. Each finished piece is levelled to -16 LUFS
(true peak <= -1.5 dBTP) and written as 48 kHz mono 16-bit FLAC under extracted/sounds/ (served on :8099).

  scripts/show/build.py                       # everything (only changed pieces are rebuilt)
  scripts/show/build.py --only jokes          # jokes | phonics | tags
  scripts/show/build.py --voices '{"teller": "af_bella", "responder": "am_adam"}'   # or a path to a JSON file
  scripts/show/build.py --voices '{"responder": "lessac@1.4"}'   # fallback: old Piper voice pitched up 1.4 (kid)
  scripts/show/build.py --force               # re-render every line on the server even if cached
Nothing is played on any device."""
import argparse, concurrent.futures as cf, hashlib, io, json, os, re, subprocess, sys, time, urllib.error, urllib.request, wave
from email.utils import parsedate_to_datetime

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
CONTENT = os.path.join(HERE, 'content')
SOUNDS = os.path.join(ROOT, 'extracted', 'sounds')          # pushed to HA's www/hatch and the SD card (README)
CACHE = os.path.join(ROOT, 'extracted', 'show_cache')       # gitignored, not served
# The webhook id works like a password (HA webhooks are unauthenticated): keep it in the gitignored secrets.yaml.
_sec = open(os.path.join(ROOT, 'secrets.yaml')).read()
_u = re.search(r'^ha_url:\s*"?([^"\n]+)"?', _sec, re.M)
HA = (os.environ.get('HATCH_HA_URL') or (_u.group(1) if _u else 'http://homeassistant.local:8123')).rstrip('/')
_m = re.search(r'^ha_tts_webhook_id:\s*"?([^"\n]+)"?', _sec, re.M)
if not _m: sys.exit('secrets.yaml: add ha_tts_webhook_id (the Hatch TTS render webhook id from Home Assistant)')
WEBHOOK = HA + '/api/webhook/' + _m.group(1)
REMOTE_DIR = 'show'
PROC = 'p2'                    # bump when the per-clip processing chain changes (invalidates processed clips)
ASM = 'a3'                     # bump when assembly/levelling changes (rebuilds every piece)
TARGET_I, TARGET_TP, SR = -16.0, -1.5, 48000
SFX_I = -15.0                  # toots sit just above the voice (lower ones were inaudible on the small speaker)
BATCH = 40                     # the webhook queues up to 50
CB = os.environ.get('CHATTERBOX_DIR', os.path.expanduser('~/tts-eval'))    # Chatterbox (voices 'cb:<ref>' or 'cb:<ref>/<style>'): rendered locally
MARKUP = re.compile(r'\[([^\]]+)\]\(/[^)]*/\)')   # [text](/ipa/): misaki (Kokoro) pronunciation override


class RenderError(RuntimeError):
    pass


def log(*a):
    print(*a, flush=True)


def sha(s, n=16):
    return hashlib.sha1(s.encode()).hexdigest()[:n]


def ff(*args):
    r = subprocess.run(['ffmpeg', '-hide_banner', '-nostdin', '-loglevel', 'error', '-y', *args], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError('ffmpeg failed: ' + ' '.join(args) + '\n' + r.stderr[-2000:])


def plain(text):
    return MARKUP.sub(r'\1', text)


# ---------------------------------------------------------------- voices
SPEED = 1.0                    # Kokoro speaking speed for every voice (config.json "speed"; per role {"speed": ...})


def voice_spec(v):
    """'af_heart' | 'lessac' | 'lessac@1.4' | {'voice': 'af_heart', 'pitch': 1.0, 'tempo': 1.0, 'speed': 0.88}
    -> (name, pitch, tempo, speed). pitch + tempo together = a sped-up tape (chipmunk / Cinderella-mice voice)."""
    if isinstance(v, dict):
        return v['voice'], float(v.get('pitch', 1.0)), float(v.get('tempo', 1.0)), float(v.get('speed', SPEED))
    name, _, p = str(v).partition('@')
    return name, float(p or 1.0), 1.0, SPEED


class Line:
    """One TTS render: what is sent (voice, text) and how the clip is processed (pitch)."""
    def __init__(self, role, text, voices):
        if role not in voices:
            raise SystemExit(f'no voice configured for role "{role}" (config.json / --voices)')
        self.voice, self.pitch, self.tempo, self.speed = voice_spec(voices[role])
        self.piper = self.voice == 'lessac'
        self.cb = self.voice.startswith('cb:')                # Chatterbox: rendered locally, not by the HA webhook
        self.orig = text
        self.text = plain(text) if (self.piper or self.cb) else text   # Piper/Chatterbox would read the markup aloud
        if not 1 <= len(self.text) <= 300:
            raise SystemExit(f'text must be 1-300 chars: {self.text!r}')
        if self.piper or self.cb: self.speed = 1.0
        self.key = sha(f'{self.voice}|{self.text}' + (f'|s{self.speed:g}' if self.speed != 1 else ''))
        self.id = 'c' + self.key                               # [a-z0-9_]{1,40}, stable, re-POST overwrites
        self.raw = os.path.join(CACHE, 'raw', self.key + '.wav')
        pk = f'{self.key}_{PROC}' + (f'_p{self.pitch:g}' if self.pitch != 1 else '') + (f'_t{self.tempo:g}' if self.tempo != 1 else '')
        self.clip = os.path.join(CACHE, 'clip', pk + '.wav')

    def body(self):
        b = {'id': self.id, 'dir': REMOTE_DIR, 'text': self.text}
        if not self.piper:
            b['voice'] = self.voice
            if self.speed != 1: b['speed'] = self.speed
        return json.dumps(b).encode()

    def url(self):
        return f'{HA}/local/hatch/tts/{REMOTE_DIR}/{self.id}.wav'


# ---------------------------------------------------------------- HTTP rendering
def http(url, data=None, timeout=10, tries=4):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers={'Content-Type': 'application/json'} if data else {},
                                         method='POST' if data else 'GET')
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, r.read(), r.headers.get('Last-Modified')
        except urllib.error.HTTPError as e:
            return e.code, b'', None
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            last = e
            time.sleep(1 + 2 * i)
    raise RenderError(f'cannot reach {url}: {last}')


def wav_ok(b):
    """A complete WAV (not a 404 page, not a file still being written)."""
    if len(b) < 2000 or b[:4] != b'RIFF' or b[8:12] != b'WAVE':
        return False
    try:
        with wave.open(io.BytesIO(b)) as w:
            n = w.getnframes()
            return n >= w.getframerate() * 0.05 and len(b) >= 36 + n * w.getsampwidth() * w.getnchannels()
    except Exception:
        return False


def save(path, b):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.part'
    with open(tmp, 'wb') as f:
        f.write(b)
    os.replace(tmp, path)


def render_cb(lines, force=False):
    """Chatterbox lines: one local batch job (model loaded once, whisper-checked re-rolls), run under
    tts-eval/guard.sh, which pauses it whenever Playtime is on. Resumable: existing raw WAVs are skipped."""
    todo = list({l.key: l for l in lines if force or not os.path.exists(l.raw)}.values())
    if not todo:
        return
    if force:
        for l in todo:
            if os.path.exists(l.raw): os.remove(l.raw)
    jobs = []
    for l in todo:
        ref, _, style = l.voice[3:].partition('/')
        jobs.append({'out': l.raw, 'text': l.text, 'ref': ref, 'style': style or ref})
    os.makedirs(CACHE, exist_ok=True)
    jf = os.path.join(CACHE, 'cb_jobs.json')
    with open(jf, 'w') as f:
        json.dump(jobs, f, indent=1)
    log(f'Chatterbox: {len(jobs)} line(s) to render locally (log: {CACHE}/cb_batch.log)')
    with open(os.path.join(CACHE, 'cb_batch.log'), 'a') as lf:
        r = subprocess.run(['bash', '-c', f'cd {CB} && ./guard.sh {CB}/venv-chatterbox/bin/python cb_batch.py {jf}'],
                           stdout=lf, stderr=subprocess.STDOUT)
    missing = [l for l in todo if not os.path.exists(l.raw)]
    if r.returncode or missing:
        raise RenderError(f'Chatterbox batch failed (exit {r.returncode}, {len(missing)} missing); see {CACHE}/cb_batch.log')


def cb_fallback(lines, fallback):
    """Whisper-check every Chatterbox raw (cached in <raw>.score); a line scoring < 0.6 (mumbled or silent; short
    lines are Chatterbox's weak spot) is rendered with the role's Kokoro voice and that WAV replaces the raw."""
    sys.path.insert(0, CB)
    from common import transcribe, score
    bad = []
    for l in {l.key: l for l in lines if l.cb}.values():
        sf = l.raw + '.score'
        if not os.path.exists(sf) or os.path.getmtime(sf) < os.path.getmtime(l.raw):
            sc = score(l.text, transcribe(l.raw))
            with open(sf, 'w') as f: f.write(f'{sc:.2f}')
        if float(open(sf).read()) < 0.6 and not os.path.exists(l.raw + '.kokoro'):
            bad.append(l)
    if not bad:
        return
    log(f'Chatterbox: {len(bad)} line(s) failed the whisper check -> Kokoro fallback')
    kl = []
    for l in bad:
        k = Line.__new__(Line); k.__dict__.update(l.__dict__)
        k.voice, k.cb, k.text, k.speed = fallback[l.voice.split('/')[0]], False, l.orig, SPEED
        k.key = sha(f'{k.voice}|{k.text}' + (f'|s{k.speed:g}' if k.speed != 1 else ''))
        k.id, k.raw = 'c' + k.key, os.path.join(CACHE, 'raw', k.key + '.wav')
        kl.append((l, k))
        log(f'  {l.voice} -> {k.voice}: {l.text!r}')
    render([k for _, k in kl])
    for l, k in kl:
        os.replace(l.raw, l.raw + '.cb.wav')                   # keep the Chatterbox take
        with open(k.raw, 'rb') as a, open(l.raw, 'wb') as b: b.write(a.read())
        open(l.raw + '.kokoro', 'w').close()
        if os.path.exists(l.clip): os.remove(l.clip)            # re-process this clip


def render(lines, force=False):
    """Make sure every line's raw WAV is in the local cache, rendering missing ones in batches of <= BATCH."""
    render_cb([l for l in lines if l.cb], force)
    lines = [l for l in lines if not l.cb]
    todo = list({l.key: l for l in lines if force or not os.path.exists(l.raw)}.values())
    if not todo:
        return
    log(f'TTS: {len(todo)} line(s) to fetch/render')
    for bi in range(0, len(todo), BATCH):
        batch, pending, posted = todo[bi:bi + BATCH], {}, {}
        for l in batch:
            if not force:   # same voice+text -> same id: an earlier run may already have rendered it
                st, b, _ = http(l.url())
                if st == 200 and wav_ok(b):
                    save(l.raw, b)
                    continue
            http(WEBHOOK, l.body())
            pending[l.key], posted[l.key] = l, time.time()
        for attempt in (1, 2):
            deadline = time.time() + 30 + 3 * len(pending)
            while pending and time.time() < deadline:
                time.sleep(1.0)
                misses = 0
                for k, l in list(pending.items()):        # the queue is FIFO: stop scanning after a few misses
                    st, b, lm = http(l.url())
                    fresh = not force or (lm and parsedate_to_datetime(lm).timestamp() >= posted[k] - 2)
                    if st == 200 and fresh and wav_ok(b):
                        save(l.raw, b)
                        del pending[k]
                    else:
                        misses += 1
                        if misses >= 3 and time.time() < deadline - 5:
                            break
            if pending and attempt == 1:
                log(f'  {len(pending)} render(s) late, re-sending once')
                for k, l in pending.items():
                    http(WEBHOOK, l.body())
                    posted[k] = time.time()
        if pending:
            bad = '\n'.join(f'  id={l.id} voice={l.voice} text={l.text!r}' for l in pending.values())
            raise RenderError(f'{len(pending)} TTS render(s) never appeared at {HA}/local/hatch/tts/{REMOTE_DIR}/ '
                              f'(an unknown voice name or invalid id writes nothing; the webhook always answers 200):\n{bad}')
        log(f'  batch {bi // BATCH + 1}: {len(batch)} ok')


# ---------------------------------------------------------------- clip processing
def loud_measure(src, pre='', loop=0):
    af = (pre + ',' if pre else '') + f'loudnorm=I={TARGET_I}:TP={TARGET_TP}:LRA=11:print_format=json'
    r = subprocess.run(['ffmpeg', '-hide_banner', '-nostdin', *(['-stream_loop', str(loop)] if loop else []), '-i', src,
                        '-af', af, '-f', 'null', '-'], capture_output=True, text=True)
    m = re.search(r'\{[^{}]*"input_i"[^{}]*\}', r.stderr)
    if not m:
        raise RuntimeError(f'loudness measure failed for {src}:\n{r.stderr[-1500:]}')
    return json.loads(m.group(0))


def normalize(src, dst, pitch=1.0, target=TARGET_I, tempo=1.0):
    """highpass -> (kid pitch) -> two-pass loudnorm -> 48 kHz mono s16, leading/trailing silence trimmed. WAV out."""
    pre = 'highpass=f=150:poles=2' + (f',rubberband=pitch={pitch:g}:tempo={tempo:g}' if pitch != 1 or tempo != 1 else '')
    trim = ('silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.03,areverse,'
            'silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.06,areverse,afade=t=in:d=0.005')
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    stage, tmp = dst[:-4] + '.stage.wav', dst[:-4] + '.part.wav'
    # 1) filter, trim, 48 kHz (float stage so nothing clips before levelling)
    ff('-i', src, '-af', f'{pre},aresample={SR},{trim}', '-ac', '1', '-ar', str(SR), '-c:a', 'pcm_f32le', stage)
    # 2) measure; a clip shorter than the 400 ms loudness block (a lone "kuh") measures -inf, so measure it looped
    m = loud_measure(stage)
    if m['input_i'] in ('-inf', 'inf') or float(m['input_i']) < -60 or duration(stage) < 1.2:
        m = loud_measure(stage, loop=int(3 / max(duration(stage), 0.05)) + 1)
    # 3) two-pass (linear) loudnorm to the target
    ln = (f'loudnorm=I={target}:TP={TARGET_TP}:LRA=11:measured_I={m["input_i"]}:measured_TP={m["input_tp"]}:'
          f'measured_LRA={m["input_lra"]}:measured_thresh={m["input_thresh"]}:offset={m["target_offset"]}:linear=true')
    ff('-i', stage, '-af', f'{ln},aresample={SR}', '-ac', '1', '-ar', str(SR), '-sample_fmt', 's16', tmp)
    os.replace(tmp, dst)
    os.remove(stage)


def sfx_clip(name):
    src = os.path.join(SOUNDS, 'sfx', name + '.flac')
    if not os.path.exists(src):
        raise SystemExit(f'missing sound effect {src}')
    dst = os.path.join(CACHE, 'clip', f'sfx_{name}_{PROC}_{int(os.path.getmtime(src))}.wav')
    if not os.path.exists(dst):
        normalize(src, dst, target=SFX_I)
    return dst


def read_pcm(path):
    with wave.open(path) as w:
        assert w.getframerate() == SR and w.getnchannels() == 1 and w.getsampwidth() == 2, path
        return w.readframes(w.getnframes())


# ---------------------------------------------------------------- planning
def plan(item, timing, mode, voices, giggle=None):
    """Turn a content item into parts: ('line', Line, trim_end) | ('sfx', name) | ('sil', seconds).
    mode 'call': responder lines become call_gap seconds of silence (the child answers); otherwise all are voiced."""
    parts, prev, explicit, after_gap = [('sil', timing['lead'])], None, None, False
    for seg in item['segments']:
        if 'pause' in seg:
            explicit = float(seg['pause'])
            continue
        role = seg.get('role', 'sfx' if 'sfx' in seg else None)
        if mode == 'call' and role == 'responder':
            parts.append(('sil', float(seg.get('call_gap', 3.0))))
            prev, explicit, after_gap = role, None, True
            continue
        if prev is not None:
            if explicit is not None:
                gap = explicit
            elif after_gap:
                gap = 0.0                                   # the call gap already holds the beat
            elif seg.get('cue') == 'punch':
                gap = timing['beat']
            else:
                gap = timing['same_speaker'] if role == prev else timing['turn']
            if gap > 0:
                parts.append(('sil', gap))
        if seg.get('cue') in ('punch', 'answer'):
            parts.append(('cue', seg['cue']))               # zero-length marker: when the punchline starts (for the Talk face)
        if 'sfx' in seg:
            parts.append(('sfx', seg['sfx']))
        else:
            parts.append(('line', Line(role, seg['text'], voices), float(seg.get('trim_end', 0))))
        prev, explicit, after_gap = role, None, False
    if giggle:
        parts += [('sil', 0.4), ('line', Line(giggle.get('role', 'teller'), giggle['text'], voices), 0.0)]
    parts.append(('sil', timing['tail']))
    return parts


def recipe(parts):
    # sfx parts carry their source file's mtime, so replacing a toot sample rebuilds the pieces that use it
    def ident(p):
        if p[0] == 'line': return p[1].clip
        if p[0] == 'sfx': return f"{p[1]}@{int(os.path.getmtime(os.path.join(SOUNDS, 'sfx', p[1] + '.flac')))}"
        return p[1]
    return sha(json.dumps([[p[0], ident(p), *p[2:]] for p in parts if p[0] != 'cue']) + PROC + ASM + f'{TARGET_I}{TARGET_TP}{SFX_I}', 20)


# ---------------------------------------------------------------- assembly
def cue_times(parts):
    """Seconds from the start of the piece to each cue marker, from the same clips assemble() concatenates."""
    t, cues = 0.0, {}
    for p in parts:
        if p[0] == 'cue': cues.setdefault(p[1], round(t, 2))
        elif p[0] == 'sil': t += p[1]
        elif p[0] == 'sfx': t += len(read_pcm(sfx_clip(p[1]))) / 2 / SR
        else: t += max(0.0, len(read_pcm(p[1].clip)) / 2 / SR - p[2])
    return cues


def assemble(parts, out):
    pcm = bytearray()
    for p in parts:
        if p[0] == 'cue':
            continue
        if p[0] == 'sil':
            pcm += b'\0\0' * int(round(p[1] * SR))
        elif p[0] == 'sfx':
            pcm += read_pcm(sfx_clip(p[1]))
        else:
            b = read_pcm(p[1].clip)
            if p[2] > 0:                                   # cut off the end (interrupting cow), 15 ms fade
                b = bytearray(b[:max(2, len(b) - int(p[2] * SR) * 2)])
                n = min(int(0.015 * SR), len(b) // 2)
                for i in range(n):
                    j = len(b) - 2 * (n - i)
                    v = int.from_bytes(b[j:j + 2], 'little', signed=True) * (n - i - 1) // n
                    b[j:j + 2] = v.to_bytes(2, 'little', signed=True)
            pcm += b
    os.makedirs(os.path.dirname(out), exist_ok=True)
    work = os.path.join(CACHE, 'work')
    os.makedirs(work, exist_ok=True)
    base = os.path.join(work, sha(out, 12))
    with wave.open(base + '_cat.wav', 'wb') as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(SR)
        w.writeframes(bytes(pcm))
    # Level the whole piece to -16 LUFS integrated with true peak <= -1.5 dBTP (gain, plus a limiter only if needed).
    # Speech peaks are high relative to its loudness, so the limiter eats some level: re-measure and correct the gain.
    m = loud_measure(base + '_cat.wav')
    gain = TARGET_I - float(m['input_i'])
    for _ in range(5):
        af = f'volume={gain:.2f}dB'
        if float(m['input_tp']) + gain > TARGET_TP - 0.5:   # sample-peak limiter with margin for inter-sample peaks
            af += f',alimiter=limit={10 ** ((TARGET_TP - 1.2) / 20):.4f}:attack=2:release=40:level=false'
        ff('-i', base + '_cat.wav', '-af', af, '-ar', str(SR), '-ac', '1', '-sample_fmt', 's16', base + '_lev.wav')
        got = loud_measure(base + '_lev.wav')
        miss = TARGET_I - float(got['input_i'])
        if abs(miss) < 0.15 and float(got['input_tp']) <= TARGET_TP - 0.2:
            break
        gain += miss
    # WAV first, then FLAC (loudnorm straight into the FLAC encoder failed before).
    ff('-i', base + '_lev.wav', '-c:a', 'flac', '-sample_fmt', 's16', '-ar', str(SR), '-ac', '1', base + '.flac')
    os.replace(base + '.flac', out)
    for s in ('_cat.wav', '_lev.wav'):
        os.remove(base + s)


# ---------------------------------------------------------------- content -> jobs
def load(name):
    with open(os.path.join(CONTENT, name)) as f:
        return json.load(f)


def jobs_jokes(voices, giggle):
    d = load('jokes.json')
    t, out = d['timing'], os.path.join(SOUNDS, 'jokes')
    jobs = []
    for it in d['knock_knock']:
        jobs.append((os.path.join(out, 'call', it['id'] + '.flac'), plan(it, t, 'call', voices, giggle), it))
        jobs.append((os.path.join(out, 'duet', it['id'] + '.flac'), plan(it, t, 'duet', voices, giggle), it))
    for it in d['qa']:
        jobs.append((os.path.join(out, 'qa', it['id'] + '.flac'), plan(it, t, 'qa', voices, giggle), it))
    return jobs


def jobs_phonics(voices, giggle):
    d = load('phonics.json')
    return [(os.path.join(SOUNDS, 'learn', it['id'] + '.flac'), plan(it, d['timing'], 'voiced', voices), it) for it in d['items']]


def jobs_tags(voices, giggle):
    d = load('tags.json')
    return [(os.path.join(SOUNDS, 'tags', it['id'] + '.flac'), plan(it, d['timing'], 'voiced', voices), it) for it in d['items']]


def jobs_scenes(voices, giggle):
    d = load('scenes.json')
    return [(os.path.join(SOUNDS, 'scenes', it['id'] + '.flac'), plan(it, d['timing'], 'voiced', voices), it) for it in d['items']]


def duration(path):
    return float(subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', path]))


def write_learn_index(jobs):
    idx = []
    for out, _, it in jobs:
        e = {'file': 'learn/' + os.path.basename(out), 'id': it['id'], 'type': it['type'], 'display': it['display'],
             'duration': round(duration(out), 2)}
        if it['type'] == 'letter':
            e.update(letter=it['letter'], word=it['word'])
        else:
            e['word'] = it['word']
            if 'rhymes' in it:
                e['rhymes'] = it['rhymes']
        e['script'] = ' / '.join(plain(s['text']) for s in it['segments'] if 'text' in s)
        idx.append(e)
    with open(os.path.join(SOUNDS, 'learn', 'index.json'), 'w') as f:
        json.dump({'base_url': 'http://192.168.1.41:8123/local/hatch/show/', 'items': idx}, f, indent=1, ensure_ascii=False)
    log(f'wrote learn/index.json ({len(idx)} items)')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--only', choices=['jokes', 'phonics', 'tags', 'scenes'], action='append', help='build only this group (repeatable)')
    ap.add_argument('--voices', help='role->voice JSON (inline or a file path), merged over config.json')
    ap.add_argument('--force', action='store_true', help='re-render every line on the server, ignoring caches')
    ap.add_argument('--jobs', type=int, default=os.cpu_count() or 4)
    ap.add_argument('--dry-run', action='store_true', help='plan and list renders, touch nothing')
    a = ap.parse_args()

    cfg = json.load(open(os.path.join(HERE, 'config.json')))
    global SPEED; SPEED = float(cfg.get('speed', 1.0))
    voices = dict(cfg['voices'])
    if a.voices:
        voices.update(json.load(open(a.voices)) if os.path.exists(a.voices) else json.loads(a.voices))
    giggle = cfg.get('giggle')
    groups = a.only or ['jokes', 'phonics', 'tags', 'scenes']
    log('voices: ' + ', '.join(f'{k}={v}' for k, v in voices.items()) + (f' | giggle: {giggle["text"]}' if giggle else ' | no giggle'))

    builders = {'jokes': jobs_jokes, 'phonics': jobs_phonics, 'tags': jobs_tags, 'scenes': jobs_scenes}
    jobs = {g: builders[g](voices, giggle) for g in groups}
    alljobs = [j for g in groups for j in jobs[g]]
    lines = [p[1] for _, parts, _ in alljobs for p in parts if p[0] == 'line']
    uniq = list({l.key: l for l in lines}.values())
    log(f'{len(alljobs)} pieces, {len(uniq)} distinct lines')
    if a.dry_run:
        for l in uniq:
            log(f'  {"cached " if os.path.exists(l.raw) else "RENDER "} {l.voice:10} {l.text}')
        return

    render(uniq, force=a.force)
    if any(l.cb for l in uniq):
        cb_fallback(uniq, cfg.get('cb_fallback', {}))

    todo_clips = [l for l in uniq if a.force or not os.path.exists(l.clip)]
    with cf.ThreadPoolExecutor(a.jobs) as ex:
        list(ex.map(lambda l: normalize(l.raw, l.clip, l.pitch, tempo=l.tempo), todo_clips))
    for name in {p[1] for _, parts, _ in alljobs for p in parts if p[0] == 'sfx'}:
        sfx_clip(name)
    log(f'processed {len(todo_clips)} clip(s)')

    man_path = os.path.join(CACHE, 'outputs.json')
    manifest = json.load(open(man_path)) if os.path.exists(man_path) else {}
    build = [(out, parts) for out, parts, _ in alljobs
             if a.force or manifest.get(os.path.relpath(out, SOUNDS)) != recipe(parts) or not os.path.exists(out)]

    def one(job):
        out, parts = job
        assemble(parts, out)
        return out, parts
    with cf.ThreadPoolExecutor(a.jobs) as ex:
        for out, parts in ex.map(one, build):
            manifest[os.path.relpath(out, SOUNDS)] = recipe(parts)
            log(f'  built {os.path.relpath(out, SOUNDS)}  {duration(out):.1f}s')
    os.makedirs(CACHE, exist_ok=True)
    with open(man_path, 'w') as f:
        json.dump(manifest, f, indent=1, sort_keys=True)
    cues_path = os.path.join(SOUNDS, 'cues.json')            # punchline times for the show's Talk face
    cues = json.load(open(cues_path)) if os.path.exists(cues_path) else {}
    for out, parts, _ in alljobs:
        c = cue_times(parts)
        if c: cues[os.path.relpath(out, SOUNDS)] = c
    with open(cues_path + '.part', 'w') as f:
        json.dump(cues, f, indent=1, sort_keys=True)
    os.replace(cues_path + '.part', cues_path)
    log(f'wrote cues.json ({len(cues)} pieces with a punchline)')
    if 'phonics' in groups:
        write_learn_index(jobs['phonics'])
    log(f'done: {len(build)} built, {len(alljobs) - len(build)} unchanged')


if __name__ == '__main__':
    try:
        main()
    except RenderError as e:
        sys.exit(f'ERROR: {e}')
