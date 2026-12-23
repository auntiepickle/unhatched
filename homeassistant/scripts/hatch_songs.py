#!/usr/bin/env python3
"""Build HA's packages/hatch_songs.yaml from www/hatch/themes/manifest.json (Theme Songs for the nursery Hatch).
Entities: input_select.nursery_hatch_song, input_boolean.nursery_hatch_song_repeat, input_boolean.nursery_hatch_songs_paused.
Scripts: hatch_play_song (picked song once), hatch_play_songs (list from the picked song; Repeat loops until Stop),
(script.hatch_toot lives in packages/hatch_toot.yaml since 2026-10-03). Never changes the volume; waits for the speaker to be idle.
Per-song light colour (manifest colour_rgb, 0-1): applied only if the Hatch light is already on, keeping its effect;
NURSERY RULE (the parent 2026-10-02): at night (sleep mode on) only colours with a clear blue component (b >= 0.5 r), never
orange/red/gold — a song that fails keeps the current colour. Gestures (event.nursery_hatch_gesture, firmware alpha.5):
double_tap while the list plays = next song; hold = pause the list (the device stops the stream), hold again = resume
from the current song. Re-run after the manifest changes, then reload input_select/input_boolean/script/automation."""
import os, json

# Grandparents Mode (2026-10-02): while input_boolean.grandparents_mode is on, nothing but the night sound may start.
GUARD = """        - alias: blocked while Grandparents Mode is on
          condition: state
          entity_id: input_boolean.grandparents_mode
          state: 'off'
        - alias: 2026-10-06 the parent - one player at a time; Play / Play all ends a running Playtime show first
          if:
            - condition: state
              entity_id: input_boolean.playtime_mode
              state: 'on'
          then:
            - action: script.playtime_stop
              continue_on_error: true
"""
D = os.path.expanduser('~/server/configs/homeassistant/www/hatch/themes')
SFX = os.path.expanduser('~/server/configs/homeassistant/www/hatch/sfx')
OUT = os.path.expanduser('~/server/configs/homeassistant/packages/core/hatch_songs.yaml')
BASE = 'http://homeassistant.local:8123/local/hatch/'
m = json.load(open(os.path.join(D, 'manifest.json')))
items = [(f"{it['title']} ({round(it.get('duration_seconds', 0))} s)", it['file'], it.get('colour_rgb')) for it in m['items']]
effects = {f"{it['title']} ({round(it.get('duration_seconds', 0))} s)": it['effect'] for it in m['items'] if it.get('effect') in ('Beat', 'Audio Reactive', 'None')}
labels = [l for l, _, _ in items]; files = {l: f for l, f, _ in items}
def night_ok(c): return c is not None and c[2] >= 0.5 * c[0]
colours = {l: {'rgb': [round(v * 255) for v in c], 'night': night_ok(c)} for l, _, c in items if c}
toots = sorted(f for f in os.listdir(SFX) if f.endswith('.flac')) if os.path.isdir(SFX) else []
song_dur = {it['file']: round(it.get('duration_seconds') or 1200) for it in m['items']}
V = 'durations: ' + json.dumps(song_dur) + '\n            files: ' + json.dumps(files) + '\n            colours: ' + json.dumps(colours) + '\n            effects: ' + json.dumps(effects)
WAIT = '''        - alias: 2026-10-10 the parent - Play means now - wait only for a toot in progress (max 15 s; it resumes what it interrupted)
          wait_template: "{{ is_state('input_boolean.nursery_hatch_toot_hold', 'off') }}"
          timeout: "00:00:15"
        - alias: take over (one player at a time) - a story run or a Hatch Studio item ends without advancing; it is not waited for
          action: script.turn_off
          continue_on_error: true
          target:
            entity_id:
              - script.hatch_bedtime_stories
              - script.hatch_play_next_story
              - script.hatch_play_story
              - script.hatch_play_item
        - alias: stop a story / Studio item playing from the card (a song from the card is simply replaced below)
          if: "{{ is_state('binary_sensor.nursery_hatch_sd_sound_playing', 'on') and not states('input_text.nursery_hatch_now_playing').startswith('themes/') and states('input_text.nursery_hatch_now_playing') != '' }}"
          then:
            - action: text.set_value
              continue_on_error: true
              target:
                entity_id: text.nursery_hatch_card_play
              data:
                value: STOP
            - wait_template: "{{ is_state('binary_sensor.nursery_hatch_sd_sound_playing', 'off') }}"
              timeout: "00:00:05"
        - alias: stop a stream (it holds the speaker and would delay the card start)
          if: "{{ states('media_player.nursery_hatch_speaker') in ['playing', 'buffering', 'announcing'] }}"
          then:
            - action: media_player.media_stop
              continue_on_error: true
              target:
                entity_id: media_player.nursery_hatch_speaker
            - wait_template: "{{ states('media_player.nursery_hatch_speaker') not in ['playing', 'buffering', 'announcing'] }}"
              timeout: "00:00:05"'''
