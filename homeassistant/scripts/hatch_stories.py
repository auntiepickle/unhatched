#!/usr/bin/env python3
"""Build HA's packages/hatch_stories.yaml for the nursery Hatch from www/hatch/stories/:
- stories/manifest.json (LibriVox collections prepared by the laptop; keys collection/section/title/file/duration_seconds)
- loose files in stories/ root (one-offs like goldilocks_three_bears.flac) -> collection "misc"
Entities: input_select.nursery_hatch_collection, one input_select per collection (labels "NNN · Title (12 min)"),
input_number.nursery_hatch_story_count, input_text.nursery_hatch_last_story (collection/section progress).
Scripts: hatch_play_story (the picked story), hatch_play_next_story (next section in the picked collection,
wraps), hatch_bedtime_stories (N stories back to back, then Water with the fade-in if sleep mode is on).
All wait for the speaker to be idle before starting (never interrupt), play at PLAY_VOLUME, and restore Water.
EXCLUDED from pickers and "next": only jacobs 000 (the book's preface). the parent: no censoring — the full Grimm set in book order.
Re-run after adding files, then reload input_select, input_number, input_text, script in HA."""
import os, re, json, sys

# Grandparents Mode (2026-10-02): while input_boolean.grandparents_mode is on, nothing but the night sound may start.
GUARD = """        - alias: blocked while Grandparents Mode is on
          condition: state
          entity_id: input_boolean.grandparents_mode
          state: 'off'
"""
D = os.path.expanduser('~/server/configs/homeassistant/www/hatch/stories')
OUT = os.path.expanduser('~/server/configs/homeassistant/packages/core/hatch_stories.yaml')
BASE = 'http://homeassistant.local:8123/local/hatch/stories/'
PLAY_VOLUME = None                      # unused since 2026-10-02: Play never changes the volume
EXCLUDE = {('jacobs-english', 0)}          # the parent 2026-10-01: "dont censor us" — only the Jacobs preface is skipped (not a tale)
NAMES = {'grimm-hunt': 'Grimm (Hunt)', 'jacobs-english': 'Jacobs (English)', 'misc': 'Misc'}

stories = []
mf = os.path.join(D, 'manifest.json')
if os.path.exists(mf):
    for s in json.load(open(mf))['stories']:
        if (s['collection'], s['section']) in EXCLUDE: continue
        stories.append((s['collection'], s['section'], s['title'], s['file'], s.get('duration_seconds', 0)))
for f in sorted(os.listdir(D)):
    if f.lower().endswith(('.flac', '.mp3', '.wav')):
        stories.append(('misc', len([x for x in stories if x[0] == 'misc']) + 1, re.sub(r'[_-]+', ' ', os.path.splitext(f)[0]).title(), f, 0))
cols = {}
for c, sec, title, f, dur in sorted(stories, key=lambda x: (x[0], x[1])):
    label = f"{sec:03d} · {title}" + (f" ({round(dur/60)} min)" if dur else '')
    cols.setdefault(c, []).append((label, f))
# 2026-11-14 the parent: "Get all those files added to the device" - the stock card's own audio (Hatch Rest Mini songs,
# stories, breathing; Restore meditations, books, soundscapes), listed in tools/hatch/stock_library.json. Every Hatch
# Rest 2nd gen card has these files, so they play straight from it: "file" is card:<path on the card> and PLAY sends
# that path to Card Play (the firmware decodes the MP3s). Never streamed: HA does not have these files.
# (hatch-rest-hack stock-library 5588ad8, deployed 2026-12-09)
STOCK = os.path.expanduser('~/server/configs/homeassistant/tools/hatch/stock_library.json')
if os.path.exists(STOCK):
    for col in json.load(open(STOCK, encoding='utf-8'))['collections']:
        NAMES[col['key']] = col['name']
        for i, it in enumerate(col['items']):
            f, dur = 'card:' + it['path'], it.get('duration_s', 0)
            stories.append((col['key'], i + 1, it['title'], f, dur))
            long_ = f" ({max(1, round(dur / 60))} min)" if dur and not it['title'].endswith('min)') else ''   # some titles carry it
            cols.setdefault(col['key'], []).append((f"{i + 1:03d} · {it['title']}{long_}", f))
