# Light conductor (beat maps -> nursery lights)

Makes the room's other lights as musical as the Hatch during Playtime songs: two LIFX floods in the nursery plus
the upstairs-hallway bathroom flood, the galaxy projector (OpenBeken) and the Hue lamp (via HA).

| file | what |
|---|---|
| `beatmap.py` | offline analysis (numpy/scipy, run in the beatenv venv) -> `extracted/sounds/beatmaps/<stem>.json` |
| `conductor.py` | stdlib-only: beat map -> timed commands; LIFX LAN + OpenBeken HTTP clients; asyncio scheduler; HA session; `Conductor` class for the show |
| `config.json` | device IPs/serials, latency offsets, tuning. **No secrets** (the webhook id is read from `secrets.yaml`) |
| `test_conductor.py` | 38 unit tests, no network |

**Status: built and dry-run tested only. Nothing has been sent to any device or to HA.** Nothing ever plays audio.

```sh
# beat maps (niced; the laptop also serves Playtime)
OMP_NUM_THREADS=1 nice -n 15 <beatenv>/bin/python scripts/conductor/beatmap.py [stem ...] [--validate]
nice -n 15 <beatenv>/bin/python scripts/conductor/beatmap.py --view frozen_let_it_go 120 122   # envelope + beats

# conductor (any python3 >= 3.10, stdlib only)
python3 scripts/conductor/conductor.py hop_little_bunnies --from 30 --to 40      # dry-run timeline
python3 scripts/conductor/conductor.py hop_little_bunnies --from 30 --to 40 --hex   # + packet bytes / OBK URLs
python3 scripts/conductor/conductor.py frozen_let_it_go --realtime --from 120 --to 126 --go-false-at 124
python3 scripts/conductor/conductor.py --check-all                               # every song vs. every safety rule
python3 scripts/conductor/test_conductor.py
```

## Beat maps

`extracted/sounds/beatmaps/<stem>.json`: `tempo_bpm`, `beats` [s], `downbeats` [s] (4/4; `downbeat_phase` 0-3 picks
the phase whose beats carry the most < 150 Hz energy; `downbeat_margin` says how clear that was), `onsets`
[{t, strength 0..1}] (strong transients only, ~top 40 % of peaks), `sections` [{start, end, energy 0..1,
label quiet|verse|chorus|build}], `first_sound_s`, `confidence` 0..1 + `confidence_label`, `mode` (`beat` |
`ballad`), and `analysis` (the numbers below).

Method: log-mel spectral flux (22.05 kHz, 46 ms frames, 11.6 ms hop) -> tempo from 8 s-windowed autocorrelation
with a log-normal prior around 120 BPM -> Ellis dynamic-programming beat tracker (tightness 100, the librosa
algorithm re-implemented) -> beats snapped to the envelope peak within +/-23 ms. Sections: loudness (70 %) and
onset density (30 %) per bar (2 s blocks for ballads), merged agglomeratively (min 8 s), labelled by energy
(quiet < 0.3, chorus >= 0.68, build = a mid-energy run-up into a chorus). Confidence = pulse clarity (the ACF peak)
+ how far beat/onset agreement beats chance. Songs marked "Audio Reactive" in the manifest are capped at low
(ballad mode: smooth swells, no beat flashes).

### Quality (validated against the independent 48 kHz reference onsets of `beat_analysis.py`)
"ref" = % of the strongest 25 % of reference onsets within 70 ms of a beat; "chance" = what random beats at that
tempo would score; "precision" = % of beats with any reference onset within 70 ms.

