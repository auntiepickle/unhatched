# Changelog

All notable changes to this project are documented in this file. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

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