# 2026-10-13 the parent: "I want the current playlist to be an option for bedtime stories and work like the others" -
# every Spotify playlist whose name starts with "Hatch" becomes a collection "Spotify: <name>", one entry per track.
# Its "file" is spotify:<playlist id>:<position>:<track id>:<seconds>[:<kind, when not a track, e.g. episode>]; PLAY hands those to script.hatch_spotify_story_track.
def _spotify_playlists():
    try:
        r = subprocess.run(['docker', 'exec', 'homeassistant', 'python3', '/config/tools/spotify/hatch_playlists.py', '--tracks'],
                           capture_output=True, text=True, timeout=60)
        d = json.loads(r.stdout)
        if d.get('error'): raise RuntimeError(d['error'])
        return d.get('playlists') or []
    except Exception as ex:
        # no Spotify set up at all (and none in the last package): stories from the card only
        if not (os.path.exists(OUT) and '"Spotify: ' in open(OUT, encoding='utf-8').read()):
            return []
        # 2026-10-13: never write a package without the Spotify collections because Spotify was unreachable (that would
        # drop the pickers and break Next/Bedtime mid-chain); hatch_spotify_sync.py retries on its next run
        sys.exit(f'spotify playlists unavailable ({type(ex).__name__}: {str(ex)[:120]}); nothing written')
import subprocess
# 2026-11-10 the parent: "I want it filtered by story type ... I don't want peppa playing in this shuffle" (the other parent added 52
# Peppa Pig stories to "Hatch - Bedtime"): within a playlist, every artist/series with 3+ entries becomes its own
# collection "Spotify: <series>" (own picker, own shuffle pool); the rest stays in "Spotify: <playlist>". Labels keep
# the playlist position, so "last played" survives the split. Episodes have no artist and stay in the playlist's one.
from collections import Counter
SERIES_MIN = 3
_series = lambda t: (t.get('artists') or '').split(',')[0].strip()
_slug = lambda x: re.sub(r'[^a-z0-9]+', '-', x.lower()).strip('-')
for pl in _spotify_playlists():
    base = 'spotify-' + _slug(pl['name'])
    NAMES[base] = 'Spotify: ' + pl['name']
    pid = pl['uri'].split(':')[-1]
    items = pl.get('items') or []
    big = {s for s, n in Counter(_series(t) for t in items if _series(t)).items() if n >= SERIES_MIN}
    for i, t in enumerate(items):
        s = _series(t)
        key = ('spotify-' + _slug(s)) if s in big else base
        if key != base:
            NAMES[key] = 'Spotify: ' + s
        # 2026-11-18 (#59): a playlist item that is not a track (a podcast episode: spotify:episode:<id>) gets its kind
        # as a sixth field. The script built spotify:track:<id> for everything, librespot could not find that in the
        # playlist and played the playlist's FIRST item ("Guess How Much I Love You" played The Little Mermaid, 11-11).
        # Tracks keep their five fields, so no existing entry changes.
        kind = t['uri'].split(':')[1] if t['uri'].count(':') >= 2 else 'track'
        f = f"spotify:{pid}:{i}:{t['uri'].split(':')[-1]}:{t['duration_s']}" + ('' if kind == 'track' else f':{kind}')
        stories.append((key, i + 1, t['name'], f, t['duration_s']))
        label = f"{i + 1:03d} · {t['name']}" + (f" ({round(t['duration_s'] / 60)} min)" if t['duration_s'] else '')
        cols.setdefault(key, []).append((label, f))
slug = lambda c: c.replace('-', '_')
# 2026-10-06: per-file length for the stuck-stream deadline (manifest duration; loose files via ffprobe; unknown = 1 h)
import subprocess
def _probe(path):
    try:
        return float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', path],
                                    capture_output=True, text=True, timeout=30).stdout.strip())
    except Exception:
        return 0