| song | manifest | BPM | beats | conf | ref on beat | chance | precision | first sound | sections |
|---|---|---|---|---|---|---|---|---|---|
| zoboomafoo | Beat | 112.6 | 112 | 0.88 high | 57 % | 26 % | 73 % | 0.15 s | V V V |
| tiny_chef | Beat | 147.8 | 36 | 1.00 high | 90 % | 34 % | 83 % | **5.58 s** | Q C |
| peppa_pig | Beat | 101.6 | 65 | 0.66 high | 53 % | 24 % | 78 % | 0.04 s | C V |
| wallace_gromit | Beat | 124.9 | 130 | 0.88 high | 49 % | 29 % | 59 % | 0.59 s | Q Q V Q B C |
| moana_how_far | Beat | 84.0 | 213 | 0.65 medium | 50 % | 20 % | 56 % | 1.36 s | Q B C Q V C V |
| hop_little_bunnies | Beat | 101.3 | 224 | 0.99 high | 71 % | 24 % | 71 % | 0.63 s | Q V C V C V C V |
| kazoo_kid | Beat | 119.9 | 52 | 0.73 high | 59 % | 28 % | 60 % | 0.13 s | V C V |
| baby_beluga | Beat | 137.9 | 341 | 0.86 high | 80 % | 32 % | 63 % | 3.34 s | Q Q C Q |
| send_me_on_my_way | Beat | 121.0 | 521 | 0.69 high | 60 % | 28 % | 68 % | 0.33 s | Q Q V V V V C B C Q |
| ice_age | Beat | 105.2 | 135 | 0.95 high | 78 % | 24 % | 89 % | 0.37 s | V Q C V Q V Q |
| slippery_fish | Beat | 79.1 | 148 | 0.59 medium | 68 % | 18 % | 70 % | 0.04 s | V V V |
| animal_freeze_dance | Beat | 128.0 | 265 | 1.00 high | 93 % | 30 % | 74 % | 0.34 s | V V V V Q V V Q |
| peter_pan | Beat | 132.4 | 230 | 0.74 high | 97 % | 31 % | 47 % | 0.15 s | Q V |
| totoro | Beat | 129.2 | 549 | 0.83 high | 66 % | 30 % | 66 % | 0.67 s | Q V Q C V Q V C B C V Q |
| frozen_let_it_go | Beat | 137.2 | 516 | 0.81 high | 75 % | 32 % | 50 % | 0.30 s | Q V B C V Q V V V V C Q |
| snow_white | AudioR | 119.7 | 214 | 0.35 low | 71 % | 28 % | 18 % | 0.09 s | V C V V V |
| cinderella | AudioR | 182.8 | 601 | 0.35 low | 79 % | 43 % | 16 % | 0.31 s | C V Q V V |
| sleeping_beauty | AudioR | 110.4 | 255 | 0.35 low | 52 % | 26 % | 18 % | 0.06 s | V C Q B C V |
| little_mermaid | AudioR | 114.7 | 328 | 0.35 low | 63 % | 27 % | 35 % | 0.07 s | V V V C V V C Q |
| beauty_beast | AudioR | 89.1 | 228 | 0.35 low | 64 % | 21 % | 35 % | 0.00 s | B C V Q |
| aladdin | AudioR | 123.8 | 331 | 0.35 low | 58 % | 29 % | 17 % | 0.16 s | Q B C Q |
| pocahontas | AudioR | 111.0 | 372 | 0.35 low | 61 % | 26 % | 25 % | 0.08 s | V C V Q |
| mulan | AudioR | 92.5 | 226 | 0.35 low | 72 % | 22 % | 21 % | 0.89 s | Q V C V Q |

All 15 "Beat" songs track (2-3x chance on strong onsets, 47-89 % precision). The 8 ballads have 16-35 % precision:
their "beats" are not trustworthy, which is why the conductor ignores them (ballad mode).

Spot checks (`--view`, reading the envelope around the reported beats):
- **hop_little_bunnies 40.4-42 s**: every beat sits on the window's biggest peaks (0 ms); the weaker 8ths fall at
  +280-290 ms (half of the 592 ms beat); the downbeat (41.123) is the strongest peak. Correct.
- **frozen_let_it_go 120-122 s**: beats every ~430 ms on peaks; the strongest peak (121.127) is a syncopated 8th
  (+209 ms), and the downbeat 121.347 is strong. Correct, with syncopation.
- **moana_how_far 60-62.3 s**: beats sit on peaks, but the beat intervals vary (0.66/0.75/0.70 s) and the window's
  strongest peak is between beats. This is the rubato bridge, labelled quiet (no beat flashes). Medium confidence is right.
- **slippery_fish 30-31.7 s**: beats are on strong peaks, but equally strong onsets fall halfway between beats.
  The pulse is ambiguous between ~79 and ~158 BPM (the tracker chose half time; the phase is right). Kept at medium.

