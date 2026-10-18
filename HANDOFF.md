# Maintainer notes

Short orientation for whoever picks this project up (updated 2026-10-18). User-facing documentation is in [README.md](README.md)
and [docs/](docs/); the history is in [docs/journal.md](docs/journal.md); open work is in
[docs/ISSUES.md](docs/ISSUES.md).

## Open work (2026-10-18), in order

1. **Three deploys wait for the maintainer's approval on the Home Assistant host** (the session that runs it
   refuses relayed go-aheads, by design): `scripts/hatch-show.py` + `scripts/hatch-modes.py` (Playtime off now
   stops the song it started; `/status` reports the current item for as long as the show runs) and Hatch Studio
   2.4.1 (`portal/`, now-playing from the device's own `Now Playing` sensor; 2.4.0 did not strip the rc23 `#tag`).
   The show files need a container restart with Playtime off; the panel needs `?v=2.4.1` and an HA restart.
2. **Live test of the Nursery dashboard hooks** at low volume (Stop ends everything; Playtime off; Prev/Next/Toot
   with and without the show). The HA-side fixes are live; the test waits for the household's OK.
3. **Issue #38** (a stream stuck PLAYING after a reader error): rc22's backstop is on the device; still *watching*.
4. **Decisions owed by the household:** #36 Room Theme evening cutoff; #14 feed/diaper buttons and the red projector;
   #10 should `Sound = Off` stop a stream; #9 heartbeat inaudible at night; #11 amp pops.
5. **Spotify follow-ups:** a toot during a Spotify story is a no-op (#40); direct mode (no Home Assistant) is tested
   only against a simulated Hatch (#41); librespot may restore a saved volume below 100 % without an event (#41).
6. **Publish:** the single-commit `publish` branch mirrors `master` and is ready for the first push to a private
   GitHub repository (not created yet). Before a release: the HA side re-runs its scrubbed export into
   `homeassistant/`, then `CHANGELOG.md` gets a version.
7. **Pre-1.0 (design review D5/D6):** promote the root headers to `components/`, file the speaker patch upstream,
   one content manifest. **HACS** ([docs/hacs-plan.md](docs/hacs-plan.md)): step 3, the integration skeleton, only
   when asked.
8. Smaller: #34 clock-friendly mode names, #33 song-start glitch, show decision-function tests (review F7).

## Current state (2026-10-18)

- One Hatch Rest 2nd gen (HBREST2, ESP32-WROVER-E, 16 MB flash, 8 MB PSRAM) runs ESPHome 2026.7.4 from
  `hatch-rest.yaml` and is adopted by Home Assistant. Firmware `0.1.0-alpha.4` **rc23** is on the device
  (flashed 2026-10-11): the device owns its playback state (`Now Playing`, `Card Ack` with request tags, `Echo`),
  plus the issue #38 backstop. Nightly use since 2026-10-01. Daytime "power-on" resets are usually a toddler
  unplugging it.
- **All library audio plays from the microSD card.** `/Playtime/` on the cloned card holds WAV copies of every
  song, joke, phonics clip, story and sound effect (547 files). `Card Sync` fills it from Home Assistant's
  `www/hatch/card/`; `Card Play` plays one file (`path[@offset][#tag]`) and `Card Ack` answers with the tag.
  Streams over Wi-Fi are a daytime-only fallback, except the two streaming sources below.
- **Spotify on the Hatch** ([runtime/spotify/](runtime/spotify/)): a Spotify Connect receiver ("Nursery Hatch" in
  the app) and a bridge that serves a 48 kHz mono MP3 stream. Home Assistant starts and stops the Hatch from the
  receiver's events under the household guards; the app's volume and the Hatch's volume sync both ways; a pause
  keeps the Hatch on Spotify; the end of an album ends story time (Water comes back). "Hatch…" playlists are
  bedtime-story collections and appear in Hatch Studio. This streams at night by explicit decision: the one
  exception to card-only. Without Home Assistant the bridge drives the Hatch itself (direct mode).
- **Home Assistant owns the behaviour:** bedtime and nap routines, story and song pickers (with Shuffle), the
  toot button (card-only, interrupts and resumes), Grandparents Mode, Room Theme, the content mirror, the Spotify
  automations and the Hatch Studio panel (2.4.0 live, 2.4.1 pending). A scrubbed export is in
  [homeassistant/](homeassistant/); it lags the live configuration and is regenerated before a release.
- **The Playtime show** (`scripts/hatch-show.py`) runs in a container next to Home Assistant ([runtime/](runtime/));
  `scripts/hatch-modes.py` is its `:8098` control API (control endpoints answer loopback only; `/status` is open
  on the LAN). The show follows `Card Ack` tags. The source of truth is this repository; the container mounts a
  copy, and every deploy is done by the Home Assistant side with the maintainer's approval.
- **Content** is built on a workstation (`scripts/show/build.py`; `card_export.py` and `manifests.py` for the
  card) and pushed to Home Assistant over a file share. Audio files are not in the repository.
- **Watching the device:** `scripts/hatch-status.py` (read-only snapshot, `--idle`, `--logs`, `--echo`) and
  `scripts/hatch-monitor.py` (a user service that logs every state change, reboot and warning; see
  [docs/development.md](docs/development.md)). Read the monitor log before guessing what happened overnight.
- The unit runs from a **cloned** microSD card. The original card was imaged (verified, two copies) and has since
  died; the image is the record of the stock contents.
- The stock firmware exists only as the 16 MB flash backup (verified, two copies). Rollback = write that
  image to offset 0. The UART wires have been removed.

## House rules for the content

- Kid-safe only. "Toot", never the other word: everything spoken goes through
  `scripts/show/content/kid_words.json` / `scripts/kidify.py`, and the Home Assistant side applies the same
  table.
- No red or orange light at night; pink is preferred.
- Punchlines get a real beat (about 1.4 s) before them; dialogues use two voices; no canned giggles.
- Night paths always win: sleep mode blocks scenes, toots, effects and new playback.

## Hard rules

- **Never commit or push** firmware images, flash, NVS or SD-card backups, extracted card contents, analysis
  output, logs, `secrets.yaml` or `scripts/conductor/config.json`. They are ignored by git; check
  `git ls-files` before publishing.
- **The flash backup is secret and irreplaceable.** It holds Wi-Fi credentials and the device's cloud
  certificate and key, and it is the only way back to stock. Keep two copies. Roll back with the full image
  only.
- **Backup before any write** on any new unit, and treat the eFuse gate as a hard stop: if
  `FLASH_CRYPT_CNT` is not 0 or `ABS_DONE_0` / `ABS_DONE_1` is not False, do not flash.
- **LED duty ceilings are the stock limits:** red 50 %, green 37.5 %, blue 25 %, white 25 %. Never raise
  `max_power`.
- **The verified card image is the master copy of the stock contents.** The firmware must never format a
  card. Writes are allowed only into `/Playtime/`.
- **No 44.1 kHz and no `use_apll`.** Prepare music with `scripts/prep-audio.sh` (48 kHz mono FLAC).
- **On a unit that still runs stock firmware, do not hold the connect button (GPIO36) while applying
  power.** It starts the vendor recovery app, which has not been analysed.
- After an `esptool` command with `--baud 460800 --after no-reset`, run `scripts/stub-baud-reset.py` before
  the next `esptool` call.
- Daytime flashing only, and never while audio plays. An OTA cuts whatever is playing.
- Deploys to the Home Assistant host (show files, the panel, the Spotify container) go through the Home Assistant
  side and need the maintainer's direct approval there; never work around that.
- Spotify audio is never saved as files or put on the card; librespot's own encrypted cache is the only cache.

## Key facts

- **LEDs:** PWM 19531 Hz, 12-bit. R GPIO5, G GPIO18, B GPIO19, W GPIO4. Rail enable = expander OUT0.
- **Expander:** AW9110B at 0x58, SDA GPIO0, SCL GPIO22. OUT0 LED rail, OUT1 SD power, OUT2 amplifier,
  OUT3 ID sense, OUT4 volume up, OUT5 brightness up, OUT6 nightlight, OUT7 volume down, OUT8 brightness
  down (buttons active low, polled every 50 ms), OUT9 touch enable. All enables active high.
- **Touch ring:** GPIO33, active high, pull-down. **Connect button:** GPIO36, active low.
- **Audio:** I2S BCLK GPIO26, WS GPIO25, DOUT GPIO21, 16-bit, `stand_msb`, mono, no MCLK, into an NS4188;
  amplifier off 3 s after playback ends. Media player format FLAC 48000 mono.
- **Clock:** TM1652, UART TX GPIO27, 19200 8O1.
- **SD:** SDMMC 1-bit, CLK GPIO14, CMD GPIO15, D0 GPIO2; stock tracks in `/Rest_Sounds/WAV/`, the library
  in `/Playtime/`.
- **Also on I2C:** DA213 accelerometer at 0x27 (unused).
- **Network:** node name `nursery-hatch`, API port 6053, OTA port 3232. Hatch MACs start `34:94:54`.
- **GPIO0** is I2C SDA and the boot strapping pin: low at power-up means download mode.
- The ESPHome API is one ordered TCP stream: once a `device_info()` round trip answers, every state the
  device sent before it has arrived. The show uses that to tell "card did not start" from "late state".

## Lessons that cost time

- Verify playback by reading state back (`SD Sound Playing`, the media player state), never by "no errors in
  the log". A soak without read-back is not a soak.
- Home Assistant's view of the device lags by seconds on a weak Wi-Fi link. Any "it did not start, stream
  instead" logic must wait and check freshness, or it will kill a card item that is playing.
- `pkill -f` / `pgrep -f` with a pattern that appears in the same command line kills the calling shell.
- OpenBeken caches scripts by file name: a changed script needs a new name or a reboot.
- A build or download job on the machine that serves audio makes the audio stutter. Nothing serves audio
  from a workstation any more; keep it that way.
- Never block while holding a lock in a streaming server: one slow client froze the whole Spotify bridge for
  25 s (2026-10-15) and ended a story. Drop slow clients without waiting.
- A `.gitignore` line with a trailing comment never matches; comments go on their own line.
- When a story or song "did not stop", read the device's `Now Playing` and the show's `/status` before blaming
  the dashboard: on 2026-10-17 the switch was off and the song really was still playing.

## Where things are

| What | Where |
|---|---|
| Firmware configuration | `hatch-rest.yaml`, `hatch-rest-minimal.yaml`, `hatch-rest-ble.yaml`, `hatch_sd.h`, `hatch_card.h`, `hatch_osd.h`, `display_art.h`, `components/` |
| User documentation | `README.md`, `docs/` |
| Flash and upgrade procedures | `docs/flashing.md`, `docs/development.md` |
| Chronological log (append new entries) | `docs/journal.md` |
| Issue list | `docs/ISSUES.md`, details in `docs/issues/` |
| Reverse-engineering notes | `notes/` (index: `notes/README.md`) |
| Playtime show, content build, conductor | `scripts/hatch-show.py`, `scripts/show/`, `scripts/conductor/` |
| Show runtime container | `runtime/` |
| Spotify Connect receiver and bridge | `runtime/spotify/` |
| Device snapshot and monitor | `scripts/hatch-status.py`, `scripts/hatch-monitor.py` |
| Hatch Studio panel | `portal/` |
| Home Assistant configuration (scrubbed export) | `homeassistant/` |
| Non-secret dumps from the original unit | `dumps/` (your own unit's go to the ignored `dumps/local/`) |
| Local only, ignored by git | `backups/`, `firmware/`, `analysis/`, `extracted/`, `logs/`, `builds/`, `.esphome/`, `secrets.yaml` |
