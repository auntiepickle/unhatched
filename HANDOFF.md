# Maintainer notes

Short orientation for whoever picks this project up next. User-facing documentation is in
[README.md](README.md) and [docs/](docs/); the history is in [docs/journal.md](docs/journal.md).

## Current state (2026-10-02 ~10:00)

- One Hatch Rest 2nd gen (HBREST2, ESP32-WROVER-E, 16 MB flash, 8 MB PSRAM) runs ESPHome 2026.7.4
  (`hatch-rest.yaml`), is reassembled, in use in a nursery and adopted by Home Assistant (session "HA" on
  192.168.1.41, bridge `bridge:session_0192ELKaW3NtsWxuBBz6YHLR`; coordinate audio/light/story behaviour
  with it — it owns the HA automations, dashboard, story pickers and bedtime routine).
- Device is at 192.168.1.4 (`nursery-hatch`). Control from this repo: `scripts/hatch-api.py`
  (`list | light | off | switch | play <url> | stop | volume | select`); ground truth for events is
  `esphome logs hatch-rest.yaml --device 192.168.1.4`. The key is in `secrets.yaml` (never print it).
- **Firmware currently flashed: committed `hatch-rest.yaml` @ commit `ad1787f`, project version string
  `0.1.0-alpha.3`.** NOT yet tagged. Last clean tag is `known-good-clock` (older). A built OTA image of the
  running firmware is at `builds/hatch-rest-0.1.0-alpha.3-rc3.ota.bin` (gitignored).
- Working and confirmed on hardware: RGBW light driven by the local `components/hatch_led` driver (stock
  brightness mapping + dithering — see docs/journal), `Audio Reactive` light effect (per-sound colour
  themes; `Reactive Smoothing` / `Reactive Depth` numbers), TM1652 clock with `Clock Display` switch, five
  expander buttons plus the connect button, touch ring, I2S audio, looped card playback (`Sound` select)
  with on-device fades, streaming through the speaker media player, health sensors (`Heap Free`,
  `Heap Max Block`, `Loop Time`, `WiFi Signal`), OTA. Amp fix verified: a stream keeps the amp on.
- The unit runs from a cloned microSD card. The original card is the golden master, on the shelf.
- The stock firmware exists only as the 16 MB backup (verified by two identical reads; a second copy is on
  the precious `chrisPrivate` share). Rollback = write that image to offset 0; UART wires removed, so a
  rollback or any serial work means re-opening the unit. A rollback has not been tried.

### ACTION REQUIRED FIRST — audio levels are live but untuned

The alpha.3 audio-gain changes went live with the 2026-10-02 morning amp-fix flash (they were in the
working tree), **not** as the planned tuned daytime flash. So right now:
- card sounds play ~6 dB quieter than the alpha.2 era (stock per-track gain: mono ×0.5, White Noise/Dryer/
  Heartbeat cut further — `hatch_sd.h::stock_gain`);
- every stream (story/song/TTS) plays ~6 dB quieter (half-scale trim in the `speaker` pipeline tap,
  `components/.../audio_pipeline.cpp`, search `scaled`).
HA re-mapped its volumes at ~10:00 (CONFIRMED): Nap Time 0.36→0.48, Lullaby 0.35→0.47, sleep-mode Water
restore target →0.48. Nursery night sound is Water (not White Noise), so no extra bump. Feed/diaper/motion
(0.34/0.25/0) live only in the future firmware-routine spec, not in HA. So the urgent level mismatch is
closed; what remains is the by-ear calibration below. See `notes/stock-volume-law.md` and
`notes/audio-gain-research.md`. Prepared story files were NOT re-exported hotter; they sit ~ -19 LUFS and
now play ~ -25 at the amp — acceptable, user adjusts by ear (manual Play keeps the level you set).

### Staged, not yet done

- Tag the running firmware once the levels are confirmed good: `v0.1.0-alpha.3` (CHANGELOG has a 0.1.0-alpha.2
  entry; add alpha.3). `v0.1.0-alpha.1`/`.2` were tagged earlier.
- Flash-day checklist for the gain change is `docs/alpha3-plan.md` — most of it is moot now that alpha.3 is
  already flashed, but the *calibration* step still matters: measure SPL at the pillow with a phone app,
  find the volume reading 50 dBA = night ceiling, set bedtime ~5 dB below. Not done.
- Test on the unit (child must be out of the room): fade-out to Off and track-to-track switching (first real
  use is HA's 06:00 Wake → Ocean), full-scale distortion re-test, Heartbeat (8 kHz) and Birds (16 kHz) speed.
- A scheduled 10:00 check-in (CronCreate) existed in the previous session; **it is session-only and died when
  that session's context was cleared.** Re-create if still wanted.

## Check-in routine (run this when asked to "check in", or at the start of a session)

Durable version of the old session-only 10am cron — it lives here so it survives a context clear.
Do it read-only; never flash or change sound/light without Chris's go-ahead.

1. Device status (read-only) via the `aioesphomeapi` pattern in `scripts/hatch-api.py` (key from
   `secrets.yaml`, never print it): online? version string? Speaker state + volume, Sound select,
   SD Sound Playing, Light (on/brightness/effect), Clock Display, Amp Enable, and the health sensors
   (`Heap Free`, `Loop Time`, `WiFi Signal`). Loop time should be well under 30 ms; heap > ~120 KB.
2. Ask HA (`bridge:session_0192ELKaW3NtsWxuBBz6YHLR`) for anything overnight: did bedtime play, did the
   06:00 Wake routine's track-switch/Off fades behave (first real use), any errors.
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
  must never write to or format a card.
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
