#!/usr/bin/env python3
"""The Hatch "show": an endless random mix of songs with a joke and a silly line or phonics bit between them.
Runs in the hatch-show container on the HA host; plays from the Hatch's SD card, else streams from HA's /local/hatch/.

  scripts/hatch-show.py [--volume 0.9] [--preview 6]   start (--preview: first N s of each item, for testing) (Ctrl-C, or `touch $HATCH_STATE/hatch-show.STOP` (default /tmp), to end)

- Pools are re-scanned every round and shuffled; nothing repeats until a pool is used up, so new content shows up
  automatically: themes/ (songs), jokes/call + jokes/qa (jokes), tts/silly_* (silly lines), learn/ (phonics).
- Songs: own light colour (manifest colour_rgb), light effect Beat, display Bunny / Dance / Equalizer.
  Zoboomafoo is sometimes the potty dub (dubs/), and song tags (tags/<song>_*) sometimes follow their song.
- Speech (jokes, silly lines, tags): light effect Audio Reactive with little smoothing and the Talk face on the
  display, so the light and the mouth move with the voice. Phonics: the letter/word on the display (Text).
- Touch-ring gestures: double tap = skip, hold = pause / hold again = resume. Connect button = a toot.
- Ends when a card sound is chosen or the stream is stopped from outside (HA / app); restores display and effect."""
import argparse, asyncio, glob, json, os, random, re, subprocess, sys, time, urllib.request
from aioesphomeapi import APIClient, APIConnectionError, MediaPlayerCommand, MediaPlayerState
REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'); SND = os.path.join(REPO, 'extracted', 'sounds')
WWW = os.environ.get('HATCH_WWW')   # the HA host: HA's www/hatch tree (themes/, sfx/, card/ at the top, the rest under show/)
STATE = os.environ.get('HATCH_STATE', '/tmp')   # flag / NOW / RESUME / HISTORY files (shared with hatch-modes.py)
def _ha_url():   # HATCH_HA_URL, else ha_url in secrets.yaml, else Home Assistant's default host name
    u = os.environ.get('HATCH_HA_URL')
    if not u:
        try: u = re.search(r'^ha_url:\s*"?([^"\n]+)"?', open(os.path.join(REPO, 'secrets.yaml')).read(), re.M).group(1)
        except Exception: u = 'http://homeassistant.local:8123'
    return u.rstrip('/')
HA_LOCAL = _ha_url() + '/local/hatch/'   # HA hosts all show audio (themes/, sfx/, show/<path>)
def url(p): return HA_LOCAL + (p if p.startswith(('themes/', 'sfx/')) else 'show/' + p)
def root(p): return SND if not WWW else (WWW if p.startswith(('themes/', 'sfx/', 'card/')) else os.path.join(WWW, 'show'))
def local(p): return os.path.join(root(p), p)
def sf(name): return os.path.join(STATE, name)
STOP = sf('hatch-show.STOP'); TOOT = sf('hatch-show.TOOT')
LOST = None                     # asyncio.Event set by main() when the Hatch drops off
RELOAD = sf('hatch-show.RELOAD')  # load new code between two items (never mid-item)
SKIP = sf('hatch-show.SKIP')   # "next track" request (hatch-modes /skip)
PREV = sf('hatch-show.PREV')   # "previous track" request (hatch-modes /prev)
RESUME = sf('hatch-show.RESUME')  # "<path>\t<seconds>": play this first, from there (after a power cut / move)
HIST = sf('hatch-show.HISTORY')  # songs heard, kept across show restarts
NOW = sf('hatch-show.NOW')     # current item (read by hatch-modes /status)
NEXT = sf('hatch-show.NEXT')   # optional: one path per line (e.g. jokes/qa/cm_01.flac), played first in its slot
POOLS = {'song': ['themes/*.flac'],   # FLAC (the MP3 detour is reverted: the stutter was CPU starvation, fixed in rc9)
         'joke': ['jokes/duet/*.flac', 'jokes/qa/[!cf]*.flac'], 'chip': ['jokes/qa/cm_*.flac'], 'fact': ['jokes/qa/fa_*.flac'],
         'silly': ['tts/silly_*.flac'],
         'learn': ['learn/*.flac']}