durations = {f: round(dur or (0 if f.startswith(('spotify:', 'card:')) else _probe(os.path.join(D, f))) or 3600) for c, sec, title, f, dur in stories}
y = ['# GENERATED by ~/scripts/hatch_stories.py from www/hatch/stories/ (manifest.json + loose files) — edit the folder/manifest, not this file.',
     f'# Public-domain LibriVox fairy tales for the nursery Hatch (the parent 2026-10-01). Files served at {BASE}',
     'hatch_stories:', '  input_select:', '    nursery_hatch_collection:', '      name: Nursery Hatch Story Collection', '      icon: mdi:bookshelf', '      options:']
y += [f'        - {json.dumps(NAMES.get(c, c))}' for c in cols]   # quoted: "Spotify: <playlist>" has a colon
for c, items in cols.items():
    y += [f'    nursery_hatch_story_{slug(c)}:', f'      name: {json.dumps("Nursery Hatch Story — " + NAMES.get(c, c), ensure_ascii=False)}', '      icon: mdi:book-open-page-variant', '      options:']
    y += [f'        - {json.dumps(l)}' for l, _ in items]
y += ['  input_number:', '    nursery_hatch_story_count:', '      name: Nursery Hatch stories in a row', '      icon: mdi:counter', '      min: 1', '      max: 5', '      step: 1', '      initial: 1', '      mode: slider',
      '  input_text:', '    nursery_hatch_last_story:', '      name: Nursery Hatch last story', '      icon: mdi:bookmark', '      max: 120',
      '    nursery_hatch_story_shuffle_history:', '      name: Nursery Hatch shuffle history', '      icon: mdi:history', '      max: 255',
      '  input_boolean:', '    nursery_hatch_story_shuffle:', '      name: Shuffle stories', '      icon: mdi:shuffle-variant']
# shared jinja data
files = {NAMES.get(c, c): {l: f for l, f in items} for c, items in cols.items()}
order = {NAMES.get(c, c): [l for l, _ in items] for c, items in cols.items()}
pickers = {NAMES.get(c, c): f'input_select.nursery_hatch_story_{slug(c)}' for c in cols}
def block(lines, ind): return '\n'.join(' ' * ind + l for l in lines)
WAIT = """- alias: never interrupt a running story/stream (incl. a story playing from the SD card) — wait until it is over (up to 15 min); our own chained Spotify stream (2026-10-26) is not an interruption
  wait_template: >-
    {{ (is_state('input_boolean.nursery_hatch_spotify_story_run', 'on') and is_state('input_boolean.nursery_hatch_spotify_active', 'on'))
       or (states('media_player.nursery_hatch_speaker') not in ['playing', 'announcing', 'buffering']
           and is_state('input_boolean.nursery_hatch_toot_hold', 'off')
           and not (is_state('binary_sensor.nursery_hatch_sd_sound_playing', 'on') and states('input_text.nursery_hatch_now_playing').startswith('stories/'))) }}
  timeout: "00:15:00"
  continue_on_timeout: true""".splitlines()
