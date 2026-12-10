#!/usr/bin/env python3
"""Spotify Connect -> Hatch bridge.

Runs librespot (a Spotify Connect receiver: the Hatch appears in the Spotify app's device list) with its pipe
backend, reads its 44.1 kHz stereo PCM at real-time pace, and serves it as a 48 kHz mono MP3 stream that the Hatch
plays (never 44.1 kHz, which this hardware plays at half speed):

  GET /spotify.mp3   the live stream. A new listener first gets the last few seconds (HATCH_BACKLOG_S), so the
                     Hatch starts with a full buffer on a weak link; gaps (pause, buffering) are sent as silence so
                     the connection never starves. Home Assistant starts and stops the Hatch (see README).
  GET /status        JSON: librespot running, listeners, current track, last player event, control mode, and
                     lag_s: how far the furthest-behind listener trails librespot (its starting backlog plus what is
                     queued for it), so a controller can let the Hatch finish a story's last seconds before stopping it;
                     session_dead_s: seconds since librespot's connection to Spotify closed (null otherwise);
                     session_up_s: seconds since librespot signed in (null while restarting or dead): wait for a few
                     seconds of it before sending a play; spirc_fault_s: seconds since librespot's Connect task last
                     shut down unexpectedly (a request hit a dead session); position: the play position, from
                     librespot's events (position_ms now, extrapolated while playing, frozen when playback ends).
  POST /event        from spotify_event.py (localhost only): drives the Hatch in direct mode.

Who starts and stops the Hatch:
  Home Assistant (HATCH_SPOTIFY_WEBHOOK set): an HA automation, with the household's guards (homeassistant/).
  Direct (HATCH_HOST + HATCH_API_KEY set, no webhook, or HATCH_CONTROL=direct): this bridge, over ESPHome's API,
  for setups without Home Assistant (hatch_direct.py). HATCH_CONTROL=none: nothing; start the stream yourself.

Volume: the Spotify app's slider drives the Hatch's own volume (Home Assistant sets it from librespot's
volume_changed events). With HATCH_SYNC_VOLUME=1 (default) librespot outputs float samples and the bridge undoes its
software volume, so the slider is applied once, on the Hatch, with no loss of resolution.

Kid-safe: with HATCH_BLOCK_EXPLICIT=1 (default) a track Spotify marks explicit plays as silence.
librespot keeps its own encrypted audio cache (SPOTIFY_CACHE_LIMIT); this bridge never writes audio to disk."""
import array, collections, io, json, math, os, queue, re, shutil, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

E = os.environ.get
NAME = E('SPOTIFY_NAME', 'Nursery Hatch')
STATE, CACHE = E('SPOTIFY_STATE', '/state'), E('SPOTIFY_CACHE', '/cache')
PORT = int(E('HATCH_STREAM_PORT', '8097'))
BLOCK_EXPLICIT = E('HATCH_BLOCK_EXPLICIT', '1') == '1'
BACKLOG_S = float(E('HATCH_BACKLOG_S', '6'))
MP3_KBPS = E('HATCH_MP3_KBPS', '128')
AF = E('HATCH_AF', 'pan=mono|c0=0.5*c0+0.5*c1,highpass=f=150,volume=6dB,alimiter=limit=0.89:level=false,aresample=48000')
LIBRESPOT = E('LIBRESPOT', 'librespot')
SYNC_VOLUME = E('HATCH_SYNC_VOLUME', '1') == '1'
RATE, CH = 44100, 2
SAMPLE = 4 if SYNC_VOLUME else 2         # F32 (volume undone here) or S16
BPS = RATE * CH * SAMPLE                 # bytes per second
TICK = 0.02
# How far a listener may fall behind before it is dropped. A Hatch on weak Wi-Fi can stall for many seconds; while it
# does, its audio queues here and goes out in a burst when the link recovers, refilling the Hatch's buffer.
LISTENER_SLACK_S = float(E('HATCH_LISTENER_SLACK_S', '60'))
FRAME = CH * SAMPLE

def log(*a): print(time.strftime('%H:%M:%S'), *a, flush=True)

