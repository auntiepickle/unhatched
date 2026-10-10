# Maintainer notes

Short orientation for whoever picks this project up next. User-facing documentation is in
[README.md](README.md) and [docs/](docs/); the history is in [docs/journal.md](docs/journal.md).

## Current state (2026-10-02 ~15:45)

- One Hatch Rest 2nd gen (HBREST2, ESP32-WROVER-E, 16 MB flash, 8 MB PSRAM) runs ESPHome 2026.7.4
  (`hatch-rest.yaml`) and is adopted by Home Assistant.
  - HA is the Claude session "HA" on 192.168.1.41, bridge `bridge:session_0192ELKaW3NtsWxuBBz6YHLR`.
  - Coordinate audio, light and story behaviour with it. It owns the HA automations, the dashboard, the story
    and Theme Songs pickers, the bedtime routine, the TTS render webhook and Kokoro.
- **The unit is on Chris's DESK, not in the nursery** (since 13:00 on 2026-10-02). When it goes back:
  - Sound Off, light off (or as HA wants), Display = Clock, volume 0.53.
  - Tell HA it is home.
- Device at 192.168.1.4 (`nursery-hatch`).
  - Control: `scripts/hatch-api.py`.
  - Ground truth: `esphome logs hatch-rest.yaml --device 192.168.1.4`.
  - Key in `secrets.yaml` (never print it).
- **Firmware flashed: `0.1.0-alpha.4` (rc3, compiled 15:32).** Working tree, NOT committed, NOT tagged.
  - Rollback images are in `builds/`: alpha.3-rc3 and alpha.4-rc1/rc2/rc3.
  - What's new is in the CHANGELOG: Beat effect, Display modes and clock art, gestures, toot button, OTA
    progress on the clock.
  - From the next flash on, the clock should show `P nn` during the upload. That's untested, because
    rc3 was flashed by rc2, which had no progress display.
- alpha.3 was desk-tested and passed (journal 2026-10-02 13:05). It was superseded by alpha.4 before tagging.
- Content (gitignored, `extracted/sounds/`) is served from cutter by
  `python3 -m http.server 8099 --bind 0.0.0.0` in that directory. That server has been running since
  2026-10-01, and the show and the toot button depend on it until HA hosts everything.
  - `themes/`: 13 songs at -17 LUFS, manifest with colour_rgb. HA mirrors them to /local/hatch/themes.
  - `jokes/{call,duet,qa}`, `learn/`, `tags/`: built by `scripts/show/build.py` (see its README).
    - Content lives in `scripts/show/content/*.json`; the role→voice map is in `config.json`.
    - 42 knock-knocks in two versions, 16 princess jokes and riddles, 67 phonics clips, 5 song tags.
    - All voiced with Kokoro: teller af_heart, responder am_puck, singer af_sky.
    - No giggles by default (they sounded stilted).
    - The render cache is `extracted/show_cache/`.
  - `tts/silly_*`: Kokoro.
  - `sfx/toot_*`: synthesized. HA mirrors them to /local/hatch/sfx.
  - `dubs/`.
- The show: `scripts/hatch-show.py`. Random songs, with a joke and a silly line or phonics bit between them.
  Per-song light colour, Beat/Talk looks, gestures. The long-term plan is to move it into HA.
- Rules from Chris (2026-10-02):
  - No red or orange at night; pink is preferred.
  - Classic (pre-2000) Disney versions only.
  - "No fart. Only toot." Everything spoken goes through `kid_words.json` / `scripts/kidify.py`, and HA
    does the same.
  - Punchlines need a real beat (about 1.4 s) before them.
  - Dialogues use two voices.
  - No awkward giggles.
- The unit runs from a cloned microSD card. The original card is the golden master, on the shelf.
- The stock firmware exists only as the 16 MB backup (verified; a second copy is on precious `chrisPrivate`).
  Rollback = write that image to offset 0. The UART wires have been removed.

### Ready for Chris to test (2026-10-02 evening)

1. Start the show: `scripts/hatch-show.py --volume 0.9`. Check:
   - songs at even loudness (Snow White and Zoboomafoo were 13-16 dB quiet; now levelled);
   - the Beat light with Bunny / Dance / Equalizer on songs;
   - the Talk face and speech-following light on jokes;
   - phonics letters on the display;
   - Kokoro voices (two voices on knock-knocks; call-and-response gaps for her to answer);
   - the Zoboomafoo potty dub (it only *sometimes* replaces the song);
   - the Moana tag.