# 2026-10-06 the parent: "It should try the card and fallback." All theme songs are on the Hatch's card (themes/<stem>.wav,
# since 10-03). Card first (text.nursery_hatch_card_play, play-once); if SD Sound Playing is not on within 4 s, stream as
# before. Not gated on "done: N/N" (status is "idle" after a reboot). Since rc16 a running Card Sync stops in-flight
# downloads for any audio and keeps its buffers in PSRAM, so "syncing" is fine too; only an "error" status means stream.
CARD_MF = os.path.join(os.path.dirname(D), 'card', 'card_manifest.json')
try:
    _cm = json.load(open(CARD_MF))['files']
except Exception:
    _cm = []
on_card = sorted(p['path'][len('card/themes/'):-4] for p in _cm if p['path'].startswith('card/themes/') and p['path'].endswith('.wav'))
V += '\n            on_card: ' + json.dumps(on_card)
PLAY = '''        - variables:
            t_req: "{{ now().timestamp() }}"
            stem: "{{ files[label].rsplit('.', 1)[0] }}"
            card_ok: >-
              {{ stem in on_card and not (states('sensor.nursery_hatch_card_sync_status') is match('^error')) }}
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
                value: "themes/{{ stem }}.wav"
            - wait_template: "{{ is_state('binary_sensor.nursery_hatch_sd_sound_playing', 'on') }}"
              timeout: "00:00:04"
            - alias: the Hatch's state can arrive seconds late (2026-10-09 19:43); give a card start 11 s more before deciding
              if: "{{ is_state('binary_sensor.nursery_hatch_sd_sound_playing', 'off') }}"
              then:
                - wait_template: "{{ is_state('binary_sensor.nursery_hatch_sd_sound_playing', 'on') }}"
                  timeout: "00:00:11"
        - variables:
            via_card: "{{ card_ok and is_state('binary_sensor.nursery_hatch_sd_sound_playing', 'on') }}"
            # 2026-10-06: deadline for every end-wait = song length + 60 s (+20 s per toot pause); a silent stuck stream is stopped
            t0: "{{ now().timestamp() }}"
            dur: "{{ durations.get(files[label], 1200) }}"
        - variables:
            # 2026-10-10 the parent: "wtf are we streaming it when it's on the card". No stream at night (sleep mode or 19:00-06:00);
            # by day only on FRESH Hatch state: Wi-Fi sensor reported in the last 90 s and the Hatch never dropped off since the request.
            night: "{{ is_state('input_boolean.nursery_sleep_mode', 'on') or now().hour >= 19 or now().hour < 6 }}"
            fresh: >-
              {{ states.sensor.nursery_hatch_wifi_signal is not none
                 and (now() - states.sensor.nursery_hatch_wifi_signal.last_reported).total_seconds() < 90
                 and not is_state('button.nursery_hatch_restart', 'unavailable')
                 and as_timestamp(states.button.nursery_hatch_restart.last_changed) < (t_req | float(0)) }}
        - if: "{{ not via_card and (night or not fresh) }}"
          then:
            - action: notify.mobile_app_PHONE
              continue_on_error: true
              data:
                title: Nursery Hatch
                message: >-
                  Song "{{ label }}" did not start from the SD card{{ '' if card_ok else ' (not on the card)' }}.
                  Not streaming: {{ 'night' if night else 'Hatch state not fresh' }}.
                data:
                  url: /dashboard-wip/nursery
                  clickAction: /dashboard-wip/nursery
            - stop: "Song did not start from the card; no stream (night or stale Hatch state)"
        - if: "{{ not via_card }}"
          then:
            - action: media_player.play_media
              target:
                entity_id: media_player.nursery_hatch_speaker
              data:
                media_content_id: "''' + BASE + '''themes/{{ files[label] }}"
                media_content_type: music
                extra:
                  bypass_proxy: true   # our own 48 kHz files: the device decodes them as-is (no proxy re-encode)
        - alias: remember what is playing and since when (script.hatch_toot resumes from here)
          action: input_text.set_value
          target:
            entity_id: input_text.nursery_hatch_now_playing
          data:
            value: "themes/{{ files[label] }}|{{ now().timestamp() | round(1) }}"
        - delay: "00:00:05"
        - action: switch.turn_on
          continue_on_error: true
          target:
            entity_id: switch.nursery_hatch_amp_enable
        - variables:
            o: "{{ (state_attr('sensor.hatch_overrides', 'items') or {}).get('themes/' ~ files[label]) or {} }}"
            oc: "{{ o.get('colour_rgb') }}"
            rgb_use: "{{ [(oc[0] * 255) | round(0) | int, (oc[1] * 255) | round(0) | int, (oc[2] * 255) | round(0) | int] if oc else (colours[label].rgb if label in colours else none) }}"
            night_ok_use: "{{ (oc[2] >= 0.5 * oc[0]) if oc else (colours[label].night if label in colours else false) }}"
            eff_use: "{{ o.get('effect') or effects.get(label) }}"
        - alias: song colour (only if the light is on; at night only colours that pass the nursery rule; effect kept)
          if:
            - condition: template
              value_template: >-
                {{ rgb_use not in [none, '', 'None'] and is_state('light.nursery_hatch_light', 'on')
                   and (night_ok_use or is_state('input_boolean.nursery_sleep_mode', 'off')) }}
          then:
            - action: light.turn_on
              continue_on_error: true
              target:
                entity_id: light.nursery_hatch_light
              data:
                rgb_color: "{{ rgb_use }}"
        - alias: song light effect from the manifest (Beat for beat songs, Audio Reactive swell for ballads) — daytime only
          if:
            - condition: template
              value_template: >-
                {{ eff_use not in [none, '', 'None'] and is_state('light.nursery_hatch_light', 'on')
                   and is_state('input_boolean.nursery_sleep_mode', 'off') and is_state('input_boolean.grandparents_mode', 'off') }}
          then:
            - action: light.turn_on
              continue_on_error: true
              target:
                entity_id: light.nursery_hatch_light
              data:
                effect: "{{ eff_use }}"
        - if: "{{ via_card }}"
          then:
            - alias: card song - play-once stops at the end of the file (SD Sound Playing goes off); a toot (input_boolean.nursery_hatch_toot_hold) stops it, toots and resumes it, so keep waiting through that (+20 s per toot)
              repeat:
                sequence:
                  - wait_template: "{{ is_state('binary_sensor.nursery_hatch_sd_sound_playing', 'off') }}"
                    timeout:
                      seconds: "{{ [((t0 | float(0)) + (dur | int(1200)) + 60 + 20 * (repeat.index - 1)) - now().timestamp(), 1] | max | int }}"
                  - if: "{{ is_state('input_boolean.nursery_hatch_toot_hold', 'on') }}"
                    then:
                      - wait_template: "{{ is_state('input_boolean.nursery_hatch_toot_hold', 'off') }}"
                        timeout: "00:00:30"
                until: >-
                  {{ is_state('input_boolean.nursery_hatch_toot_hold', 'off') and (is_state('binary_sensor.nursery_hatch_sd_sound_playing', 'off')
                     or now().timestamp() > (t0 | float(0)) + (dur | int(1200)) + 60 + 20 * (repeat.index - 1)) }}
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
            - alias: wait for the song to end; a toot interrupts and resumes it, so keep waiting through that
              repeat:
                sequence:
                  - wait_template: "{{ is_state('media_player.nursery_hatch_speaker', 'idle') and is_state('binary_sensor.nursery_hatch_sd_sound_playing', 'off') }}"
                    timeout:
                      seconds: "{{ [((t0 | float(0)) + (dur | int(1200)) + 60 + 20 * (repeat.index - 1)) - now().timestamp(), 1] | max | int }}"
                  - if: "{{ is_state('input_boolean.nursery_hatch_toot_hold', 'on') }}"
                    then:
                      - wait_template: "{{ is_state('input_boolean.nursery_hatch_toot_hold', 'off') }}"
                        timeout: "00:01:00"
                      - wait_template: "{{ states('media_player.nursery_hatch_speaker') in ['playing', 'buffering', 'announcing'] }}"
                        timeout: "00:00:10"
                until: >-
                  {{ is_state('input_boolean.nursery_hatch_toot_hold', 'off') and ((is_state('media_player.nursery_hatch_speaker', 'idle') and is_state('binary_sensor.nursery_hatch_sd_sound_playing', 'off'))
                     or now().timestamp() > (t0 | float(0)) + (dur | int(1200)) + 60 + 20 * (repeat.index - 1)) }}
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
            value: ""'''