# 2026-10-02 the parent: a manual Play must keep whatever volume he set — no volume_set on the Play path.
# Only the automated bedtime routine (0.48) and the sleep-mode Water restore (fade-in to 0.48) touch volume.
# 2026-10-05 the parent: "all sd card" — the bedtime stream stuttered on the bedroom Wi-Fi (-70 dBm). A story now plays from the
# Hatch's SD card (text.nursery_hatch_card_play, play-once, WAV under /sdcard/Playtime/stories/...) when the card manifest
# HA mirrors lists it AND the Hatch's last Card Sync finished complete ("done: N/N on card") AND the card player actually
# starts within 8 s; otherwise it streams exactly as before. Water (also an SD sound) is stopped first so the start is visible.
PLAY = ("""- variables:
    t_req: "{{ now().timestamp() }}"
    card_ok: >-
      {{ file[:5] == 'card:' or (file in on_card and not (states('sensor.nursery_hatch_card_sync_status') is match('^error'))) }}
- if: "{{ card_ok }}"
  then:
    - if: "{{ is_state('binary_sensor.nursery_hatch_sd_sound_playing', 'on') }}"
      then:
        - action: select.select_option
          continue_on_error: true
          target:
            entity_id: select.nursery_hatch_sound
          data:
            option: "Off"
        - wait_template: "{{ is_state('binary_sensor.nursery_hatch_sd_sound_playing', 'off') }}"
          timeout: "00:00:05"
    - action: text.set_value
      continue_on_error: true
      target:
        entity_id: text.nursery_hatch_card_play
      data:
        value: "{{ file[5:] if file[:5] == 'card:' else 'stories/' ~ file[:-5] ~ '.wav' }}"
    - wait_template: "{{ is_state('binary_sensor.nursery_hatch_sd_sound_playing', 'on') }}"
      timeout: "00:00:08"
    - alias: the Hatch's state can arrive seconds late (2026-10-09 19:43); give a card start 7 s more before deciding
      if: "{{ is_state('binary_sensor.nursery_hatch_sd_sound_playing', 'off') }}"
      then:
        - wait_template: "{{ is_state('binary_sensor.nursery_hatch_sd_sound_playing', 'on') }}"
          timeout: "00:00:07"
- variables:
    via_card: "{{ card_ok and is_state('binary_sensor.nursery_hatch_sd_sound_playing', 'on') }}"
    # 2026-10-06 20:09: a stream reported PLAYING for 35 min, silent, and never went idle. Every end-wait now has a
    # deadline: file length + 60 s (+20 s per toot pause); past it the stream is treated as ended and stopped.
    t0: "{{ now().timestamp() }}"
    dur: "{{ durations.get(file, 3600) }}"
- variables:
    # 2026-10-10 the parent: "wtf are we streaming it when it's on the card". No stream at night (sleep mode or 19:00-06:00);
    # by day only on FRESH Hatch state: Wi-Fi sensor reported in the last 90 s and the Hatch never dropped off since the request.
    night: "{{ is_state('input_boolean.nursery_sleep_mode', 'on') or now().hour >= 19 or now().hour < 6 }}"
    fresh: >-
      {{ states.sensor.nursery_hatch_wifi_signal is not none
         and (now() - states.sensor.nursery_hatch_wifi_signal.last_reported).total_seconds() < 90
         and not is_state('button.nursery_hatch_restart', 'unavailable')
         and as_timestamp(states.button.nursery_hatch_restart.last_changed) < (t_req | float(0)) }}
- if: "{{ not via_card and (night or not fresh or file[:5] == 'card:') }}"
  then:
    - action: notify.mobile_app_PHONE
      continue_on_error: true
      data:
        title: Nursery Hatch
        message: >-
          Story "{{ collection }} / {{ label }}" did not start from the SD card{{ '' if card_ok else ' (not on the card)' }}.
          Not streaming: {{ 'only on the card' if file[:5] == 'card:' else 'night' if night else 'Hatch state not fresh' }}.
        data:
          url: /dashboard-wip/nursery
          clickAction: /dashboard-wip/nursery
    - stop: "Story did not start from the card; no stream (night or stale Hatch state)"
- if: "{{ not via_card }}"
  then:
    - action: media_player.play_media
      target:
        entity_id: media_player.nursery_hatch_speaker
      data:
        media_content_id: "%s{{ file }}"
        media_content_type: music
        extra:
          bypass_proxy: true   # our own 32/48 kHz files: the device streams them as-is (no proxy re-encode)
- alias: remember what is playing and since when (script.hatch_toot resumes a stream from here; a card story is never tooted over)
  action: input_text.set_value
  target:
    entity_id: input_text.nursery_hatch_now_playing
  data:
    value: "stories/{{ file }}|{{ now().timestamp() | round(1) }}"
- delay: "00:00:05"
- alias: firmware drops the amp 3 s after a stream start (2026-10-02); make sure it is on
  action: switch.turn_on
  continue_on_error: true
  target:
    entity_id: switch.nursery_hatch_amp_enable
- action: input_text.set_value
  target:
    entity_id: input_text.nursery_hatch_last_story
  data:
    value: "{{ collection }} / {{ label }}"
- delay: "00:00:10"
- if: "{{ via_card }}"
  then:
    - alias: card story - play-once stops at the end of the file (SD Sound Playing goes off); a toot (input_boolean.nursery_hatch_toot_hold) stops it, toots and resumes it, so keep waiting through that (+20 s per toot)
      repeat:
        sequence:
          - wait_template: "{{ is_state('binary_sensor.nursery_hatch_sd_sound_playing', 'off') }}"
            timeout:
              seconds: "{{ [((t0 | float(0)) + (dur | int(3600)) + 60 + 20 * (repeat.index - 1)) - now().timestamp(), 1] | max | int }}"
          - if: "{{ is_state('input_boolean.nursery_hatch_toot_hold', 'on') }}"
            then:
              - wait_template: "{{ is_state('input_boolean.nursery_hatch_toot_hold', 'off') }}"
                timeout: "00:00:30"
        until: >-
          {{ is_state('input_boolean.nursery_hatch_toot_hold', 'off') and (is_state('binary_sensor.nursery_hatch_sd_sound_playing', 'off')
             or now().timestamp() > (t0 | float(0)) + (dur | int(3600)) + 60 + 20 * (repeat.index - 1)) }}
    - if: "{{ is_state('binary_sensor.nursery_hatch_sd_sound_playing', 'on') }}"
      then:
        - alias: past length + 60 s - stuck; stop it and carry on
          action: text.set_value
          continue_on_error: true
          target:
            entity_id: text.nursery_hatch_card_play
          data:
            value: STOP
  else:
    - alias: wait for the story to end; a toot (input_boolean.nursery_hatch_toot_hold) interrupts and resumes it, so keep waiting through that
      repeat:
        sequence:
          - wait_template: "{{ is_state('media_player.nursery_hatch_speaker', 'idle') and is_state('binary_sensor.nursery_hatch_sd_sound_playing', 'off') }}"
            timeout:
              seconds: "{{ [((t0 | float(0)) + (dur | int(3600)) + 60 + 20 * (repeat.index - 1)) - now().timestamp(), 1] | max | int }}"
          - if: "{{ is_state('input_boolean.nursery_hatch_toot_hold', 'on') }}"
            then:
              - wait_template: "{{ is_state('input_boolean.nursery_hatch_toot_hold', 'off') }}"
                timeout: "00:01:00"
              - wait_template: "{{ states('media_player.nursery_hatch_speaker') in ['playing', 'buffering', 'announcing'] }}"
                timeout: "00:00:10"
        until: >-
          {{ is_state('input_boolean.nursery_hatch_toot_hold', 'off') and ((is_state('media_player.nursery_hatch_speaker', 'idle') and is_state('binary_sensor.nursery_hatch_sd_sound_playing', 'off'))
             or now().timestamp() > (t0 | float(0)) + (dur | int(3600)) + 60 + 20 * (repeat.index - 1)) }}
    - if: "{{ not is_state('media_player.nursery_hatch_speaker', 'idle') }}"
      then:
        - alias: past length + 60 s and still not idle - a stuck stream; stop it and carry on
          action: media_player.media_stop
          continue_on_error: true
          target:
            entity_id: media_player.nursery_hatch_speaker
- action: input_text.set_value
  target:
    entity_id: input_text.nursery_hatch_now_playing
  data:
    value: \"\"""" % BASE).splitlines()