lock = threading.Lock()
listeners = set()                         # one queue per connected client
lag_base = {}                             # queue -> seconds of backlog it started with
ring = collections.deque()                # recent chunks for a new listener
ring_bytes = 0
status = {'librespot': False, 'since': None}
proc = {'p': None}                        # the running librespot
# librespot's connection to Spotify: dead_since = when it logged a closed connection or an invalidated session and
# hasn't signed in again since; up_since = when this librespot signed in (None until it has).
session = {'dead_since': None, 'up_since': None, 'spirc_fault': None}
# The play position from librespot's events: state is the last of playing/paused/stopped/end_of_track/
# session_disconnected/unavailable; position_ms was right at ts.
position = {'state': None, 'track_id': None, 'position_ms': None, 'ts': None}
pos_lock = threading.Lock()               # /event writes position from one thread, /status reads it from another
# After a closed connection or an invalidated session, give librespot this long to sign in again by itself before the
# heal restarts it: a parent on another account picking the device logs "Invalidating session" before its sign-in (#61).
HEAL_WAIT_S = 30
last_listener_change = 0.0
HEAL_GAP_S = 60                           # after a restart, wait this long before another; doubles while sign-ins keep dying
heal_state = {'last': 0.0, 'gap': 0}

def event_hook():
    """librespot runs --onevent directly, so the hook must be executable: keep an executable copy in the state dir
    (the image's copy may lack the exec bit, and the container runs as an unprivileged user)."""
    import shutil
    src = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'spotify_event.py')
    dst = os.path.join(STATE, 'spotify_event.py')
    shutil.copyfile(src, dst); os.chmod(dst, 0o755)
    return dst

def pin_account():
    """SPOTIFY_LOCK_USER: the only account this bridge may run as. Keeps a pinned copy of that account's stored
    credentials (credentials.<user>.json) and puts it back whenever credentials.json belongs to anyone else."""
    user = E('SPOTIFY_LOCK_USER')
    if not user: return
    sysdir = os.path.join(STATE, 'system'); cur = os.path.join(sysdir, 'credentials.json'); pin = os.path.join(sysdir, f'credentials.{user}.json')
    def owner(path):
        try:
            with open(path) as f: return json.load(f).get('username')
        except Exception: return None
    who = owner(cur)
    if who == user:
        if owner(pin) != user:
            shutil.copyfile(cur, pin); os.chmod(pin, 0o600); log('pinned the stored credentials of', user)
    elif owner(pin) == user:
        if who: shutil.copyfile(cur, os.path.join(sysdir, f'credentials.{who}.rejected.json'))
        shutil.copyfile(pin, cur); log('credentials belonged to', repr(who), '- restored', user)
    else:
        log('WARNING: credentials belong to', repr(who), 'and no pinned copy of', user, 'exists')


def librespot_cmd():
    c = [LIBRESPOT, '--name', NAME, '--device-type', 'speaker', '--backend', 'pipe', '--format', 'F32' if SYNC_VOLUME else 'S16',
         '--bitrate', E('SPOTIFY_BITRATE', '320'), '--initial-volume', E('SPOTIFY_INITIAL_VOLUME', '100'), '--volume-ctrl', E('SPOTIFY_VOLUME_CTRL', 'linear'),
         '--enable-volume-normalisation', '--system-cache', os.path.join(STATE, 'system'),
         '--onevent', E('SPOTIFY_ONEVENT') or event_hook()]
    if E('SPOTIFY_CACHE_LIMIT', '20G') == '0': c += ['--disable-audio-cache']
    else: c += ['--cache', CACHE, '--cache-size-limit', E('SPOTIFY_CACHE_LIMIT', '20G')]
    # Autoplay off: when an album or queue ends, playback ends (Home Assistant ends story time on that), instead of
    # Spotify carrying on with "similar" content. SPOTIFY_AUTOPLAY=client follows the app's own setting.
    if E('SPOTIFY_AUTOPLAY', 'off') in ('on', 'off'): c += ['--autoplay', E('SPOTIFY_AUTOPLAY', 'off')]
    # 2026-12-03: discovery (zeroconf) lets ANY Spotify app on the Wi-Fi sign the bridge into its own account; another account's
    # phone did on 2026-12-03 and every bedtime story failed (Home Assistant's API account could no longer see the Hatch,
    # and that session couldn't decrypt the tracks). SPOTIFY_DISCOVERY=off: librespot signs in with the stored
    # credentials only; the Hatch still shows in that account's Spotify apps through Spotify's cloud.
    if E('SPOTIFY_DISCOVERY', 'on') == 'off':
        c += ['--disable-discovery']
    else:
        if E('SPOTIFY_ZEROCONF_PORT'): c += ['--zeroconf-port', E('SPOTIFY_ZEROCONF_PORT')]
        # Advertise only the LAN address: with host networking, librespot may otherwise announce a Docker bridge
        # address (e.g. 192.168.16.1) that phones cannot reach.
        if E('SPOTIFY_ZEROCONF_INTERFACE'): c += ['--zeroconf-interface', E('SPOTIFY_ZEROCONF_INTERFACE')]
    c += E('SPOTIFY_EXTRA_ARGS', '').split()
    return c