DUBS = {}   # off (the maintainer, 10-06: "turn off song dub for now"); was {'zoboomafoo': 'dubs/zoboomafoo_poo_*.flac'}
# Display during a song: themed picks per song, otherwise any of the lively ones (Bunny is just one of many).
SONG_DISPLAYS = ['Bunny', 'Dance', 'Equalizer', 'Twinkle', 'Fish', 'Snake', 'Pac-Man', 'Fireworks', 'Waves', 'Rain', 'Peekaboo']
SONG_THEMED = {'moana': ['Waves', 'Fish'], 'little_mermaid': ['Fish', 'Waves'], 'snow_white': ['Twinkle', 'Peekaboo'],
               'sleeping_beauty': ['Moon', 'Twinkle', 'Zzz'], 'cinderella': ['Twinkle', 'Fireworks'], 'aladdin': ['Fireworks', 'Twinkle'],
               'pocahontas': ['Rain', 'Waves'], 'mulan': ['Fireworks', 'Dance'], 'beauty_beast': ['Dance', 'Twinkle'],
               'peppa': ['Bunny', 'Rain'], 'zoboomafoo': ['Bunny', 'Dance'], 'tiny_chef': ['Pac-Man', 'Dance'], 'wallace': ['Snake', 'Equalizer'],
               'bunnies': ['Bunny'], 'kazoo': ['Dance', 'Equalizer'], 'beluga': ['Fish', 'Waves'], 'send_me': ['Dance', 'Equalizer'],
               'ice_age': ['Snake', 'Twinkle'], 'slippery_fish': ['Fish', 'Waves'], 'freeze_dance': ['Dance', 'Equalizer'], 'peter_pan': ['Snake', 'Dance'], 'totoro': ['Rain', 'Bunny'], 'frozen': ['Twinkle', 'Snake']}
_dur = {}
def flac_dur(path):
    """Seconds from the FLAC STREAMINFO block (always the first block), or None if it isn't a FLAC with a known length."""
    with open(path, 'rb') as f:
        if f.read(4) != b'fLaC' or f.read(4)[0] & 0x7F != 0: return None
        si = f.read(34)
    bits = int.from_bytes(si[10:18], 'big'); rate, total = bits >> 44, bits & ((1 << 36) - 1)
    return total / rate if rate and total else None