PLAY = (['- alias: a Spotify playlist entry (a Spotify collection) plays through the Spotify story path - everything else as before',
         '  if: "{{ file is string and file.startswith(\'spotify:\') }}"', '  then:',
         '    - alias: progress first (the dashboard shows it at once, and the next Bedtime/Next continues after it)',
         '      action: input_text.set_value', '      target:', '        entity_id: input_text.nursery_hatch_last_story', '      data:', '        value: "{{ collection }} / {{ label }}"',
         '    - action: script.hatch_spotify_story_track', '      data:', '        file: "{{ file }}"', '        label: "{{ collection }} / {{ label }}"',
         '        final: "{{ final | default(true) }}"',
         '  else:'] + ['    ' + l for l in PLAY])
RESTORE = ['- if:', '    - condition: state', '      entity_id: input_boolean.nursery_sleep_mode', '      state: \'on\'', '  then:',
           '    - action: media_player.volume_set', '      continue_on_error: true', '      target:', '        entity_id: media_player.nursery_hatch_speaker', '      data:',
           '        volume_level: "{{ [state_attr(\'media_player.nursery_hatch_speaker\', \'volume_level\') | float(0.48), 0.05] | min }}"',
           '    - action: select.select_option', '      continue_on_error: true', '      target:', '        entity_id: select.nursery_hatch_sound', '      data:', '        option: Water',
           '    - delay: "00:00:03"', '    - repeat:', '        while:', '          - condition: template',
           '            value_template: "{{ (state_attr(\'media_player.nursery_hatch_speaker\', \'volume_level\') | float(0)) < 0.475 and repeat.index <= 20 }}"',
           '        sequence:', '          - action: media_player.volume_set', '            continue_on_error: true', '            target:', '              entity_id: media_player.nursery_hatch_speaker', '            data:',
           '              volume_level: "{{ [(state_attr(\'media_player.nursery_hatch_speaker\', \'volume_level\') | float(0)) + 0.02, 0.48] | min }}"', '          - delay: "00:00:02"']