2. Gestures (`docs/gestures.md`):
   - tap = light;
   - double tap = skip (card sound, or the show/HA song list);
   - triple tap = colour;
   - hold = pause/resume;
   - connect button = toot.
3. `scripts/ai-display-art.py "a fish blowing bubbles"`: AI animation on Display = Custom. Takes 2-4 min
   while precious is busy, and the quality varies.
4. If good: commit, tag `v0.1.0-alpha.4`, push. Chris has not asked for a commit yet.

### 2026-10-03 morning (first Grandparents night, then Playtime)
- The night went fine. Grandparents Mode stayed on into the morning and blocked a story. Grandparents Mode
  auto-off at 06:00 is still pending Chris's y/n.
- The toot button now stops what's playing, toots, then resumes the same spot: HA's `script.hatch_toot` for
  card sounds and HA streams, the laptop show via `hatch-modes.py /toot`. The native version (ESPHome mixer)
  is a bench job.
- Toots are now 9 real CC0 recordings from Freesound (`extracted/sounds/sfx/LICENSES.md`), mirrored to HA.
  Not yet judged by ear.
- Speech re-rendered at Kokoro speed 0.88 (Chris: "a little fast"). The webhook takes `speed`.
- Chipmunk mice Pip and Dot (tape-speed voices), 14 skits in `jokes/qa/cm_*`.
- 21 songs in themes/: added Baby Beluga, Send Me on My Way, the Ice Age theme, Slippery Fish, Animal Freeze
  Dance, Following the Leader, Hop Little Bunnies and Kazoo Kid. HA mirrors them: ping "sync themes" after
  a manifest change.