Known limits: 4/4 is assumed (Peter Pan's march has bass on every beat, so its downbeat margin is ~0). The
downbeat phase is global per song, so a pickup bar or an odd bar shifts it. Tiny Chef starts with 5.5 s of digital
silence, and Baby Beluga with 3.3 s.

## Conductor behaviour

Colours: B = the song colour (the show's colour override wins); A = B blended 35 % toward blue at 45 % strength.
**Never red:** a colour with hue < 40 deg or > 340 deg and saturation > 0.15 becomes pink (1.0, 0.39, 0.67); computed
in-between colours are desaturated instead. Because LIFX fades hue the short way round, A takes B's hue if an A<->B
fade would sweep through red (Wallace & Gromit, Beauty and the Beast). Every LIFX packet, OBK frame and lamp event
is checked again at the transport.

| | beat songs | ballads (low confidence / Audio Reactive) |
|---|---|---|
| LIFX floods | downbeat: all floods flash in B (80 ms attack, decay to A over half a beat). Chorus: beats 2/3/4 rotate flood_1 -> flood_2 -> bathroom. Verse: beat 3 only, rotating per bar. Build: verse ramping into chorus, every beat in its last bar. Quiet: no flashes, slow A<->B drift (floods in opposite phase) | 6 s A<->B swells, brightness follows section energy |
| bathroom flood | the "far" flood: gain 0.8, +60 ms (spill); same rotation; no floor | same |
| galaxy | nebula level 4-22 % by section energy (1.2 s ramps), downbeat pulse x1.6 then decay (+0.25 s, +0.5 s) | 7 s breathing A<->B (quiet parts of beat songs: 5 s) |
| Hue lamp | one HA `lamp` event per section change, >= 5 s apart (A in quiet, else B; brightness 25-60 %) | same |

Caps: LIFX brightness <= 0.8; >= 250 ms between flashes on any bulb (too-close flashes are dropped); <= 12 packets/s
per bulb (HA polls them too); galaxy <= 40 % duty, >= 0.2 s between requests (<= 8/s hard guard), one request in
flight, and only `stopAllScripts` + the ch1-3/ch10-12 frame form is accepted (anything else raises). No power
commands are ever sent (LIFX type 117/21 or OBK ch8). `--check-all` runs every rule on all 23 songs: **ALL OK**.

Scheduler: each command goes out at `start_wall + t - latency[type]` (`latency_s` in the config: lifx 0.05, galaxy
0.08, lamp 1.0). Every wait re-reads the wall clock (no accumulated sleep drift; `nudge()` shifts a running song).
Flashes more than 120 ms late are skipped; state commands (decays, bases, drift, lamp) always go out. Dry-run
accuracy: median 0.9 ms. Joining mid-song (a resume) re-sends each device's current state, then continues.

## HA contract (as implemented)
- `start_song()`: read `GET /local/hatch/room_theme_state.json?t=<ms>`. If `room_theme` is off, not `allowed`, or
  `sleep_mode` is on, stay idle (no webhook, nothing sent). Otherwise POST `{"action":"start"}` to
  `/api/webhook/<ha_conductor_webhook_id>` (read from `secrets.yaml`, never printed) and wait up to 4 s for `go`. No go:
  POST stop and stay idle.
- While a session runs: poll the state every 1 s; `heartbeat` every 20 s.
- **`go` false, or the state unreadable 3x in a row: silence at once.** The song is cancelled, nothing more goes
  to any bulb or the galaxy (no ramp, no stop): HA restores them.
- Per device: the bathroom flood only while `bathroom_flood_on`, the galaxy only while `galaxy_power`. If
  `bathroom_flood_on` changes mid-song, the rotation is re-planned from that moment.
- `stopAllScripts` goes to the galaxy once per session (first song).
- `stop_song()`: floods fade to plain B (35 %, 1.5 s), galaxy to B at 12 %. After `stop_grace_s` (8 s) without a
  new song, POST `{"action":"stop"}`. A song inside the grace keeps the session (no start/stop flapping between songs).
- Lamp events: `{"action":"lamp","rgb":[0-255 x3],"brightness":0-100,"transition":3.0}`, >= 5 s apart.

## Wiring into the Playtime show (not done: `hatch-show.py` is untouched)
```python
sys.path.insert(0, os.path.join(REPO, 'scripts', 'conductor')); from conductor import Conductor
cond = Conductor(config_path=os.path.join(REPO, 'scripts/conductor/config.json'), live=True)   # in main()
# in Show.play(), when a *song* starts playing (t_start is set), with `card` and `offset` as play() has them:
await cond.start_song(stem(p), t_start + (0.3 if card else 1.0) - offset, self.colour.get(stem(p)))
# when play() returns for that song (done / skip / stop / pause):
await cond.stop_song()
# resume after a hold-pause: start_song again with the new heard time minus the position
# on exit: await cond.close()
```
`start_wall_time` = the wall-clock time at which song position 0 is *heard* (`heard()` in `play()` uses the same
0.3 s card / 1.0 s stream delay). Dubs (`dubs/zoboomafoo_poo_*`) have no beat map: `start_song` returns False
and does nothing.

## Going live: what has to be true
1. `config.json` holds the parent-supplied devices (already filled in): flood_1 192.168.1.153 / d0:73:d5:5b:37:89,
   flood_2 192.168.1.155 / d0:73:d5:5b:32:39, bathroom flood 192.168.1.44 / d0:73:d5:5b:37:27, galaxy 192.168.1.135.
   Which nursery flood is physically "left" is a guess: swap the two entries if the rotation feels backwards.
2. `secrets.yaml` has `ha_conductor_webhook_id` (present).
3. `--live` (or `Conductor(live=True)`) refuses without an explicit `--config`/`config_path`, valid IPs and serials,
   and the secret.
4. First live test (lights only, synced by hand: song position `--from` is assumed 1 s after the command):
   `conductor.py hop_little_bunnies --live --config scripts/conductor/config.json --from 20 --to 50`. Then turn
   Room Theme off mid-run to see the go=false cut. For real use, go through the show (above).
5. Tune `latency_s` by eye: if the flashes trail the music, raise `lifx` (and `galaxy`).
