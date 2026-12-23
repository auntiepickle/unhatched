# Contributing

This is an early alpha that runs on a single device. Reports from other units are the most useful
contribution right now.

## Reporting

Use the issue forms on GitHub (bug report, feature request); the bug form asks for everything below. If you write
an issue by hand, please include:

- device model (Rest 2nd gen or Rest+ 2nd gen) and, if you know them, board marking and stock firmware version,
- ESPHome version and the release or commit of this repository,
- the relevant part of the device log (`esphome logs hatch-rest.yaml --device <device-ip>`),
- for audio problems: format, sample rate and how the audio was played (card, Home Assistant, direct URL).

**Remove secrets first.** Never post `secrets.yaml`, API keys, Wi-Fi credentials, flash dumps or NVS dumps.
A flash backup contains your Wi-Fi password and the device's private key.

## Changes

- Keep changes small and say how you tested them on hardware. The checklist is in
  [docs/development.md](docs/development.md#what-to-test-after-a-change).
- Run `esphome config` and `esphome compile` on `unhatched.yaml`, `hatch-rest.yaml` and `hatch-rest-minimal.yaml`.
- Do not raise the LED `max_power` limits, do not write outside `/Playtime/` on the SD card from the firmware, and do not
  enable `use_apll`.
- Changes under `components/speaker/` must stay minimal and marked `HATCH PATCH`; that code is ESPHome's
  and remains under its licence.
- Update the docs and add a line to [CHANGELOG.md](CHANGELOG.md) under "Unreleased".
- The pull request template lists the checks. Releases are cut by the maintainer following the
  [release procedure](docs/development.md#release-procedure).

## What must never be in the repository

- Hatch firmware images or anything extracted from them.
- Hatch audio files.
- Flash, NVS or SD-card images, certificates, keys, credentials.

## Licence

This project is licensed under the [GPL-3.0-or-later](LICENSE). By contributing you agree that your
contribution is licensed under the same terms. Open an issue before investing time in a larger change.
