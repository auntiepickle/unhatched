"""Direct mode: the bridge drives the Hatch itself over ESPHome's native API, for setups without Home Assistant.

Enabled when HATCH_HOST and HATCH_API_KEY are set (and HATCH_CONTROL is not 'ha'). It does what the Home Assistant
automation does in an HA setup:
  playing          start the Hatch on the stream (unless quiet hours), after stopping a card item and remembering
                   the Sound loop; the Hatch keeps its own volume
  volume_changed   Hatch volume = Spotify volume (slider moves after the start; one-way without Home Assistant)
  paused           nothing (the stream carries silence; queued content just continues)
  end_of_track     if nothing new starts within 15 s, the album/queue is over: stop, bring the Sound loop back
  session_disconnected / stopped
                   stop, bring the Sound loop back
HATCH_QUIET_HOURS="19-6" refuses to start a stream in those hours (a running stream is never cut)."""
import asyncio, json, os, re, threading, time
from aioesphomeapi import APIClient, MediaPlayerCommand, MediaPlayerState

E = os.environ.get
def log(*a): print(time.strftime('%H:%M:%S'), '[hatch]', *a, flush=True)

def quiet_now(spec, hour=None):
    """'19-6' -> True from 19:00 to 05:59; '' -> never."""
    m = re.fullmatch(r'\s*(\d{1,2})\s*-\s*(\d{1,2})\s*', spec or '')
    if not m: return False
    a, b = int(m.group(1)) % 24, int(m.group(2)) % 24
    h = time.localtime().tm_hour if hour is None else hour
    return (a <= h < b) if a < b else (h >= a or h < b)

class Direct:
    def __init__(self, stream_url, state_dir):
        self.url, self.state_dir = stream_url, state_dir
        self.host, self.key = E('HATCH_HOST'), E('HATCH_API_KEY')
        self.quiet = E('HATCH_QUIET_HOURS', '')
        self.loop = asyncio.new_event_loop()
        self.c = None; self.E = {}; self.mp = None; self.st = {}
        self.ours = False; self.restore = None; self.end_task = None; self.started = 0.0
        threading.Thread(target=self.loop.run_forever, daemon=True, name='hatch-direct').start()

    def event(self, ev):                       # called from the HTTP thread
        asyncio.run_coroutine_threadsafe(self.handle(ev), self.loop)

    async def connect(self):
        if self.c is not None:
            try:
                await asyncio.wait_for(self.c.device_info(), 5); return True
            except Exception:
                try: await self.c.disconnect()
                except Exception: pass
                self.c = None
        try:
            c = APIClient(self.host, 6053, None, noise_psk=self.key)
            await asyncio.wait_for(c.connect(login=True), 15)
            ents, _ = await c.list_entities_services()
            self.E = {e.name: e for e in ents}
            self.mp = next(e for e in ents if type(e).__name__ == 'MediaPlayerInfo')
            self.st = {}; c.subscribe_states(lambda s: self.st.__setitem__(s.key, s))
            self.c = c; await asyncio.sleep(1.5)
            log('connected to', self.host); return True
        except Exception as e:
            log('cannot reach the Hatch:', type(e).__name__, e); self.c = None; return False

    def state(self, name):
        e = self.E.get(name); s = self.st.get(e.key) if e else None
        return getattr(s, 'state', None)

    def streaming(self):
        s = self.st.get(self.mp.key) if self.mp else None
        return s is not None and s.state in (MediaPlayerState.PLAYING, MediaPlayerState.ANNOUNCING) and self.ours

    def spotify_volume(self):
        try: return max(0.0, min(1.0, int(json.load(open(os.path.join(self.state_dir, "volume.json")))['volume']) / 65535))
        except (OSError, ValueError, KeyError, TypeError): return None

    async def start(self):
        if not await self.connect(): return
        if self.streaming(): return
        if quiet_now(self.quiet): log('quiet hours', self.quiet, '- not starting'); return
        snd = self.state('Sound')
        self.restore = snd if snd and snd != 'Off' else None
        if self.state('SD Sound Playing') and 'Card Play' in self.E:
            self.c.text_command(self.E['Card Play'].key, 'STOP'); await asyncio.sleep(0.3)
        # The Hatch keeps its own volume at the start: librespot reports its starting volume on every connect, which
        # would otherwise override a quiet evening level. Slider moves after this set the Hatch volume.
        self.c.media_player_command(self.mp.key, media_url=self.url)
        self.ours = True; self.started = time.time()
        log('Hatch -> Spotify stream', f'(will restore {self.restore})' if self.restore else '')

    async def stop(self, why):
        if self.end_task: self.end_task.cancel(); self.end_task = None
        if not self.ours: return
        self.ours = False
        restore, self.restore = self.restore, None       # taken now: a new 'playing' during the wait sets its own
        if not await self.connect(): return
        s = self.st.get(self.mp.key)
        if s is not None and s.state != MediaPlayerState.IDLE:
            self.c.media_player_command(self.mp.key, command=MediaPlayerCommand.STOP); await asyncio.sleep(1.5)
        if restore and 'Sound' in self.E and not self.state('SD Sound Playing') and not self.ours:
            self.c.select_command(self.E['Sound'].key, restore)
        if self.ours and restore and not self.restore: self.restore = restore    # a new session started meanwhile: it inherits
        log('Hatch off Spotify (%s)' % why, f'- {restore} back' if restore and not self.ours else '')

    async def end_after(self, secs):
        await asyncio.sleep(secs); self.end_task = None
        await self.stop('album or queue finished')

    async def handle(self, ev):
        try:
            if ev in ('playing', 'started', 'track_changed'):
                if self.end_task: self.end_task.cancel(); self.end_task = None
            if ev in ('playing', 'started'): await self.start()
            elif ev == 'volume_changed' and self.ours and time.time() - self.started > 3:
                v = self.spotify_volume()
                if v is not None and await self.connect(): self.c.media_player_command(self.mp.key, volume=round(v, 2))
            elif ev == 'end_of_track' and self.ours:
                if self.end_task: self.end_task.cancel()
                self.end_task = asyncio.ensure_future(self.end_after(15))
            elif ev in ('session_disconnected', 'stopped'):
                await self.stop(ev)
        except Exception as e:
            log('event', ev, 'failed:', type(e).__name__, e)
