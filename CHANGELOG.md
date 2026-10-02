# Changelog

All notable changes to this project are documented in this file. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.0-alpha.4] - 2026-10-02 (flashed, not tagged: waiting for Chris's test)

### Added
- **Beat** light effect. The light rests dimmed and flashes up on transients such as drum hits and claps. A hit
  is spectral flux well above its own running average. Live settings: `Beat Sensitivity`, `Beat Decay`, and the
  base level from `Reactive Depth`.
- **Display** select, so the 4-digit display can show more than the time:
  - `Clock`
  - `Bunny`: a hopping bunny, one hop per beat
  - `Ticker`: scrolls `Display Text`, with `Ticker Speed`
  - `Text`: up to 4 still characters
  - `Talk`: a face whose mouth moves with speech
  - `Custom`: an AI-generated animation sent as text in `Display Art` (`scripts/ai-display-art.py`)
  - 14 clock-art animations (`display_art.h`, previews in `docs/display-art.md`)

  Animations obey `Clock Display`: off means blank.
- Touch-ring gestures: double tap = skip, triple tap = next colour, hold = pause/resume. There is also a
  `Gesture` event entity for playlists (`docs/gestures.md`).
- The connect button plays a toot (daytime only).
- Update progress on the clock during an OTA: `P 42`, then `donE` or `Err`.

### Changed
- Level tap: 10 ms blocks, and a flux (first-difference) measure next to the level.
- Audio Reactive auto-gain start and floor halved, to match the quieter alpha.3 levels.
- Card-sound themes follow the nursery colour rule: Heartbeat pink instead of amber, Twinkle pale blue instead
  of gold.

### Known issues
- Loop Time reaches 50-70 ms while streaming with API clients attached. It is about 20 ms when idle.
- `Custom` animations from the local 8B model are hit and miss.

## [0.1.0-alpha.3] - 2026-10-02 (never tagged; superseded by alpha.4)

### Changed
- Card sounds play with the stock per-track gain: mono 50 %, stereo 64 %, and extra cuts for pink noise, dryer
  and heartbeat.
- Streams play at half scale, so volume 100 % is the same ceiling for every source.

### Added
- Health sensors: `Heap Free`, `Heap Max Block`, `Loop Time`, `WiFi Signal`.

### Fixed
- The amp dropped 3 s into a stream.

### Verified on the unit (2026-10-02 desk test)
- Fade to Off, track-to-track switching, rapid switching, and Off during a fade-in.
- Card ↔ stream hand-overs.
- HA's Wake routine.
- Clean at full volume.
- Heartbeat (8 kHz) and Birds (16 kHz) play at the right speed.
- All six buttons and the touch ring.

## [0.1.0-alpha.2] - 2026-10-01

### Added
- `hatch_led` light driver: the stock firmware's brightness mapping (curve on intensity only, linear colour,
  per-channel floors). Low brightness levels are now visible and mixed colours keep their hue.
- **Audio Reactive** light effect, themed per card sound, with live `Reactive Smoothing` / `Reactive Depth`.
- Fades in the card player: sounds ramp in, and ramp out on Off or when switching tracks.
- `Clock Display` switch.

### Fixed
- Amp switched off 3 s after any volume change or pause during card playback.
- Reboot (and silence) after 15 min without a Home Assistant connection.
- Media format declared as 48 kHz (44.1 kHz plays at half speed; still open).

### Known issues
- Fade-out to Off and track-to-track switching are untested on the unit.
- Card tracks play 6-12 dB louder than the stock firmware played them (no per-file gain table yet).
- Heartbeat (8 kHz) and Birds (16 kHz) are untested sample rates.

## [0.1.0-alpha.1] - 2026-10-01

First alpha. ESPHome 2026.7.4 (ESP-IDF) on a Hatch Rest 2nd gen, flashed over UART after an eFuse check
and a verified full flash backup. Tested on one unit.

### Added

- RGBW light on four PWM channels, limited to the stock LED duty ceilings (50 / 37.5 / 25 / 25 %).
- Clock on the TM1652 display (12-hour, SNTP) with a `Clock Display` switch.
- Five buttons through the AW9110B expander, the connect button and the touch ring as binary sensors, with
  on-device actions: volume up/down, brightness up/down, nightlight toggle, touch toggles the light.
- I2S audio through the NS4188 amplifier, with automatic amplifier enable.
- Looped playback of the stock WAV tracks from the microSD card (`hatch_sd.h`), selected with the `Sound`
  select, and an `SD Sound Playing` binary sensor.
- Streaming through the speaker media player (declared format FLAC, 48 kHz, mono; FLAC, MP3 and WAV
  decoders), with hand-over between stream and card playback.
- OTA updates, encrypted native API, fallback access point.
- `hatch-rest-minimal.yaml` for the first serial flash.
- `scripts/backup-and-gate.sh` (eFuse gate and verified 16 MB backup) and `scripts/prep-audio.sh` (audio
  preparation).
- Documentation: hardware, flashing, audio, Home Assistant, development.

### Known issues

- 44.1 kHz audio plays at half speed; 32 kHz and 48 kHz are correct.
- `use_apll: true` makes audio scratchy and must not be used.
- Requires a locally patched copy of ESPHome's `speaker` component (`components/speaker/`); without it card
  loops are switched off after any stream.
- Tested on a single unit only; Rest+ 2nd gen untested.
- Status indicator LEDs, accelerometer and Bluetooth are not used.