_mute = {'mtime': 0, 'explicit': False}
def muted():
    """True while the current track is explicit and blocking is on (track.json written by spotify_event.py)."""
    if not BLOCK_EXPLICIT: return False
    p = os.path.join(STATE, 'track.json')
    try:
        m = os.stat(p).st_mtime
        if m != _mute['mtime']:
            _mute['mtime'] = m; was = _mute['explicit']
            _mute['explicit'] = str(json.load(open(p)).get('is_explicit', '')).lower() == 'true'
            if _mute['explicit'] != was: log('explicit track: muted' if _mute['explicit'] else 'track not explicit: unmuted')
    except (OSError, ValueError): pass
    return _mute['explicit']

_vol = {'mtime': 0, 'gain': 1.0}
def unvolume_gain():
    """1 / librespot's linear software volume (volume.json, written by spotify_event.py); 0 = muted."""
    p = os.path.join(STATE, 'volume.json')
    try:
        m = os.stat(p).st_mtime
        if m != _vol['mtime']:
            _vol['mtime'] = m; v = int(json.load(open(p)).get('volume', 65535))
            _vol['gain'] = 0.0 if v <= 0 else min(65535 / v, 1000.0)
            log('spotify volume %d%%: bridge gain x%.2f' % (round(v * 100 / 65535), _vol['gain']))
    except (OSError, ValueError, TypeError): pass
    return _vol['gain']

def unvolume(out):
    if not SYNC_VOLUME: return out
    g = unvolume_gain()
    if g == 1.0: return out
    if g == 0.0: return bytes(len(out))
    a = array.array('f'); a.frombytes(out)
    return array.array('f', [x * g for x in a]).tobytes()

def broadcast(chunk):
    global ring_bytes, last_listener_change
    with lock:
        ring.append(chunk); ring_bytes += len(chunk)
        while ring_bytes > BACKLOG_S * BPS: ring_bytes -= len(ring.popleft())
        for q in list(listeners):
            try: q.put_nowait(chunk)
            except queue.Full:                                       # LISTENER_SLACK_S behind: gone
                listeners.discard(q); lag_base.pop(q, None); end_listener(q); last_listener_change = time.time()

def end_listener(q):
    """Tell a listener's feeder to finish, without ever blocking: this runs under `lock`, and a blocking put on a
    full queue froze the whole bridge (every stream and /status) until the socket broke (2026-10-15, ~25 s)."""
    try: q.get_nowait()
    except queue.Empty: pass
    try: q.put_nowait(None)
    except queue.Full: pass