CARD_MF = os.path.join(os.path.dirname(D), 'card', 'card_manifest.json')
try:
    _cm = json.load(open(CARD_MF))['files']
except Exception:
    _cm = []
on_card = sorted(p['path'][len('card/stories/'):-4] + '.flac' for p in _cm if p['path'].startswith('card/stories/') and p['path'].endswith('.wav'))
# 2026-10-16 the parent: "Can you add a shuffle". Shuffle on = Play Story / Next / Bedtime pick a random story of the collection,
# never one of the last 10 shuffled in it (fewer for small collections); the history is input_text JSON
# {"<collection index>": [story indices]}.
HIST = "input_text.nursery_hatch_story_shuffle_history"
def SHUF(c):
    return ("{% set lst = order[" + c + "] %}{% set ci = ((order.keys() | list).index(" + c + ")) | string %}"
            "{% set h = states('" + HIST + "') | from_json(default={}) %}{% set h = h if h is mapping else {} %}"
            "{% set n = lst | count %}{% set recent = (h.get(ci, []))[-([10, n - 1] | min):] if n > 1 else [] %}"
            "{% set pool = range(n) | reject('in', recent) | list %}{{ lst[pool | random] }}")
REC = ['- alias: shuffle - remember it, so the next shuffles avoid it (continue on error, the input_text holds 255 chars at most)',
       '  if: "{{ shuffle }}"', '  then:',
       '    - action: input_text.set_value', '      continue_on_error: true', '      target:', '        entity_id: ' + HIST, '      data:',
       '        value: >-',
       "          {% set ci = ((order.keys() | list).index(collection)) | string %}{% set h = states('" + HIST + "') | from_json(default={}) %}"
       "{% set h = h if h is mapping else {} %}{% set new = ((h.get(ci, []) + [order[collection].index(label)])[-10:]) %}"
       "{ {% for k, v in h.items() if k != ci and k | int(-1) < (order | count) %}\"{{ k }}\": [{{ v | join(',') }}], {% endfor %}\"{{ ci }}\": [{{ new | join(',') }}] }"]
DATA = ['- variables:', f'    files: {json.dumps(files)}', f'    on_card: {json.dumps(on_card)}', f'    durations: {json.dumps(durations)}', f'    order: {json.dumps(order)}', f'    pickers: {json.dumps(pickers)}',
        '    collection: "{{ states(\'input_select.nursery_hatch_collection\') }}"']