ind = lambda block, n: '\n'.join((' ' * n + l) if l.strip() else l for l in block.splitlines())
y = f'''# GENERATED by ~/scripts/hatch_songs.py from www/hatch/themes/manifest.json — edit the manifest, not this file.
hatch_songs:
  input_select:
    nursery_hatch_song:
      name: Nursery Hatch Theme Song
      icon: mdi:music-box-multiple
      options:
''' + ''.join(f'        - {json.dumps(l)}\n' for l in labels) + '''  input_boolean:
    nursery_hatch_song_repeat:
      name: Nursery Hatch theme songs repeat
      icon: mdi:repeat
    nursery_hatch_songs_paused:
      name: Nursery Hatch theme songs paused
      icon: mdi:pause
  script:
    hatch_play_song:
      alias: Hatch - Play Theme Song
      description: Plays the song picked in input_select.nursery_hatch_song, or the theme file given in "file" (used by the Hatch Studio portal).
      icon: mdi:music
      mode: single
      fields:
        file:
          description: optional theme file name, e.g. moana_how_far.flac (default = the picker)
          example: moana_how_far.flac
          selector:
            text:
      sequence:
        - variables:
            ''' + V + '''
            by_file: ''' + json.dumps({f: l for l, f in files.items()}) + '''
            label: "{{ by_file[file] if (file is defined and file in by_file) else states('input_select.nursery_hatch_song') }}"
        - alias: an unknown file name plays nothing (never a guess)
          condition: template
          value_template: "{{ file is not defined or file in ['', none] or file in by_file }}"
        - if: "{{ file is defined and file in by_file and states('input_select.nursery_hatch_song') != label }}"
          then:
            - action: input_select.select_option
              target:
                entity_id: input_select.nursery_hatch_song
              data:
                option: "{{ label }}"
        - alias: a song switched off in Hatch Studio does not play
          condition: template
          value_template: "{{ ((state_attr('sensor.hatch_overrides', 'items') or {}).get('themes/' ~ files[label]) or {}).get('enabled', true) }}"
''' + WAIT + '\n' + PLAY + '''
    hatch_play_songs:
      alias: Hatch - Play Theme Songs (list, Repeat loops it)
      icon: mdi:playlist-play
      mode: single
      sequence:
        - action: input_boolean.turn_off
          target:
            entity_id: input_boolean.nursery_hatch_songs_paused
        - variables:
            ''' + V + '''
            order: ''' + json.dumps(labels) + '''
            start: "{{ order.index(states('input_select.nursery_hatch_song')) if states('input_select.nursery_hatch_song') in order else 0 }}"
''' + WAIT + '''
        - repeat:
            sequence:
              - repeat:
                  for_each: "{{ order[start:] + order[:start] }}"
                  sequence:
                    - variables:
                        label: "{{ repeat.item }}"
                    - if: "{{ ((state_attr('sensor.hatch_overrides', 'items') or {}).get('themes/' ~ files[label]) or {}).get('enabled', true) }}"
                      then:
                        - action: input_select.select_option
                          target:
                            entity_id: input_select.nursery_hatch_song
                          data:
                            option: "{{ label }}"
''' + ind(PLAY, 16) + '''
                    - alias: a hold gesture pauses the list (the gesture automation also stops this script)
                      delay: "00:00:02"
                    - condition: state
                      entity_id: input_boolean.nursery_hatch_songs_paused
                      state: 'off'
            until:
              - condition: state
                entity_id: input_boolean.nursery_hatch_song_repeat
                state: 'off'
  automation:
    - id: hatch_songs_gestures
      alias: Hatch - Theme song gestures (double tap = next, hold = pause/resume)
      mode: queued
      triggers:
        - trigger: state
          entity_id: event.nursery_hatch_gesture
      conditions:
        - "{{ trigger.to_state is not none and trigger.from_state is not none and trigger.from_state.state not in ['unavailable', 'unknown'] }}"
      variables:
        kind: "{{ trigger.to_state.attributes.event_type | default('') }}"
      actions:
        - choose:
            - conditions: "{{ kind == 'double_tap' and is_state('script.hatch_play_songs', 'on') }}"
              sequence:
                - action: media_player.media_stop
                  target:
                    entity_id: media_player.nursery_hatch_speaker
            - conditions: "{{ kind == 'hold' and is_state('script.hatch_play_songs', 'on') }}"
              sequence:
                - action: input_boolean.turn_on
                  target:
                    entity_id: input_boolean.nursery_hatch_songs_paused
                - action: script.turn_off
                  target:
                    entity_id: script.hatch_play_songs
            - conditions: "{{ kind == 'hold' and is_state('input_boolean.nursery_hatch_songs_paused', 'on') }}"
              sequence:
                - action: script.turn_on
                  target:
                    entity_id: script.hatch_play_songs
'''
y = y.replace('\n      sequence:\n', '\n      sequence:\n' + GUARD)
open(OUT, 'w').write(y)
print(f'wrote {OUT}: {len(items)} songs, {len(effects)} effects, {len(colours)} colours ({sum(1 for c in colours.values() if not c["night"])} daytime-only: ' +
      ', '.join(l for l, c in colours.items() if not c['night']) + f'), {len(toots)} toots')