def dur(p):
    if p not in _dur:
        _dur[p] = flac_dur(local(p)) or float(subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', local(p)]))
    return _dur[p]
def files(globs): return sorted({os.path.relpath(p, root(g)) for g in globs for p in glob.glob(local(g))})
PLAYLISTS = {'princess': ['snow_white', 'cinderella', 'sleeping_beauty', 'little_mermaid', 'beauty_beast', 'aladdin',
                         'pocahontas', 'mulan', 'frozen_let_it_go', 'moana_how_far']}   # --playlist: only these songs, back to back
def stem(p): return os.path.splitext(os.path.basename(p))[0]
def load_json(p, default):
    try: return json.load(open(local(p)))
    except Exception: return default
def log(*a): print(time.strftime('%H:%M:%S'), *a, flush=True)

class Show:
    def __init__(self, c, ents, vol, preview=0):
        self.c, self.E, self.vol, self.preview = c, {e.name: e for e in ents}, vol, preview
        self.mp = next(e for e in ents if type(e).__name__ == 'MediaPlayerInfo')
        self.st, self.gestures, self.bags = {}, [], {k: [] for k in POOLS}
        m = load_json('themes/manifest.json', {'items': []})
        self.colour = {stem(i['file']): i.get('colour_rgb') for i in m.get('items', [])}
        self.effect = {stem(i['file']): i.get('effect', 'Beat') for i in m.get('items', [])}   # from the beat analysis
        self.palette = {stem(i['file']): i.get('palette') for i in m.get('items', [])}        # 3-4 colours per song
        self.cues = load_json('cues.json', {})             # punchline times per speech piece (scripts/show/build.py)
        try: self.card_index = {l.split('\t')[0] for l in open(local('card/index.txt')) if l.strip()}
        except FileNotFoundError: self.card_index = set()
        self.card_ok = False                                # set per round from the device's Card Sync Status
        # 2026-11-19 (release test P1): when the Sound select last changed value. Only a change after the show started
        # (run()) means someone chose a card sound, whether during an item, between items or while paused; a loop that was
        # on before (Water, the daytime default) is not a choice (the device's own Sound = Off for the first item arrives
        # a moment after the play, too late for the first check, and the old test took the leftover Water as a choice).
        self.sound_changed, self._fx_gen = 0.0, 0
        self.history, self._prev_elapsed = (open(HIST).read().split() if os.path.exists(HIST) else []), 0.0                                   # songs heard, for "previous track"
        idx = load_json('learn/index.json', [])
        self.learn = {os.path.basename(str(i.get('file', ''))): i.get('display') for i in (idx if isinstance(idx, list) else idx.get('items', []))}
    def on_state(self, s):
        if s.key == self.E['Gesture'].key and getattr(s, 'event_type', ''): self.gestures.append(s.event_type); log('gesture:', s.event_type)
        if 'Sound' in self.E and s.key == self.E['Sound'].key and getattr(self.st.get(s.key), 'state', None) != getattr(s, 'state', None):
            self.sound_changed = time.time()
        self.st[s.key] = s
    def state(self, name): s = self.st.get(self.E[name].key); return getattr(s, 'state', None)
    def refresh_overrides(self):
        """Portal edits (HA /local/hatch/overrides.json): disabled items and per-song colour/effect."""
        try:
            o = json.load(urllib.request.urlopen(HA_LOCAL + f'overrides.json?t={int(time.time())}', timeout=5)).get('items', {})
        except Exception:
            return
        o = {(k[5:] if k.startswith('show/') else k): v for k, v in o.items()}   # HA keys speech items as show/<path>
        self.overrides = o
        self.disabled = {k for k, v in o.items() if v.get('enabled') is False}
        for k, v in o.items():
            st = stem(k)
            if 'colour_rgb' in v: self.colour[st] = v['colour_rgb']
            if 'effect' in v: self.effect[st] = v['effect']
    def draw(self, kind):
        try:                                            # "play next" queue: the first queued file from this pool wins
            q = [l.strip() for l in open(NEXT) if l.strip()]
            for i, f in enumerate(q):
                ok = f in files(POOLS['song']) if kind == 'song' else any(f in files(g) for k, g in POOLS.items() if k != 'song')
                if ok:                                         # songs only in song slots; anything else in the other slots
                    open(NEXT, 'w').write(''.join(x + '\n' for j, x in enumerate(q) if j != i))
                    for b in self.bags.values():
                        if f in b: b.remove(f)
                    return f
        except FileNotFoundError: pass
        dis = getattr(self, 'disabled', set())
        self.bags[kind] = [f for f in self.bags[kind] if f not in dis]
        if not self.bags[kind]: self.bags[kind] = [f for f in files(POOLS[kind]) if f not in dis]; random.shuffle(self.bags[kind])
        return self.bags[kind].pop() if self.bags[kind] else None
    # --- looks -------------------------------------------------------------------------------------------------
    def look_song(self, p):
        rgb = next((v for k, v in self.colour.items() if v and k in p), None) or (1.0, 0.3, 0.55)
        if isinstance(rgb, dict) and rgb.get('white'): rgb = None
        fx = next((v for k, v in self.effect.items() if k in p), 'Beat')
        self.c.number_command(self.E['Reactive Depth'].key, 70 if fx == 'Beat' else 45)
        if fx != 'Beat': self.c.number_command(self.E['Reactive Smoothing'].key, 60)   # ballads: a slow swell, not flashes
        # colour first (with a fade), then the effect: the device rejects an effect combined with a transition
        if rgb is None: self.c.light_command(self.E['Light'].key, state=True, white=1.0, color_brightness=0.0, transition_length=1.5)
        else: self.c.light_command(self.E['Light'].key, state=True, rgb=tuple(rgb), color_brightness=1.0, white=0.0, transition_length=1.5)
        self._pending_fx = fx
        themed = next((v for k, v in SONG_THEMED.items() if k in p), [])
        self.c.select_command(self.E['Display'].key, random.choice(themed or SONG_DISPLAYS))   # a song's own display whenever it has one
    def look_speech(self, text=None):
        self._fx_gen += 1; self._pending_fx = None    # a song's delayed effect must not land on top of this
        self.c.number_command(self.E['Reactive Smoothing'].key, 10)
        self.c.light_command(self.E['Light'].key, state=True, effect='Audio Reactive')
        if text: self.c.text_command(self.E['Display Text'].key, text); self.c.select_command(self.E['Display'].key, 'Text')
        else: self.c.select_command(self.E['Display'].key, 'Talk')
    # --- playback ----------------------------------------------------------------------------------------------
    def card_path(self, p):
        w = p[:-5] + '.wav' if p.endswith('.flac') else (p[:-4] + '.wav' if p.endswith('.mp3') else None)
        return w if (self.card_ok and w in self.card_index) else None
    def refresh_card(self):
        st = str(self.state('Card Sync Status') or '')
        # Show content (everything but stories) has been on the card since 10-03. Trust it unless a sync is
        # writing right now or failed; a card item that doesn't start falls back to the stream (see _play).
        ok = 'Card Play' in self.E and not st.startswith('error')   # a sync never writes while audio plays (rc16+)
        if ok != self.card_ok: log('playing from the SD card' if ok else f'streaming (card: {st or "unknown"})')
        self.card_ok = ok
    async def play(self, p, offset=0.0):
        try:
            return await self._play(p, offset)
        finally:
            if getattr(self, 'cond', None) and p.startswith('themes/'):
                try: await self.cond.stop_song()
                except Exception as e: log(f'conductor stop: {e}')
    async def _play(self, p, offset=0.0):
        if getattr(self, '_pending_fx', None):
            # The effect goes on after the colour's 1.5 s fade (the device rejects an effect combined with a transition),
            # but the item no longer waits for it: it starts now and the effect lands 1.6 s in (release test P1, 11-19:
            # the wait made the first item 3.3-4.1 s after Playtime on; the row asks for 3 s). A newer look or Playtime
            # off in the meantime cancels it.
            fx, self._pending_fx = self._pending_fx, None
            self._fx_gen += 1; gen = self._fx_gen
            async def effect_later():
                await asyncio.sleep(1.6)
                if gen != self._fx_gen or os.path.exists(STOP) or LOST.is_set(): return
                try: self.c.light_command(self.E['Light'].key, effect=fx)
                except Exception as e: log(f'effect: {e}')
            self._fx_task = asyncio.ensure_future(effect_later())
        """Play p (from offset seconds) -> 'done' | 'skip' | 'stop'"""
        card = self.card_path(p)                      # the SD card copy if the card has the whole library, else stream
        if not card and offset > 0.5: log(f'{p}: not on the card, so it restarts from the beginning'); offset = 0.0
        try:                                           # what's playing, for HA (hatch-modes /status "song")
            with open(NOW + '.part', 'w') as f: json.dump({'item': p, 'song': os.path.basename(p) if p.startswith(('themes/', 'dubs/')) else None, 'ts': time.time(), 'offset': offset}, f)
            os.replace(NOW + '.part', NOW)
        except OSError: pass
        # rc23+: tag the request; the device answers on Card Ack with the same tag (playing/done/stopped/error), so
        # this item's own state is never confused with a previous item, a resume or another caller (design review F1).
        tag = None
        if card and 'Card Ack' in self.E:
            self._tag_n = getattr(self, '_tag_n', 0) + 1
            if not hasattr(self, '_tag_s'): self._tag_s = '%04x' % random.getrandbits(16)
            tag = f's{self._tag_s}n{self._tag_n}'
        def card_ack():                                 # this request's answer, or '' while there is none
            if not tag: return ''
            a = str(self.state('Card Ack') or '')
            return a if a.endswith('#' + tag) else ''
        def card_playing():
            return card_ack().startswith('playing:') if tag else bool(self.state('SD Sound Playing'))
        if card:
            log('play', p, f'({dur(p):.1f} s) from card' + (f' at {offset:.0f} s' if offset > 0.5 else ''))
            self.c.text_command(self.E['Card Play'].key, card + (f'@{offset:.2f}' if offset > 0.5 else '') + (f'#{tag}' if tag else ''))
        else:
            log('play', p, f'({dur(p):.1f} s)')
            self.c.media_player_command(self.mp.key, media_url=url(p), announcement=True)
        def stop_it():
            if card: self.c.text_command(self.E['Card Play'].key, 'STOP')
            else: self.c.media_player_command(self.mp.key, command=MediaPlayerCommand.STOP, announcement=True)
        t0, started, t_start = time.time(), False, None; self.gestures.clear()
        def heard():                                    # seconds of p heard so far (a stream's speaker buffer delays it ~1 s)
            return offset + max(0.0, time.time() - (t_start or time.time()) - (0.3 if card else 1.0))
        while True:
            await asyncio.sleep(0.2)
            if LOST.is_set(): raise APIConnectionError('Hatch dropped off (power cut or Wi-Fi)')
            # A very short card item (a 0.2 s toot) can go playing -> done before this loop sees "playing" (the device
            # API coalesces quick updates of one entity): any answer with our tag except error means it started.
            ended_early = False
            if card:
                playing = card_playing(); a = card_ack()
                ended_early = bool(a) and not started and not a.startswith(('playing:', 'error:'))
            else: s = self.st.get(self.mp.key); playing = s is not None and s.state == MediaPlayerState.PLAYING
            if (playing or ended_early) and not started:
                started, t_start = True, time.time()
                if not offset and p.startswith('themes/') and (not self.history or self.history[-1] != p): self.history.append(p); self.history = self.history[-50:]; open(HIST, 'w').write('\n'.join(self.history))
                if getattr(self, 'cond', None) and p.startswith('themes/'):   # room lights follow the song's beat map (Room Theme on)
                    st = stem(p); ov = getattr(self, 'overrides', {}).get(p, {})
                    pal = None if 'colour_rgb' in ov else self.palette.get(st)        # a portal colour override wins
                    rgb = self.colour.get(st); rgb = rgb if isinstance(rgb, (list, tuple)) else None
                    try: await self.cond.start_song(st, t_start + (0.3 if card else 1.0) - offset, rgb if pal is None else None, palette=pal)
                    except Exception as e: log(f'conductor start: {e}')
            if started and 'Face' in self.E and not offset:   # the Talk face reacts to the joke: surprised, happy, wink
                el = time.time() - t_start; punch = self.cues.get(p, {}).get('punch') or self.cues.get(p, {}).get('answer')
                face = 'Talk'
                if punch is not None and el >= punch: face = 'Surprised' if el < punch + 1.2 else ('Happy' if el < punch + 3.0 else 'Wink')
                if face != getattr(self, '_face', 'Talk'): self.c.select_command(self.E['Face'].key, face); self._face = face
            g = set(self.gestures); self.gestures.clear()
            if os.path.exists(TOOT): os.remove(TOOT); g.add('toot')        # HA's Toot button (via hatch-modes.py)
            if self._tooting and 'toot' in g: g.discard('toot'); log('toot ignored: already tooting')   # presses don't queue
            if os.path.exists(PREV):                    # previous track: restart this one if >5 s in, else go back
                os.remove(PREV); self._prev_elapsed = (time.time() - t_start) if t_start else 0.0
                stop_it(); await asyncio.sleep(0.4); log('previous'); return 'prev'
            if os.path.exists(SKIP): os.remove(SKIP); g.add('double_tap')   # HA / laptop skip button
            if 'double_tap' in g: log('skip'); stop_it(); await asyncio.sleep(0.5); return 'skip'
            if 'toot' in g:                             # stop, toot, then carry on from where it was
                at = heard()
                stop_it()
                await asyncio.sleep(0.4)
                self._tooting = True
                try: r = await self.play(random.choice(files(['sfx/toot_*.flac'])))
                finally: self._tooting = False
                if os.path.exists(TOOT): os.remove(TOOT)         # presses during the toot are dropped, not queued
                self.gestures[:] = [x for x in self.gestures if x != 'toot']
                if r == 'stop': return 'stop'
                return await self.play(p, at) if at < dur(p) - 1.5 else 'done'
            if 'hold' in g:
                at = heard()
                stop_it()
                log('paused: hold again to resume, double tap to skip')
                while True:
                    await asyncio.sleep(0.2)
                    g = set(self.gestures); self.gestures.clear()
                    if os.path.exists(STOP): return 'stop'
                    if 'hold' in g: log('resume'); return await self.play(p, at)
                    if 'double_tap' in g: return 'skip'
            if self.preview and started and time.time() - t0 > self.preview:
                stop_it()
                await asyncio.sleep(0.8); return 'done'
            if started and not playing:
                await asyncio.sleep(0.6)
                if self.gestures: continue                      # a gesture stopped it; handle it on the next pass
                break
            err = card_ack() if card and not started and card_ack().startswith('error:') else ''
            if card and not started and (err or time.time() - t0 > 15): # not on the card after all (a speaker still held by a
                                                               # stream makes a card start take ~5 s; late state ~10 s)
                # 2026-10-10: a stream stops the card player,
                # so on late state it would kill a card item that IS playing. Stream only on fresh state, never at night.
                # Fresh = a round trip answers: the API is one ordered stream, so once device_info() returns, every state the
                # Hatch sent before it (incl. a late SD Sound Playing = on) has already gone through on_state.
                # With a tag, an error answer is definite (the device said why), so no round trip is needed for it.
                night = time.localtime().tm_hour >= 19 or time.localtime().tm_hour < 6
                if err: log(f'{card}: the Hatch answered {err}'); fresh = True
                else:
                    try:
                        await asyncio.wait_for(self.c.device_info(), 3); fresh = not LOST.is_set()
                    except Exception:
                        fresh = False
                if fresh and card_playing():
                    log(f'{card}: card start reported late; carrying on from the card'); continue   # next pass starts it
                if not fresh or night:
                    log(f'{card}: card item did not start; not streaming ({"night" if night else "link not answering"})')
                    stop_it(); await asyncio.sleep(0.5); return 'skip'
                stop_it(); await asyncio.sleep(0.5); log(f'{card} did not start from the card; streaming')
                self.card_index.discard(card) if isinstance(self.card_index, set) else None
                return await self._play(p, offset)
            if not started and time.time() - t0 > 15:          # stop the half-started stream so it can't collide with the next one
                stop_it()
                await asyncio.sleep(0.8); log('did not start'); return 'skip'
            if os.path.exists(STOP):                   # Playtime off: the item it started stops with it (2026-10-17:
                log('STOP file'); stop_it(); await asyncio.sleep(0.3); return 'stop'   # Mulan played on after Stop)
            if started and time.time() - t0 > dur(p) - offset + 30:   # watchdog: the item should have ended by now
                log('stuck past its length; stopping it and moving on')
                stop_it()
                await asyncio.sleep(0.8); return 'skip'
            if self.state('Sound') not in (None, 'Off') and self.sound_changed > getattr(self, '_run_t0', t0): log('card sound chosen'); return 'stop'
        if 'Face' in self.E and getattr(self, '_face', 'Talk') != 'Talk': self.c.select_command(self.E['Face'].key, 'Talk'); self._face = 'Talk'
        if time.time() - t0 < dur(p) - offset - 2.5: log('ended early: stopped from outside'); return 'stop'
        await asyncio.sleep(0.3); return 'done'
    async def wait_step(self, secs, hurry=None):
        """Wait while the child does a task; double tap = done early; a nudge halfway if given. -> 'next' | 'stop'"""
        t0 = time.time(); nudged = False
        while time.time() - t0 < secs:
            await asyncio.sleep(0.25)
            g = set(self.gestures); self.gestures.clear()
            if os.path.exists(STOP): return 'stop'
            if 'double_tap' in g: return 'next'
            if hurry and not nudged and time.time() - t0 > secs / 2:
                nudged = True; self.look_speech()
                if await self.play(hurry) == 'stop': return 'stop'
        return 'next'
    async def scene(self, name):
        """Task helpers (ISSUES #26): 'cleanup' (Barney's Clean Up song with cheers) and 'dressed' (step-by-step)."""
        self.refresh_card()
        # Keep the Hatch's current volume (the maintainer); only set it when --volume is given (tests), and never leave it muted.
        s0 = self.st.get(self.mp.key)
        if s0 is not None and getattr(s0, 'muted', False): self.c.media_player_command(self.mp.key, command=MediaPlayerCommand.UNMUTE)
        if self.vol is not None: self.c.media_player_command(self.mp.key, volume=self.vol)
        cheers = lambda pre: random.sample(files([f'scenes/{pre}_cheer_*.flac']), len(files([f'scenes/{pre}_cheer_*.flac'])))
        async def say(p, text=None):
            self.look_speech(text); return await self.play(p)
        async def celebrate(p):
            self.c.light_command(self.E['Light'].key, state=True, rgb=(1.0, 0.3, 0.55), color_brightness=1.0, white=0.0, transition_length=1.0)
            self._pending_fx = 'Beat'; self.c.select_command(self.E['Display'].key, 'Fireworks')
            r = await self.play(p); await asyncio.sleep(4); return r
        try:
            if name == 'cleanup':
                if await say('scenes/cleanup_start.flac') == 'stop': return
                c = cheers('cleanup')
                for i in range(3):
                    self.c.light_command(self.E['Light'].key, state=True, rgb=(0.3, 1.0, 0.4), color_brightness=1.0, white=0.0, transition_length=1.0)
                    self._pending_fx = 'Beat'; self.c.select_command(self.E['Display'].key, 'Snake')
                    if await self.play('scenes/cleanup_song.flac') == 'stop': return
                    if i < 2 and await say(c[i % len(c)]) == 'stop': return
                await celebrate('scenes/cleanup_done.flac')
            elif name == 'dressed':
                if await say('scenes/dressed_start.flac') == 'stop': return
                c = cheers('dressed')
                for i, (k, word) in enumerate([('shirt', 'SHRT'), ('pants', 'PANT'), ('socks', 'SOCK'), ('shoes', 'SHOE')]):
                    if await say(f'scenes/dressed_{k}.flac', word) == 'stop': return
                    self.c.text_command(self.E['Display Text'].key, word); self.c.select_command(self.E['Display'].key, 'Text')
                    if await self.wait_step(40, 'scenes/dressed_hurry.flac') == 'stop': return
                    if await say(c[i % len(c)]) == 'stop': return
                await celebrate('scenes/dressed_done.flac')
        finally:
            self._fx_gen += 1                         # a song's delayed effect must not land after this
            self.c.select_command(self.E['Display'].key, 'Clock'); self.c.light_command(self.E['Light'].key, effect='None')
            await asyncio.sleep(0.5)

    async def run(self):
        self._run_t0 = time.time()           # a Sound choice after this ends the show (see sound_changed); re-taken on a reconnect
        # What to put back when the show ends: taken once, at the first start. After a reconnect (a reboot mid-show)
        # the device shows the show's own animation, so a fresh snapshot would restore that instead (#51, 11-02).
        if not hasattr(self, '_saved'):
            self._saved = ({n: self.state(n) for n in ('Display', 'Reactive Smoothing')},
                           getattr(self.st.get(self.E['Light'].key), 'effect', 'None'))
        saved, saved_fx = self._saved
        # Keep the Hatch's current volume (the maintainer); only set it when --volume is given (tests), and never leave it muted.
        s0 = self.st.get(self.mp.key)
        if s0 is not None and getattr(s0, 'muted', False): self.c.media_player_command(self.mp.key, command=MediaPlayerCommand.UNMUTE)
        if self.vol is not None: self.c.media_player_command(self.mp.key, volume=self.vol)
        try:
            if os.path.exists(RESUME):                  # pick up where we left off before the power went
                self.refresh_card(); self.refresh_overrides()
                try: rp, ro = open(RESUME).read().split('\t'); ro = max(0.0, float(ro) - 2)
                except ValueError: rp = None
                os.remove(RESUME)
                if rp:
                    if rp.startswith('themes/') or rp.startswith('dubs/'): self.look_song(rp)
                    else: self.look_speech()
                    log(f'resume {rp} at {ro:.0f} s')
                    if await self.play(rp, ro) == 'stop': return
            if os.path.exists(NEXT) and any(l.strip() and not l.startswith('themes/') for l in open(NEXT)):   # queued speech goes first, before the first song
                first = self.draw('joke'); self.look_speech()
                if first and await self.play(first) == 'stop': return
            while True:
                self.refresh_card(); self.refresh_overrides()
                song = self.draw('song')
                for k, g in DUBS.items():
                    if k in song and random.random() < 0.4 and files([g]): song = random.choice(files([g]))
                if self.playlist:                       # music only, shuffled, each song once per round
                    if not self._pl: self._pl = random.sample(PLAYLISTS[self.playlist], len(PLAYLISTS[self.playlist]))
                    song = f'themes/{self._pl.pop()}.flac'
                seq = [('song', song)]
                # tags/<song key>_<n>.flac follow a song whose file name contains <song key> (moana_1 -> moana_how_far)
                tags = [t for t in files(['tags/*.flac']) if stem(t).rsplit('_', 1)[0] in stem(song)]
                if 'zoboomafoo' in song and 'dubs/' not in song: tags += files(['tts/little_poo.flac'])
                if tags and random.random() < 0.6: seq.append(('speech', random.choice(tags)))
                # Intermission: always ONE item between songs, but mostly not jokes (the maintainer: "it's basically all jokes").
                r = random.random()
                if r < 0.25: seq.append(('speech', self.draw('fact')))
                elif r < 0.50 and self.learn: seq.append(('learn', self.draw('learn')))
                elif r < 0.70: seq.append(('speech', self.draw('joke')))
                elif r < 0.85: seq.append(('speech', self.draw('silly')))
                else: seq.append(('speech', self.draw('chip')))
                if self.playlist: seq = seq[:1]
                for kind, p in seq:
                    if not p: continue
                    if os.path.exists(RELOAD):          # between items: re-exec with the same arguments
                        os.remove(RELOAD); log('reloading (new code)')
                        if self.cond:
                            try: await self.cond.close()
                            except Exception: pass
                        try: await self.c.disconnect()
                        except Exception: pass
                        os.execv(sys.executable, [sys.executable] + sys.argv)
                    if kind == 'song': self.look_song(p)
                    elif kind == 'learn': self.look_speech(self.learn.get(os.path.basename(p)))
                    else: self.look_speech()
                    r = await self.play(p)
                    while r == 'prev' and self.history:      # previous track: like a CD player, by song
                        if not p.startswith('themes/'): p = self.history[-1]           # during a joke etc: the song just heard
                        elif self._prev_elapsed <= 5 and len(self.history) >= 2 and self.history[-1] == p:
                            self.history.pop(); p = self.history[-1]                   # just started: the song before
                        kind = 'song'; self.look_song(p)                                # (>5 s in: restart this song)
                        r = await self.play(p)
                    if r == 'stop': return
                    if r == 'skip' and kind == 'song': break
        finally:
            if saved['Display']: self.c.select_command(self.E['Display'].key, saved['Display'])
            if saved['Reactive Smoothing'] is not None: self.c.number_command(self.E['Reactive Smoothing'].key, saved['Reactive Smoothing'])
            # Always end with no effect: a Beat/Audio Reactive left running would flash with the night sound.
            self._fx_gen += 1                         # and no song's delayed effect after it
            self.c.light_command(self.E['Light'].key, effect='None')
            try: os.remove(NOW)                   # nothing of the show is current any more (/status reports null)
            except OSError: pass
            await asyncio.sleep(0.5)

async def settle(show, timeout=1.5):
    """Wait for the state burst that follows subscribe_states (about 0.2 s on the Hatch) instead of a fixed pause;
    the show reads the light, the display and the player first. Gesture events in the burst are old: dropped."""
    need = [show.E[n].key for n in ('Light', 'Display', 'Now Playing') if n in show.E] + [show.mp.key]
    end = time.monotonic() + timeout
    while time.monotonic() < end and not all(k in show.st for k in need): await asyncio.sleep(0.05)
    await asyncio.sleep(0.1); show.gestures.clear()

async def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--volume', type=float, default=None, help='set this volume at start (default: keep the current one)')
    ap.add_argument('--preview', type=float, default=0, help='testing: play only the first N seconds of each item')
    ap.add_argument('--playlist', choices=sorted(PLAYLISTS), help='music only: songs from this list, no jokes or intermissions')
    ap.add_argument('--scene', choices=['cleanup', 'dressed'], help='run a task-helper scene once instead of the show')
    a = ap.parse_args()
    for f in (STOP, PREV, SKIP):
        if os.path.exists(f): os.remove(f)
    key = re.search(r'^api_encryption_key:\s*"?([^"\n]+)"?', open(os.path.join(REPO, 'secrets.yaml')).read(), re.M).group(1)
    global LOST; LOST = asyncio.Event()
    current = {}                                        # the client the show is using; a stop of any other one is old news
    async def connect():
        for attempt in range(120):                      # the Hatch may be rebooting, or unplugged and moved (10 min)
            try:
                c = APIClient(os.environ.get('HATCH_HOST', '192.168.1.4'), 6053, None, noise_psk=key)
                async def lost(expected, c=c):          # notice a drop at once, not when the next command fails. A reboot
                    if current.get('c') is c: LOST.set()   # announces itself (expected=True), so that counts too (P3, 11-02)
                LOST.clear(); current['c'] = c; await c.connect(on_stop=lost, login=True); return c
            except Exception as e:
                log(f'connect failed ({e}); retrying'); await asyncio.sleep(5)
        raise SystemExit('Hatch unreachable for 10 min, giving up')
    c = await connect()
    ents, _ = await c.list_entities_services(); show = Show(c, ents, a.volume, a.preview); show.playlist, show._pl, show._tooting = a.playlist, [], False
    show.cond = None
    if not a.scene and not a.preview:                  # beat-synced room lights (scripts/conductor); optional
        try:
            sys.path.insert(0, os.path.join(REPO, 'scripts', 'conductor')); from conductor import Conductor
            def hatch_colour(rgb, fade_ok=True):           # the conductor moves the Hatch's own colour at section changes
                try: show.c.light_command(show.E['Light'].key, rgb=tuple(rgb), color_brightness=1.0, white=0.0, transition_length=1.2 if fade_ok else 0.0)
                except Exception as e: log(f'hatch colour: {e}')
            show.cond = Conductor(config_path=os.path.join(REPO, 'scripts', 'conductor', 'config.json'), live=True, on_hatch_colour=hatch_colour)
            log('conductor ready (acts only while Room Theme is on)')
        except Exception as e:
            log(f'conductor unavailable: {e}')
    c.subscribe_states(show.on_state); await settle(show)
    if a.scene:
        try: await show.scene(a.scene)
        finally: await c.disconnect()
        return
    while True:
        try:
            await show.run(); break                     # run() returns when the show is stopped on purpose
        except APIConnectionError as e:                 # connection dropped: reconnect and carry on with the next item
            log(f'connection lost ({e}); reconnecting')
            if os.path.exists(STOP): break
            try:                                        # power cut / move: pick the item up where it stopped
                n = json.load(open(NOW)); at = n.get('offset', 0) + time.time() - n['ts'] - 5   # the drop is noticed a few s late
                # only resume inside the item: past its end (a drop noticed late) it moves on to the next item
                if not n['item'].startswith('sfx/') and 3 < at < dur(n['item']) - 3: open(RESUME, 'w').write(f"{n['item']}\t{at:.0f}")
            except (OSError, ValueError, KeyError): pass
            current['c'] = None
            try: await c.disconnect()
            except Exception: pass
            c = await connect(); show.c = c
            c.subscribe_states(show.on_state); await settle(show)
    if show.cond:
        try: await show.cond.close()
        except Exception: pass
    current['c'] = None
    try: await c.disconnect()
    except Exception: pass

if __name__ == '__main__':
    try: asyncio.run(main())
    except KeyboardInterrupt: pass