y += ['  script:',
      '    hatch_play_story:', '      alias: Hatch - Play Story', '      description: Play the story picked for the chosen collection, then the next ones up to input_number.nursery_hatch_story_count, then bring Water back (fade-in) if the nursery is in sleep mode.',
      '      icon: mdi:book-open-page-variant', '      mode: single', '      sequence:', block(DATA, 8),
      '        - variables:', '            shuffle: "{{ is_state(\'input_boolean.nursery_hatch_story_shuffle\', \'on\') }}"',
      '            # 2026-10-18 the parent: "Shuffle should not impact the first selected item" - Play always starts with the picked',
      '            # story; Shuffle only picks the ones after it (the rest of the count, Next, Bedtime Stories)',
      '            label: "{{ states(pickers[collection]) }}"',
      '            file: "{{ files[collection][label] }}"',
      '            more: "{{ (states(\'input_number.nursery_hatch_story_count\') | int(1)) - 1 }}"',
      '            # 2026-10-26: a Spotify story that has more after it keeps the stream up (no gap/reconnect between stories)',
      '            final: "{{ (states(\'input_number.nursery_hatch_story_count\') | int(1)) <= 1 }}"',
      block(REC, 8), block(WAIT, 8), block(PLAY, 8),
      '        - alias: 2026-10-04 the parent set 2 stories and pressed Play Story; the count must apply here too (picked story + the next ones)',
      '          if: "{{ more | int(0) > 0 }}"', '          then:',
      '            - repeat:', '                count: "{{ more }}"', '                sequence:',
      '                  - action: script.hatch_play_next_story', '                    data:', '                      final: "{{ repeat.last }}"', '                  - delay: "00:00:02"',
      '          else:', block(RESTORE, 12),
      '    hatch_play_next_story:', '      alias: Hatch - Play Next Story', '      description: The section after the last played one in the chosen collection (wraps around); sets the picker too.',
      '      icon: mdi:skip-next', '      mode: single',
      '      fields:', '        final:', '          description: "false = more stories follow in this chain: skip the sleep-mode Water restore (2026-10-07 the parent: only after the last story). Default true."',
      '          selector:', '            boolean:',
      '      sequence:', block(DATA, 8),
      '        - variables:', '            shuffle: "{{ is_state(\'input_boolean.nursery_hatch_story_shuffle\', \'on\') }}"',
      '            last: "{{ states(\'input_text.nursery_hatch_last_story\') }}"',
      '            lst: "{{ order[collection] }}"',
      '            idx: >-', '              {% set ns = namespace(i=-1) %}{% for l in order[collection] %}{% if collection ~ \' / \' ~ l == last %}{% set ns.i = loop.index0 %}{% endif %}{% endfor %}{{ (ns.i + 1) % (order[collection] | count) }}',
      '            # 2026-10-07: a 1-story collection (Misc/Goldilocks) must not wrap onto the same story: move on to the next collection',
      '            # and continue after the story selected in its picker',
      '            same: "{{ (order[collection] | count) == 1 }}"',
      '            coll2: "{% set cl = order.keys() | list %}{{ cl[(cl.index(collection) + 1) % (cl | count)] if same else collection }}"',
      '            label: >-',
      '              {% if shuffle %}' + SHUF('coll2') + '{% elif same %}{% set l2 = order[coll2] %}{% set cur = states(pickers[coll2]) %}{{ l2[((l2.index(cur) + 1) if cur in l2 else 0) % (l2 | count)] }}{% else %}{{ order[collection][idx | int] }}{% endif %}',
      '            file: "{{ files[coll2][label] }}"',
      '        - if: "{{ same }}"', '          then:', '            - action: input_select.select_option', '              target:', '                entity_id: input_select.nursery_hatch_collection', '              data:', '                option: "{{ coll2 }}"',
      '        - variables:', '            collection: "{{ coll2 }}"',
      '        - action: input_select.select_option', '          target:', '            entity_id: "{{ pickers[collection] }}"', '          data:', '            option: "{{ label }}"',
      block(REC, 8), block(WAIT, 8), block(PLAY, 8),
      '        - alias: Water comes back only after the LAST story of a chain', '          if: "{{ final is not defined or final in [true, \'true\', \'True\'] }}"', '          then:', block(RESTORE, 12),
      '    hatch_bedtime_stories:', '      alias: Hatch - Bedtime Stories (N in a row, then Water)', '      description: Plays input_number.nursery_hatch_story_count consecutive stories from the chosen collection, then Water with the fade-in.',
      '      icon: mdi:book-multiple', '      mode: restart', '      sequence:',
      '        - repeat:', '            count: "{{ states(\'input_number.nursery_hatch_story_count\') | int(1) }}"', '            sequence:',
      '              - action: script.hatch_play_next_story', '                data:', '                  final: "{{ repeat.last }}"', '              - delay: "00:00:02"']
y = '\n'.join(y).replace('\n      sequence:\n', '\n      sequence:\n' + GUARD).split('\n')
open(OUT, 'w').write('\n'.join(y) + '\n')
print(f'wrote {OUT}: {sum(len(v) for v in cols.values())} stories in {len(cols)} collections: ' + ', '.join(f"{NAMES.get(c,c)} {len(v)}" for c, v in cols.items()))