- `/tmp/hatch-show.NEXT` = play-next queue for the show (one path per line).
- Runtime (since 2026-10-09): the Playtime show runs on precious in HA's container `hatch-show`
  (~/server/compose/hatch-show, :8098 at 192.168.1.41, log state/hatch-show.log). Nothing runs on cutter at runtime;
  `scripts/hatch-modes.py`/`hatch-show.py` here are the source (keep HA's copy in sync: tell HA before changing them).
  Rollback: HA `docker compose down` + URLs back to .46, then `systemctl --user enable --now hatch-modes` on cutter.

- **SD-card library (10-03):** `/Playtime/` on the clone card holds WAV copies of all show content (Card Sync, CRC-checked). Playtime prefers the card (no Wi-Fi in the audio path). Adding content = build, HA sync, card_export + sync card, press Card Sync (see scripts/show/README.md).

### 2026-10-04 (Sunday)
- Firmware rc15 (night guard) on the unit, up since 10-03 12:47 with no crashes. The SD card holds the full library: 292/292, incl. duet jokes, Totoro and Let It Go.
- New: task scenes (Clean Up, Get Dressed; HA buttons), portal v2 (editing via HA overrides), Room Theme v3 (palettes, lamp/floods/galaxy
  animate, bathroom flood included, cloud lamp excluded, 45 s grace) and the **light conductor** (`scripts/conductor/`, beat maps for 23 songs,
  live in the show via HA's room_theme_conductor handover).
- Content: jokes use two voices (duet knock-knocks, QA answers by the responder). Phonics spelling: explicit letter phonemes, one phrase per word.
  Intermission: always one item, jokes 20 %. Playtime keeps the current volume.
- Restarting the show: `POST :8098/playtime/restart`, ideally right after a speech item starts (not a song).
- Ended 08:42 with everything off and back to the daytime state, galaxy off.

### Still open
- Bench check: does the Hatch drop a light effect when it is turned on from off in the same call (`light.turn_on` with `effect`)? On 2026-10-03 at 06:54 a dashboard press came out as "on, effect None". HA's `script.hatch_set_effect` now works around it (turn on, wait 1 s, then set the effect).
- Grandparents Mode stayed on into the morning and blocked the stories. Pending Chris's y/n: auto-off at 06:00. Also pending Chris's a/b/c on the feed/diaper buttons' red projector light.
- Amp clicks/pops on transitions (Chris, 2026-10-02): the amp switches on/off around streams and stops without a fade. Fix in firmware: keep I2S running silent across amp toggles, enable the amp a few ms before audio, ramp stream stops. Daytime flash only.
- Clock display: Chris sees the first digit's vertical segments as warm white while the rest are cool white. Check whether it's different LEDs or a display/brightness issue.
- Pillow SPL calibration (50 dBA night ceiling): not done.
- Heartbeat is nearly inaudible at night volumes (bass-only content and the stock gain ×0.275). Decide whether
  to lift it.
- Selecting Sound=Off doesn't stop a stream. That's by design so far; HA's `hatch_stop` does both.
- Loop Time: about 20 ms idle, 50-70 ms while streaming with API clients. Watch it before adding Bluetooth.

**Living issue list: `docs/ISSUES.md`. Keep it current.** Rule change 2026-10-03: Chris lifted "the firmware must never write to the card" for a dedicated `/Playtime/` folder on the clone card (never `Rest_Sounds`, never format; temp file + rename; write only while idle).

## Check-in routine (run this when asked to "check in", or at the start of a session)

Durable version of the old session-only 10am cron — it lives here so it survives a context clear.
Do it read-only; never flash or change sound/light without Chris's go-ahead.

1. Device status (read-only) via the `aioesphomeapi` pattern in `scripts/hatch-api.py` (key from
   `secrets.yaml`, never print it): online? version string? Speaker state + volume, Sound select,
   SD Sound Playing, Light (on/brightness/effect), Clock Display, Amp Enable, and the health sensors
   (`Heap Free`, `Loop Time`, `WiFi Signal`). Loop time should be well under 30 ms; heap > ~120 KB.
2. Ask HA (`bridge:session_0192ELKaW3NtsWxuBBz6YHLR`) for anything overnight: did bedtime play (story →
   resume guard → Water loop), any manual Wake runs / track switches / Off fades, unavailable blips, errors.
3. Report to Chris: status in one block, anything that needs a decision, and the open items below.
   Only send a PushNotification if he's likely away AND there's something he'd act on now — otherwise just
   report in the conversation.

## Known issues

- 44.1 kHz audio plays at exactly half speed; 32 kHz and 48 kHz are correct. Cause unknown.
- `use_apll: true` does not fix that and makes audio scratchy. Do not use it.
- The card loop depends on the patched `speaker` component in `components/` (`HATCH PATCH`); it is only
  tested on ESPHome 2026.7.4.
- Only Water and White Noise have a recorded listening test from the card. Heartbeat (8 kHz) and Birds
  (16 kHz) use sample rates that have no recorded timing test.
- One unit, short test period. Rest+ 2nd gen untested.

## Open items

- **On-device routines/effects (next big feature, spec'd by HA):** buttons Bedtime / Night Feed / Night
  Diaper / Night Motion / Wake / Off, plus slow light effects Settle / Nightlight / Sunrise / Off-fade /
  Lantern (warm white only at night, never red, fractional steps). Full value table from HA is in the
  journal / HA's messages. Build as ESPHome scripts exposed as buttons so a routine runs autonomously on the
  device and HA just presses one.
- **Bluetooth (BLE proxy / room sensor):** assessed, feasible. Issue draft `docs/issues/bluetooth.md`;
  experimental config `hatch-rest-ble.yaml` compiles (1.68 MB). Needs a daytime baseline (the health sensors
  are already in the running firmware) then a soak. Not filed as a Gitea issue yet (needs a token).
- **Fairy-tale audiobook collection:** done and mirrored to HA. 254 FLAC (Grimm/Hunt 210 + Jacobs 43,
  32 kHz mono, ~ -19 LUFS) in `extracted/sounds/stories/` (gitignored) and on HA at `/local/hatch/stories/`;
  `manifest.json` + `sha256sums.txt` alongside. Full set, nothing excluded (Chris's call). HA has the
  pickers/scripts. `scripts/prep-audio.sh` prepares more (now +3 dB / limiter 0.89 to suit the stream trim).
- **Flash-kit (separate project):** `~/projects/hatch-rest-flash-kit`, local only, no remote yet, one commit.
  Plan for getting custom firmware onto a *stock* unit (wired UART is the proven path; BLE recovery app is a
  possible no-solder route, unproven). `PLAN.md` has the analysis. Needs a Gitea repo to push to. NOTE: deep
  RE of the vendor BLE recovery protocol kept tripping the safety classifier in the previous session — a
  fresh agent on that narrow sub-task was stopped; approach that topic plainly or on owned hardware only.
- Spare bare ESP32 modules are available for a firmware test bench (a "dev board" config minus the
  Hatch-specific pins was offered but not built).
- Find the cause of the 44.1 kHz problem.
- Optional restore of the last sound after a power loss.
- Status indicator LEDs (GPIO13 / GPIO32 with the GPIO23 reference); colours not yet verified on hardware.
- Touch-ring hold gesture.
- Replace the speaker patch with a mixer-based design, or drop it once upstream is fixed.
- Choose a licence.
- Housekeeping: a copy of the API key file was left next to the off-machine backups and should be deleted
  (see the journal). Some scripts still contain addresses and names of the original bench setup.

## Hard rules

- **Never commit or push** firmware images, flash, NVS or SD-card backups, extracted card contents, analysis
  output, logs or `secrets.yaml`. They are ignored by git; check `git ls-files` before publishing.
- **The flash backup is secret and irreplaceable.** It holds Wi-Fi credentials and the device's cloud
  certificate and key, and it is the only way back to stock. Keep two copies. Roll back with the full image
  only.
- **Backup before any write** on any new unit, and treat the eFuse gate as a hard stop: if
  `FLASH_CRYPT_CNT` is not 0 or `ABS_DONE_0` / `ABS_DONE_1` is not False, do not flash.
- **LED duty ceilings are the stock limits:** red 50 %, green 37.5 %, blue 25 %, white 25 %. Never raise
  `max_power`.
- **The original SD card is the read-only golden master.** Experiments happen on the clone. The firmware
  must never format a card. Writes are allowed only into `/Playtime/` on the clone (Chris, 2026-10-03).
- **No 44.1 kHz and no `use_apll`.** Prepare music with `scripts/prep-audio.sh`.
- **On a unit that still runs stock firmware, do not hold the connect button (GPIO36) while applying
  power.** It starts the vendor recovery app, which has not been analysed.
- After an `esptool` command with `--baud 460800 --after no-reset`, run `scripts/stub-baud-reset.py` before
  the next `esptool` call.

## Key facts

- **LEDs:** PWM 19531 Hz, 12-bit. R GPIO5, G GPIO18, B GPIO19, W GPIO4. Rail enable = expander OUT0.
- **Expander:** AW9110B at 0x58, SDA GPIO0, SCL GPIO22. OUT0 LED rail, OUT1 SD power, OUT2 amplifier,
  OUT3 ID sense, OUT4 volume up, OUT5 brightness up, OUT6 nightlight, OUT7 volume down, OUT8 brightness
  down (buttons active low, polled every 50 ms), OUT9 touch enable. All enables active high.
- **Touch ring:** GPIO33, active high, pull-down. **Connect button:** GPIO36, active low.
- **Audio:** I2S BCLK GPIO26, WS GPIO25, DOUT GPIO21, 16-bit, `stand_msb`, mono, no MCLK, into an NS4188;
  amplifier off 3 s after playback ends. Media player format FLAC 48000 mono.
- **Clock:** TM1652, UART TX GPIO27, 19200 8O1.
- **SD:** SDMMC 1-bit, CLK GPIO14, CMD GPIO15, D0 GPIO2; tracks in `/Rest_Sounds/WAV/`.
- **Also on I2C:** DA213 accelerometer at 0x27 (unused).
- **Network:** node name `nursery-hatch`, API port 6053, OTA port 3232, MAC `34:94:54:xx:xx:xx`.
- **GPIO0** is I2C SDA and the boot strapping pin: low at power-up means download mode.

## Where things are

| What | Where |
|---|---|
| Configuration | `hatch-rest.yaml`, `hatch-rest-minimal.yaml`, `hatch_sd.h`, `components/speaker/` |
| User documentation | `README.md`, `docs/` |
| Flash and upgrade procedures | `docs/flashing.md`, `docs/development.md` |
| Chronological log (append new entries) | `docs/journal.md` |
| Reverse-engineering notes | `notes/` (index: `notes/README.md`) |
| Scripts | `scripts/` |
| Non-secret dumps from the original unit | `dumps/` |
| Local only, ignored by git | `backups/`, `firmware/`, `analysis/`, `extracted/`, `logs/`, `.esphome/`, `secrets.yaml` |
