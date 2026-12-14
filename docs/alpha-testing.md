# Alpha testing

Thank you for trying Unhatched on your own Hatch Rest (2nd gen, HBREST2). Until now it has run on one unit only:
yours is the second. This page covers what is different for an alpha tester. The full procedure is in
[flashing.md](flashing.md), and the [README](../README.md) describes what the firmware does.

## What you get

**0.1.1-dev.6**, the build that has run on the maintainer's unit since 2026-12-09. It is 0.1.0 (rc.8, soaked for weeks)
plus:

- **The rest of the stock card plays.** Its 129 other sleep sounds appear under `Sound`. With Home Assistant, the
  Hatch Rest Mini and Restore stories, songs and meditations become story collections.
- **Story Light.** While a story plays and the light is on, the light swells gently with the voice.
- **A short Wi-Fi drop no longer ends a story.** A story streamed from a file resumes at the same spot, and the
  Spotify bridge's stream reconnects.
- **Stream starts no longer freeze the clock and buttons** for up to half a second.

Every change is in [CHANGELOG.md](../CHANGELOG.md), under Unreleased. The device tests are in
[test-runs/](test-runs/): `stock-library-0.1.1-dev.md` and `stream-retry-0.1.1-dev.6.md`.

## Before you start

- Flashing erases the stock firmware and the device's cloud identity. **Take the 16 MB flash backup first**
  (step 4 of [flashing.md](flashing.md)), check it, and keep a second copy somewhere else. It is the only way back
  to stock.
- **Opening the case is not written up yet.** Ask the maintainer before you start: they have opened theirs and will
  walk you through it. Their notes from your opening will become that section of flashing.md.
- There is no release image or browser installer yet. That comes with the first public release. For now, build
  your own (path B in flashing.md) with **ESPHome 2026.7.4** exactly: `components/speaker/` is a patched copy of
  that release, and other versions are untested.
- The SD card stays in the Hatch. The firmware reads the stock files where they are and writes only to its own
  `/Playtime/` folder; it never formats the card.

## Install

1. Clone this repository (you were invited to it), then `cp secrets.yaml.example secrets.yaml` and fill it in.
   Never share or commit that file: it holds your Wi-Fi password and the device keys.
2. Follow [flashing.md](flashing.md) from step 1, path B: compile both configurations before you open the unit,
   then wiring, download mode, backup, erase, the minimal image, and the full configuration over Wi-Fi.
3. Home Assistant (optional): [home-assistant.md](home-assistant.md). The Spotify bridge (`runtime/spotify/`) is
   optional too.

Updates: pull this repository and `esphome run hatch-rest.yaml --device <ip>` by day, with nothing playing.

## What to send back

The most useful report is short: what you did, what you expected, what happened, and when (to the minute).

- **The device log** of that moment, if you can: `esphome logs hatch-rest.yaml --device <ip>` while it happens.
  Lines with `[W]`, `[E]` or `pipeline` matter most.
- **First boot:** the reset reason and the first 30 lines of the log. Does the clock show the time? Does every
  button and the touch ring work? Does a sound play from the card?
- **By ear:** a stock song and a stock loop at your usual volume. Right pitch? Any crackle or clicks, at the start
  of a sound or between loops?
- **By eye:** the light at its lowest levels (1-10 %). Any flicker or steps?
- **Your nights:** whether anything restarted, went silent or changed by itself overnight.

Open an issue in this repository, or send it to the maintainer directly. Don't post anything that contains your
`secrets.yaml` values, the backup, or your device's MAC address.

## Known issues

The open ones are in [ISSUES.md](ISSUES.md). The ones you might meet:

- **#43:** some stock loops log `Parent bus is busy` once at their start. It clears a second later; nothing is
  heard.
- **#57:** the Spotify bridge depends on librespot 0.8.0, whose session to Spotify can die while idle. The bridge
  restarts it, but a story picked in exactly that window can fail once.
- **#4:** in early tests 44.1 kHz audio played at half speed on this hardware. The card player now converts the
  stock card's 44.1 kHz files, but prepare your own audio at 48 kHz (`scripts/prep-audio.sh` does).

## Going back

- **To stock:** write your backup back ([flashing.md: Rollback to stock](flashing.md#rollback-to-stock)).
- **To an earlier Unhatched build:** check out its tag or commit and `esphome run` it again.