def pump():
    """Run librespot forever; consume its PCM at real-time pace, silence when it has nothing."""
    os.makedirs(os.path.join(STATE, 'system'), exist_ok=True)
    while True:
        pin_account()
        log('starting librespot as', repr(NAME))
        env = dict(os.environ)
        # librespot's default filter plus the session's debug lines: a keep-alive timeout ends the session with only
        # "Shutdown: Invalidating session" at debug level.
        env.setdefault('RUST_LOG', 'libmdns=info,librespot=info,librespot_core::session=debug')
        env['NO_COLOR'] = '1'                    # classify() reads env_logger's plain format; colour would hide every line
        p = subprocess.Popen(librespot_cmd(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0, env=env)
        session.update(dead_since=None, up_since=None); proc['p'] = p
        threading.Thread(target=watch_log, args=(p,), daemon=True).start()
        fd = p.stdout.fileno(); os.set_blocking(fd, False)
        # Pipe slack: with the volume undone here the pipe stays at its default ~0.2 s, so a slider move and the
        # matching gain change line up; without it, ~6 s of slack for librespot.
        if not SYNC_VOLUME:
            try:
                import fcntl; fcntl.fcntl(fd, 1031, 1 << 20)     # F_SETPIPE_SZ
            except (OSError, ImportError): pass
        status.update(librespot=True, since=time.time())
        buf = bytearray(); t0 = time.monotonic(); sent = 0
        while p.poll() is None:
            time.sleep(TICK)
            due = (int((time.monotonic() - t0) * BPS) // FRAME) * FRAME - sent
            if due <= 0: continue
            if due > BPS:                                         # we were starved of CPU: resync, don't burst
                t0 = time.monotonic(); sent = 0; continue
            try:
                while len(buf) < due:
                    b = os.read(fd, max(due - len(buf), 4096))
                    if not b: break
                    buf += b
            except BlockingIOError: pass
            take = min(len(buf) // FRAME * FRAME, due)            # whole frames only, or the channels swap
            out = unvolume(bytes(buf[:take])); del buf[:take]
            if take < due: out += bytes(due - take)               # paused / buffering: silence
            if muted(): out = bytes(len(out))
            broadcast(out); sent += due
        status.update(librespot=False); log('librespot exited with', p.returncode, '- restarting in 3 s')
        try: note_position({'event': 'librespot_exited', 'ts': time.time()})   # its playback ended with it (#61)
        except Exception as e: log('position:', type(e).__name__, e)            # never let this thread die
        time.sleep(3)

LOG_LINE = re.compile(r'\[\S+\s+[A-Z]+\s+([\w:]+)\]\s?(.*)')
def classify(line):
    """What a librespot log line says about its session: 'dead', 'up', 'spirc_fault', 'keepalive' or None. Only the
    message part of a line from the module that logs it counts, so a track named "Authenticated as..." in a Loading
    line can't fake a sign-in (#61)."""
    m = LOG_LINE.match(line)
    if not m: return None
    mod, msg = m.group(1), m.group(2)
    if mod == 'librespot_core::session':
        if msg.startswith('Session strong='): return 'keepalive'
        if msg.startswith('Connection to server closed') or 'Invalidating session' in msg: return 'dead'
        if msg.startswith('Authenticated as'): return 'up'
    if (mod == 'librespot' or mod.startswith('librespot_connect')) and ('shut down unexpectedly' in msg or 'unexpected shutdown' in msg):
        return 'spirc_fault'
    return None

def watch_log(p):
    """Pass librespot's log through, and notice when its connection to Spotify closes. librespot 0.8.0 doesn't
    reconnect then: the session stays dead until a request finds out (the next play, the next track's preload, or its
    own check minutes to hours later), and a request that finds out fails and stops playback, so a story is skipped or
    cut short (11-08, 11-17; upstream librespot PRs #1690, #1692, #1716, unreleased). It closed about once a day."""
    r = io.BufferedReader(p.stderr)
    while True:
        try:
            raw = r.readline()
            if not raw: return                                       # librespot exited
            line = raw.decode('utf-8', 'replace')
            kind = classify(line)
            if kind != 'keepalive':                                # the debug filter's once-a-minute keep-alive line
                sys.stderr.write(line); sys.stderr.flush()
            if kind == 'spirc_fault':
                session['spirc_fault'] = time.time()
            elif kind == 'dead':
                if session['dead_since'] is None: session['dead_since'] = time.time()
                session['up_since'] = None
            elif kind == 'up':
                session.update(dead_since=None, up_since=time.time())
        except Exception as e:                                       # keep reading, or librespot blocks on its log
            try: log('librespot log reader:', type(e).__name__, e)
            except Exception: pass
            time.sleep(1)

def note_position(info):
    """Follow the play position through librespot's events (POST /event)."""
    ev = info.get('event')
    try: ts = float(info.get('ts') or time.time())
    except (TypeError, ValueError): ts = time.time()
    # JSON allows NaN/Infinity, and a huge finite ts overflows later; /status and the pump must not break (#61)
    if not math.isfinite(ts) or abs(ts - time.time()) > 86400: ts = time.time()
    try: ms = int(info['position_ms'])
    except (KeyError, TypeError, ValueError, OverflowError): ms = None
    with pos_lock:
        if ev in ('playing', 'paused', 'seeked', 'position_correction') and ms is not None:
            if ev in ('playing', 'paused'): position['state'] = ev
            position.update(position_ms=ms, ts=ts, track_id=info.get('track_id') or position['track_id'])
        elif ev in ('stopped', 'end_of_track', 'session_disconnected', 'unavailable', 'librespot_exited') \
                and position['position_ms'] is not None:
            if position['state'] == 'playing':                     # freeze where it got to
                position['position_ms'] += max(0, int((ts - position['ts']) * 1000))
                position['ts'] = ts
            position['state'] = ev

def position_now():
    with pos_lock:
        if position['position_ms'] is None: return None
        ms, ts = position['position_ms'], position['ts']
        if position['state'] == 'playing': ms += max(0, int((time.time() - ts) * 1000))
        return {'state': position['state'], 'track_id': position['track_id'], 'position_ms': ms,
                'event_age_s': round(time.time() - ts, 1)}

def playing():
    """librespot's last player event, from this process, is 'playing' (however old: a story can run an hour, and the
    Hatch's stream can drop and come back while it does)."""
    pe = read_json('player.json')
    if not isinstance(pe, dict) or pe.get('event') != 'playing': return False
    try: return float(pe.get('ts', 0)) >= (status['since'] or 0)
    except (TypeError, ValueError): return False

def heal():
    """Restart librespot when its connection closed while nothing plays, so the next play gets a live session instead
    of the dead one. While anything plays it is left alone: a restart would stop it."""
    while True:
        time.sleep(5)
        try:
            now = time.time()
            up = session['up_since']
            if up is not None and now - up > 600: heal_state['gap'] = 0                   # sign-ins hold again
            t, p = session['dead_since'], proc['p']
            if t is None or p is None or p.poll() is not None or now - t < HEAL_WAIT_S: continue
            with lock: busy = bool(listeners)
            if busy or now - last_listener_change < 20 or playing(): continue
            if now - heal_state['last'] < heal_state['gap']: continue
            log('librespot lost its Spotify connection %.0f s ago and nothing is playing: restarting it' % (now - t))
            heal_state['last'] = now; heal_state['gap'] = min(heal_state['gap'] * 2, 3600) or HEAL_GAP_S
            session.update(dead_since=None, up_since=None)
            p.terminate()
        except Exception as e:
            log('heal:', type(e).__name__, e)

def encoder():
    return subprocess.Popen(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-f', 'f32le' if SYNC_VOLUME else 's16le', '-ar', str(RATE), '-ac', str(CH),
                             '-i', 'pipe:0', '-af', AF, '-ar', '48000', '-ac', '1', '-c:a', 'libmp3lame', '-b:a', MP3_KBPS + 'k',
                             '-write_xing', '0', '-id3v2_version', '0', '-f', 'mp3', 'pipe:1'],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)

CONTROL = E('HATCH_CONTROL') or ('ha' if E('HATCH_SPOTIFY_WEBHOOK') else 'direct' if E('HATCH_HOST') and E('HATCH_API_KEY') else 'none')
direct = None
def stream_url():
    if E('HATCH_STREAM_URL'): return E('HATCH_STREAM_URL')
    host = (E('SPOTIFY_ZEROCONF_INTERFACE') or '').split(',')[0].strip()
    if not host:
        import socket
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try: s.connect((E('HATCH_HOST') or '192.0.2.1', 9)); host = s.getsockname()[0]   # the address the Hatch reaches us on
        finally: s.close()
    return f'http://{host}:{PORT}/spotify.mp3'

def read_json(name):
    try: return json.load(open(os.path.join(STATE, name)))
    except (OSError, ValueError): return None

class H(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'
    def do_HEAD(self):
        if self.path.split('?')[0] != '/spotify.mp3': self.send_error(404); return
        self.send_response(200); self.send_header('Content-Type', 'audio/mpeg'); self.send_header('Cache-Control', 'no-cache')
        self.send_header('icy-name', 'Spotify'); self.end_headers()
    def do_GET(self):
        global last_listener_change
        path = self.path.split('?')[0]
        if path == '/status':
            with lock:
                n = len(listeners)
                lags = [lag_base.get(q, 0.0) + q.qsize() * TICK for q in listeners]
            b = json.dumps({'librespot': status['librespot'], 'listeners': n, 'name': NAME, 'control': CONTROL,
                            'lag_s': round(max(lags), 1) if lags else 0.0,
                            'session_dead_s': None if session['dead_since'] is None else round(time.time() - session['dead_since']),
                            'session_up_s': None if session['up_since'] is None else round(time.time() - session['up_since']),
                            'spirc_fault_s': None if session['spirc_fault'] is None else round(time.time() - session['spirc_fault']),
                            'position': position_now(),
                            'track': read_json('track.json'), 'player': read_json('player.json'),
                            'explicit_muted': BLOCK_EXPLICIT and _mute['explicit']}).encode()
            self.send_response(200); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(b)))
            self.end_headers(); self.wfile.write(b); return
        if path != '/spotify.mp3': self.send_error(404); return
        q = queue.Queue(maxsize=int(LISTENER_SLACK_S / TICK))
        with lock: backlog = list(ring); listeners.add(q); lag_base[q] = sum(map(len, backlog)) / BPS
        last_listener_change = time.time()
        ff = encoder(); log('listener', self.client_address[0], 'connected')
        def feed():
            try:
                for c in backlog: ff.stdin.write(c)
                while True:
                    c = q.get()
                    if c is None: break
                    ff.stdin.write(c)
            except (BrokenPipeError, ValueError, OSError): pass
            finally:
                try: ff.stdin.close()
                except OSError: pass
        threading.Thread(target=feed, daemon=True).start()
        try:
            self.send_response(200); self.send_header('Content-Type', 'audio/mpeg'); self.send_header('Cache-Control', 'no-cache')
            # A live stream, as internet radio marks it: the Hatch (0.1.1) reopens such a stream after a drop instead of
            # ending the story (#60); a plain MP3 without the header it treats as a file and never replays.
            self.send_header('icy-name', 'Spotify')
            self.end_headers()
            while True:
                d = ff.stdout.read(4096)
                if not d: break
                self.wfile.write(d)
        except (BrokenPipeError, ConnectionResetError, OSError): pass
        finally:
            with lock: listeners.discard(q); lag_base.pop(q, None)
            last_listener_change = time.time()
            try: q.put_nowait(None)
            except queue.Full: pass
            ff.kill(); ff.wait(); log('listener', self.client_address[0], 'gone')
    def do_POST(self):
        if self.path != '/event' or not self.client_address[0].startswith('127.'): self.send_error(404); return
        try: info = json.loads(self.rfile.read(min(int(self.headers.get('Content-Length', 0)), 65536)))
        except ValueError: info = {}
        if not isinstance(info, dict): info = {}
        ev = info.get('event', '')
        self.send_response(204); self.end_headers()
        try: note_position(info)
        except Exception as e: log('position:', type(e).__name__, e)
        if direct and ev and ev not in ('seeked', 'position_correction'): direct.event(ev)
    def log_message(self, fmt, *a): pass

if __name__ == '__main__':
    threading.Thread(target=pump, daemon=True).start()
    threading.Thread(target=heal, daemon=True).start()
    log(f'stream on :{PORT}/spotify.mp3, status on :{PORT}/status, Hatch control: {CONTROL}')
    if CONTROL == 'direct':
        import hatch_direct
        direct = hatch_direct.Direct(stream_url(), STATE); log('direct mode: the Hatch at', E('HATCH_HOST'), 'plays', direct.url)
    ThreadingHTTPServer(('0.0.0.0', PORT), H).serve_forever()
