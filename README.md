# Unhatched

**ESPHome firmware and Home Assistant setup for the Hatch Rest (2nd gen).**

Local-only firmware for the **Hatch Rest 2nd gen** night light / sound machine (model HBREST2, ESP32-WROVER-E).
It replaces the stock cloud firmware with [ESPHome](https://esphome.io), so the light, the clock, the buttons,
the touch ring and the speaker become ordinary Home Assistant entities, and the sounds that ship on the
device's own microSD card keep playing with no cloud and no Wi-Fi.

![status: alpha](https://img.shields.io/badge/status-alpha-orange)
![version: 0.1.1 alpha](https://img.shields.io/badge/version-0.1.1--alpha-blue)
![licence: GPL-3.0-or-later](https://img.shields.io/badge/licence-GPL--3.0--or--later-blue)
![ESPHome 2026.7.4](https://img.shields.io/badge/ESPHome-2026.7.4-lightgrey)
![framework: esp-idf](https://img.shields.io/badge/framework-esp--idf-lightgrey)

**Your Hatch already runs Unhatched?** [The first start](docs/first-start.md): your phone is enough. ·
**It still runs its own software?** [For testers](docs/alpha-testing.md). ·
**You build ESPHome yourself?** Read on.

**Status: alpha.** Every subsystem is in nightly use on one unit; the release test records what has been checked and what only the maintainer has listened to. Nothing has been tested on a
second unit. See [Known issues](#known-issues).

> [!WARNING]
> - This project is **not affiliated with, endorsed by or supported by Hatch**. "Hatch" and "Hatch Rest" are
>   trademarks of Hatch Baby, Inc. and are used here only to name the device this firmware runs on.
> - Building your own, a full backup and recovery mean **opening the device and soldering four wires** to the ESP32
>   module. That may affect your warranty and can permanently break the device.
> - **After a power cut** the Hatch comes back with the light, the clock setting and the loop sound it was playing
>   (Water and the other stock sounds; a story, song or stream does not resume). Settings change on flash every
>   10 s, so a change made in the last few seconds before the cut can be lost.
> - Flashing **erases the stock firmware and the device's cloud identity**. The only way back is the full
>   16 MB flash backup you take first. Make it, verify it, and keep a second copy somewhere else.
> - **No Hatch firmware and no Hatch audio is distributed here.** The sound loops are read from the microSD
>   card that came in your own device.
> - This is a nursery device. Test thoroughly before you rely on it at bedtime, and keep the stock backup.

## Features

- **RGBW light**: colour and warm white as one Home Assistant light, limited to the stock LED duty ceilings.
- **Clock**: the 4-digit display shows the time (12 h, SNTP) and can be switched off for the night.
- **Sounds from the card**: the stock tracks loop gaplessly and losslessly straight from the microSD card,
  chosen with a `Sound` select. Works with Wi-Fi and Home Assistant down.
- **All the audio on the stock card**: the card also carries the sounds of Hatch's other products, about 117 hours.
  Its 129 other sleep sounds are in `Sound` too, and its songs, lullabies, kids' stories, breathing exercises,
  meditations and audiobooks play from the card with `Card Play` (in Home Assistant: story collections). The device
  decodes the MP3s and converts 44.1 kHz to 48 kHz itself; nothing is copied, nothing is streamed.
- **Streaming**: the speaker is a Home Assistant media player for music, lullabies and TTS.
- **Physical controls work on the device itself**: volume up/down, brightness up/down, nightlight button,
  touch ring. Each is also exposed to Home Assistant.
- **Light effects that follow the sound**: `Audio Reactive` (level) and `Beat` (onsets), with depth and
  smoothing controls; both hold still at night. During a story the `Story Light` swells gently with the voice, at
  night too.
- **Display modes**: animations (Bunny, Dance, Equalizer, Fireworks, Waves, ...), a scrolling ticker, 4-character
  text, a talking face with expressions, custom frames; every change shows briefly as an overlay.
- **Touch gestures**: tap, double tap, triple tap and hold on the ring, plus a toot on the connect button
  ([docs/gestures.md](docs/gestures.md)).
- **A library on the card**: `Card Sync` copies every song, joke, phonics clip and story from Home Assistant
  into `/Playtime/` on the card (CRC-checked), and `Card Play` plays one file, so the whole show runs without
  Wi-Fi in the audio path. The firmware writes only inside `/Playtime/`, never to the stock folders.
- **Around the device** (optional): the Playtime show, Hatch Studio (a Home Assistant panel) and a Home
  Assistant configuration for bedtime, stories, songs and toots. See [docs/home-assistant.md](docs/home-assistant.md),
  [portal/](portal/README.md) and [homeassistant/](homeassistant/README.md).
- **Install from the browser**: a ready-made image with no credentials inside, flashed from Chrome or Edge at
  <https://auntiepickle.github.io/unhatched/> over the same four soldered wires; Wi-Fi is entered on the
  Hatch's own network (`hatch-rest-` and six letters or numbers), and the device is then used from its own web page (Home Assistant, if you run it,
  discovers it). The page installs the latest published release: before the first one it says so. Or build your
  own with your credentials compiled in.
- **Updates from the device**: a `Firmware` update entity checks the latest GitHub release once a day and installs it
  over the air from Home Assistant (release image only; see [Updates](#updates)).
- **Works without Home Assistant**: the device has its own web page with every control, and an on-device schedule
  (Bedtime and Wake Time) that starts the sound, dims the light and blanks the clock on its own
  ([Without Home Assistant](#without-home-assistant)).
- **OTA updates**, native API (encrypted when a key is set), fallback access point.

## Hardware

Hatch Rest, 2nd generation. The Rest+ 2nd generation is untested, and its battery is not supported.

## Home Assistant entities

Names as defined in [`unhatched.yaml`](unhatched.yaml). More detail and example automations:
[docs/home-assistant.md](docs/home-assistant.md).

| Entity | Type | What it does |
|---|---|---|
| Light | `light` | RGBW light. Colour and white are separate modes (`color_interlock`). Effects: `Audio Reactive`, `Beat`. |
| Speaker | `media_player` | Plays streams from Home Assistant (media and TTS); volume is shared with the card sounds. |
| Sound | `select` | Loops a track from the microSD card: Off, the twelve Rest sounds (Water, White Noise, Ocean, Rain, Wind, Crickets, Heartbeat, Dryer, Birds, Brahms, Twinkle, Rock-a-bye), then the card's 129 other sleep sounds (`/Sleep_Sounds`, `/Downloaded`), A to Z. |
| SD Sound Playing | `binary_sensor` | On while a card track is looping (the media player stays idle then). |
| Clock Display | `switch` | Off blanks the clock. The state survives reboots. |
| Story Light | `switch` | On (default): while a story plays (any stream, since the Hatch can't tell a story from a song; a card file under `Playtime/stories/`; or a stock-library track from `Card Play`) and the light is on with no effect, the light rests a little below its set level and rises to it with the voice; never brighter, never on by itself, also at night. The light's state in Home Assistant does not change. `Story Light Depth` (up to 60 %) sets how far it dips. |
| Volume Up Button, Volume Down Button | `binary_sensor` | Physical buttons; also change the speaker volume on the device. |
| Brightness Up Button, Brightness Down Button | `binary_sensor` | Physical buttons; also dim the light on the device. |
| Nightlight Button | `binary_sensor` | Physical button; toggles a dim warm-white light on the device, or what `Nightlight Button Action` says. |
| Touch Ring | `binary_sensor` | Touch ring on top. What a touch does is chosen with the selects below. |
| Connect Button | `binary_sensor` | The "two arrows" button. Does what `Connect Button Action` says ([gestures](docs/gestures.md)). |
| Ring Tap Action, Ring Double Tap Action, Ring Triple Tap Action, Ring Hold Action, Nightlight Button Action, Connect Button Action | `select` | What each touch does ([gestures](docs/gestures.md)). |
| Ring At Night | `switch` | Off (default): while the clock is dark only the single tap works. |
| Child Lock | `switch` | Off (default). On: the ring and every button do nothing, and the clock says LOC while it is on. Volume - and Brightness - held together for five seconds unlock. |
| Start Bedtime | `button` | What the schedule does at bedtime, now; also while the schedule is off. |
| Gesture | `event` | `tap`, `double_tap`, `triple_tap`, `hold` from the touch ring. |
| Display | `select` | What the 4-digit display shows: `Clock`, animations, `Ticker`, `Text`, `Talk`, `Custom`. |
| Display Text, Display Message, Display Art | `text` | Ticker/Text content, a message shown briefly, custom animation frames. |
| Face | `select` | `Talk`, `Surprised`, `Happy`, `Wink`: the talking face's expression. |
| Reactive Depth, Reactive Smoothing, Beat Sensitivity, Beat Decay, Story Light Depth, Ticker Speed | `number` | Effect, Story Light and ticker tuning. |
| Card Sync, Card Sync Stop | `button` | Fill `/Playtime/` on the card from Home Assistant's `www/hatch/card/`; stop it. |
| Card Sync Status | `text_sensor` | `idle`, progress, `done: N/N on card`, or `error ...`. |
| Card Play | `text` | Write `path[@seconds][#tag]` to play one file once from the card; `STOP[#tag]` stops it. The path is relative to `/Playtime/`, or starts with a stock folder (`RestMini_Sounds/`, `Restore_Sounds/`, `Sleep_Sounds/`, `Downloaded/`, `Rest_Sounds/`). WAV or MP3. The optional tag comes back on `Card Ack`. |
| Card Ack | `text_sensor` | The answer to `Card Play`, with the request's tag: `playing:<path>#tag`, then `done:`, `stopped:` or `error:<reason>:<path>#tag` (reasons `not-found`, `bad-wav`, `bad-mp3`, `unsupported`, `no-memory`, `busy`, `no-card`, `bad-request`, `read`). |
| Now Playing | `text_sensor` | What the device plays, from the device itself: `card\|<path>\|<start s>\|<tag>`, `loop\|<Sound>`, `stream\|<state>` or `idle`. |
| Echo | `text` | Ordered round trip: write any value and wait for the entity to report it back. Every state the device sent before it has then arrived, so "echo back, no ack" means a request did not start. |
| Schedule | `switch` | Turns the on-device schedule on or off. Kept across reboots. |
| Bedtime, Wake Time | `time` | When the schedule acts: at Bedtime the device starts `Bedtime Sound`, sets the light to a dim pink and turns the clock display off; at Wake Time it turns the clock display on, stops the sound and turns the light off. Kept across reboots. |
| Bedtime Sound | `select` | The stock sound the schedule starts at Bedtime. |
| Firmware | `update` | Release image only: the latest GitHub release, with release notes and an Install button ([Updates](#updates)). Removed from builds with compiled-in credentials. |
| WiFi Signal, Uptime, Heap Free, PSRAM Free, Loop Time, Reset Reason | `sensor` | Health. |
| LED Power Enable, Amp Enable | `switch` (config) | Low-level power enables. Managed by the firmware; leave them alone. |
| Restart | `button` | Reboots the device. |

## Quick start

The full procedure, with wiring table, commands and troubleshooting, is in **[docs/flashing.md](docs/flashing.md)**.
Read it completely before you pick up the soldering iron.

**Prerequisites**

- A Hatch Rest 2nd gen with its microSD card and its own 5 V power supply.
- A 3.3 V USB-UART adapter, a soldering iron, four thin wires.
- A computer with `esptool` 5.x. To install from the browser, Chrome or Edge. To build your own firmware,
  ESPHome 2026.7.4 as well: other ESPHome versions are untested, and the patched `speaker` component is a copy of
  that release.

**Two ways to install.** The release image (A) is ready-made and has no Wi-Fi password, API key or OTA password
inside; you flash it from the browser and set Wi-Fi afterwards. Building your own (B) compiles your credentials in
and is the path for people who want an encrypted API and an OTA password from the first boot. Steps 1 to 3 are the
same for both, and the backup in step 3 is never skipped.

**Steps**

1. **Configure** (path B only). Copy `secrets.yaml.example` to `secrets.yaml` and fill it in. Set the `timezone`
   substitution (IANA name) in `hatch-rest.yaml` or your copy of it; `unhatched.yaml` itself is not edited for one unit.
2. **Wire.** Solder GND, TXD0, RXD0 and IO0 to the module.
   Power the device from its own supply and hold IO0 low while applying power to enter download mode.
3. **Backup and eFuse gate.** Run `VERIFY=1 scripts/backup-and-gate.sh /dev/ttyUSB0`. It checks the eFuses
   and stops if flash encryption or secure boot is enabled, then reads the whole 16 MB flash twice and
   compares the reads. Copy the backup off the computer before going on.
4. **A: install from the browser.** With the device still in download mode and the UART adapter plugged in, open
   <https://auntiepickle.github.io/unhatched/> in Chrome or Edge, click Install and pick the adapter's serial port.
   The page erases the flash and writes the release image (`unhatched.factory.yaml`, built and published by CI with
   each GitHub release). Then release IO0, power-cycle, join the Hatch's own network (`hatch-rest-` and six letters or
   numbers) from a phone and enter your Wi-Fi on the page that opens. The device comes up as `hatch-rest-` followed by the last six digits of its MAC
   address and Home Assistant discovers it.
   The release image has no API encryption key and no OTA password until you set a key from Home Assistant
   (next step), so install it on a home network you trust. Then skip to step 6.
5. **B: build your own.** Compile `hatch-rest-minimal.yaml` (boot, Wi-Fi, light only), erase the flash and write
   the factory image at offset 0:
   ```sh
   esphome compile hatch-rest-minimal.yaml
   esptool --port /dev/ttyUSB0 erase-flash
   esptool --port /dev/ttyUSB0 write-flash 0x0 .esphome/build/nursery-hatch/build/firmware.factory.bin
   ```
   Release IO0, power-cycle, wait for the device to join Wi-Fi, then send the full configuration over the air:
   ```sh
   esphome run hatch-rest.yaml --device <device-ip>     # or your copy of it (see Repository layout)
   ```
6. **Add to Home Assistant.** The ESPHome integration discovers the device. Path B: enter the
   `api_encryption_key` from your `secrets.yaml` when asked. Path A: the device is added without a key; set an API
   encryption key from the device's ESPHome settings in Home Assistant afterwards (ESPHome lets a key be set at
   runtime), and the device keeps it in flash across updates, as it does the Wi-Fi settings.
7. **Optional: the Unhatched integration (preview).** On Home Assistant 2026.11 or newer open Settings > Marketplace,
   choose *Add from link* and paste `https://github.com/auntiepickle/unhatched`; on 2026.10 or older add the same
   link in HACS as a custom repository (type Integration). Install **Unhatched**, or copy
   `custom_components/hatch_rest/` into your Home Assistant's `custom_components/`. Restart, then add **Unhatched**
   under Settings > Devices & services and pick the Hatch. It needs firmware 0.1.0 or newer (rc23 or newer during
   the preview). On its own it gives a Playback sensor, the `hatch_rest.stop` action and Hatch Studio's Now view in
   the sidebar; the Library, Scenes and Modes tabs need the Home Assistant packages in `homeassistant/`.

## Using it

- **Sounds from the card.** Pick a track in `Sound`; it loops until you select `Off`. The card must contain
  the stock `Rest_Sounds/WAV/` folder (and `Sleep_Sounds/` for the other sleep sounds). If the card or the file is
  missing, the select falls back to `Off`. After a power cut or a reboot the sound that was looping starts again by
  itself, with its fade-in. A skip gesture moves through the twelve Rest sounds, or through the other sleep sounds
  when one of those is playing.
- **The rest of the stock card.** `Card Play` plays any file in the card's stock folders once, for example
  `RestMini_Sounds/FiveLittleMonkeys_20210218.mp3` (songs, lullabies, kids' stories and breathing exercises) or a
  `Restore_Sounds/` meditation or audiobook. With the Home Assistant packages they are story collections ("Hatch Kids:
  ...", "Hatch Restore: ...").
- **Streaming.** Play media or TTS to the `Speaker` media player from Home Assistant. Starting a stream
  switches the card sound off; selecting a card sound stops the stream.
- **Preparing music.** The small speaker distorts on bass and full-scale peaks. `scripts/prep-audio.sh`
  produces what was confirmed to sound right: 48 kHz, 16-bit, mono FLAC, high-pass at 150 Hz, peaks around
  -5 dB. Never feed the device 44.1 kHz audio directly ([Known issues](#known-issues)).
- **Buttons and touch.** Volume buttons change the speaker volume. Brightness buttons dim the light in 10 %
  steps. The nightlight button toggles warm white at 30 % brightness, and a tap on the ring toggles the light. Those
  two, double tap, triple tap, hold and the "two arrows" button can be given something else to do:
  [docs/gestures.md](docs/gestures.md).
- **Clock.** 12-hour time; shows `----` until the time is synchronised. Use the
  `Clock Display` switch to blank it at night.

More: [docs/home-assistant.md](docs/home-assistant.md).

## Without Home Assistant

The device does not need Home Assistant to be useful.

- **No network at all.** The buttons, the touch gestures, the card sounds and the clock (once it has had the time
  from the network at least once since power-up) work on the device itself.
- **The Hatch's own page.** Open `http://hatch-rest-1a2b3c.local`, with your Hatch's name, on your home network: the lamp,
  sounds, volume, scenes, clock, bedtime and updates. For scripts there is a REST API behind it; it addresses entities by their
  display name, URL-encoded, for example `GET http://<device-ip>/select/Sound` to read the sound and
  `POST http://<device-ip>/select/Sound/set?option=Water` to pick one (`GET /text_sensor/Now%20Playing`,
  `POST /text/Card%20Play/set?value=sfx/toot_flutter.wav` follow the same form). When `web_server: auth:` is set,
  the page asks for a user name and a password: `hatch-rest.yaml` takes them from `web_username` and `web_password`
  in `secrets.yaml`. The release image has no password on the page, so use it on a home network you trust.
- **Spotify, on the device itself (alpha).** The Hatch is a Spotify Connect speaker: open Spotify on a phone or
  computer on the same network, open the device list and pick the Hatch (it carries the device's name; set
  `spotify_name` in your config for another). It needs a Premium account, like every Connect speaker; no server
  and no Home Assistant. The app's volume and the Hatch's `Volume` follow each other. Whatever starts last has the
  speaker: Spotify stops the sound loop, and picking a sound pauses Spotify. More in
  [docs/spotify.md](docs/spotify.md).
- **An on-device schedule.** The `Schedule` switch, a `Bedtime` time, a `Wake Time` time and a `Bedtime Sound`
  select (one of the stock sounds). At Bedtime the device starts the chosen sound, sets the light to a dim pink and
  turns the clock display off; at Wake Time it turns the clock display on, stops the sound and turns the light off.
  The settings are kept across reboots and can be changed from the web page or from Home Assistant. The schedule
  needs the time, so the device must have reached an NTP server since it was powered up.

What still needs Home Assistant (or any other ESPHome API client): picking stories and songs from the card library
by name (the web page plays one file by path), the Playtime show, starting Spotify from a routine (from the app
it needs nothing, see above), and routines beyond the two schedule times.

## Updates

While any update installs, the light breathes blue and the clock shows a spinner and the percentage, then `donE`
(or `Err`, after which the light goes back to what it was). After the reboot, in the daytime, a short chime plays.

- **Release image** (installed from the browser): the `Firmware` update entity reads
  `https://github.com/auntiepickle/unhatched/releases/latest/download/unhatched.manifest.json` once a day. When a
  newer release exists, Home Assistant shows "Update available" with the release notes and an Install button, which
  downloads the release image and flashes it over the air (ESPHome's `http_request` OTA). Wi-Fi and the API key
  survive the update. The first release can only read the manifest and compare versions; installing from one release
  to the next is first possible with the second release.
- **Your own build** (`hatch-rest.yaml` or a copy): the update entity is removed (`update: !remove`), because the
  release image would not carry your credentials. Update by checking out the new tag and running
  `esphome run hatch-rest.yaml --device <device-ip>`, as ESPHome users do. ESPHome Builder in Home Assistant can
  also adopt the device (`dashboard_import`) and rebuild it from there; it must run ESPHome 2026.7.4.
- Flash by day, and never while audio plays. If an update fails, see [Recovery and rollback](#recovery-and-rollback).

## Known issues

- **44.1 kHz audio plays at exactly half speed.** 32 kHz and 48 kHz are correct. Streams that go through
  Home Assistant are converted to 48 kHz and are fine; a 44.1 kHz file played from a direct URL is not.
  The cause is unknown.
- **Do not enable `use_apll`** on the speaker. It did not fix the 44.1 kHz problem and made all audio scratchy.
- **Needs a patched copy of ESPHome's `speaker` component** ([components/speaker](components/speaker/README.md)).
  Without it the card loop is switched off after any stream has played. The patch is only tested on
  ESPHome 2026.7.4 and has to be re-applied when upgrading.
- **Tested on a single unit** in one nursery. No second device, no long-term data yet.
- **Rest+ 2nd gen is untested.**
- **`Sound = Off` does not stop a stream**; it only stops the card loop.
- **Turning the light on from off drops the effect.** Set the effect after the light is on (the Home Assistant
  script `hatch_set_effect` does this).
- **Small clicks** on some audio transitions, and an occasional glitch at the start of a card song while the
  light and the display change at the same moment.
- **After a Wi-Fi stall a stream reconnects** and keeps playing as far as the logs show; whether it is always
  audible afterwards is not yet confirmed. The Home Assistant story routines stop a stream that runs well past
  its length.
- **A short network drop ends a stream:** if the Hatch drops off Wi-Fi for a moment, a story stops and the sound
  loop comes back (#60).
- **A stream start can pause the clock, buttons and light** for a fraction of a second (up to about half a second
  in testing) while the Hatch fills its 6-second buffer; the sound is not affected (#56).
- **Spotify on the device (alpha):** new in this version and tested on one unit only; see
  [docs/spotify.md](docs/spotify.md) for what to expect and what to report.
- **Spotify through the bridge:** a toot during a Spotify story does nothing, and direct mode (no Home Assistant) is untested on
  the device. A story can still end early when the receiver's connection to Spotify dies while it plays; the
  bridge restarts the receiver between plays and reports a fault in its `/status`, but resuming the story is up to
  your automation ([runtime/spotify](runtime/spotify/README.md), #57).
- **A `Card Ack` for an item that another `Card Play` or `STOP` replaced could be lost** to the API's 100 ms state
  batch (#42). The fix is in 0.1.0; the release test checks it (rows C1 and C2).
- The clock is 12-hour only, has a fixed brightness, and the time zone is set in the YAML. The 7-segment
  display cannot draw K, M, W or X, so some scrolled names read oddly.
- The heartbeat sound is barely audible at night volumes.
- The status indicator LEDs, the accelerometer and Bluetooth are not used.

## Roadmap

- **Planned for 0.2:** the port to ESPHome 2026.10, and with it Improv Serial, so the install page can set Wi-Fi over
  the wires instead of the hotspot. 0.1.0 is built with ESPHome 2026.7.4.
- A story and song picker on the device itself, so the card library can be browsed by name without Home Assistant.
- The Home Assistant integration, distributed through HACS, takes over the YAML packages and the show
  container step by step.
- On-device routines (Settle, Nightlight, Sunrise, Off fade, Lantern), triggered from Home Assistant but
  running on the device on their own.
- Bluetooth (BLE proxy / room presence sensor): `hatch-rest-ble.yaml` compiles; needs a soak.
- Fix 44.1 kHz playback.
- Status indicator LEDs.
- Replace the speaker patch with a mixer-based design, or drop it once upstream has the fix.

## Recovery and rollback

- **Bad update:** if the device no longer joins Wi-Fi it opens its own network (`hatch-rest-` and six letters or
  numbers; [the first start](docs/first-start.md)). It does that once each time it starts, so unplug it and plug it in again if the network is not there after two minutes. If
  it does not boot at all, re-attach the UART wires and flash again as in the first flash.
- **Back to stock:** write your backup to offset 0. This should restore the stock firmware and the cloud identity (the
  maintainer has not performed a rollback on the reference unit; the backup is a byte-for-byte copy of the flash)
  exactly as they were.
  ```sh
  esptool --port /dev/ttyUSB0 write-flash 0 backups/stock-flash-16MB-<date>.bin
  ```
  Always restore the full 16 MB image, never a single partition. See [docs/flashing.md](docs/flashing.md#rollback-to-stock).

## Repository layout

| Path | Content |
|---|---|
| `unhatched.yaml` | The device package: the full firmware without credentials. Include it from your own config |
| `unhatched.factory.yaml` | The release image: the device package with no credentials, a MAC-suffixed name and the update entity. CI builds it and attaches it to each GitHub release; the install page flashes it |
| `hatch-rest.yaml` | The maintainer's unit: the device package plus name and secrets; copy it for yours |
| `hatch-rest-minimal.yaml` | Boot + Wi-Fi + light only, used for the first serial flash |
| `hatch-rest-ble.yaml` | Experimental: the full config plus a passive Bluetooth proxy |
| `homeassistant/` | Scrubbed export of the Home Assistant configuration (packages, scripts, dashboard views) |
| `components/hatch_rest/` | Board support loaded by the full config: microSD WAV loop player (`hatch_sd.h`), card library sync and play-once (`hatch_card.h`), display overlays (`hatch_osd.h`), clock art (`display_art.h`) |
| `components/speaker/` | Patched copy of ESPHome's `speaker` component (GPLv3) |
| `secrets.yaml.example` | Template for your `secrets.yaml` |
| `custom_components/hatch_rest/`, `hacs.json` | The Unhatched Home Assistant integration (preview): device picker, Playback sensor, `stop` service, and Hatch Studio served from `www/` |
| `portal/` | Hatch Studio documentation ([README](portal/README.md)); the panel file lives in the integration's `www/` |
| `tests/`, `pytest.ini` | Integration tests (Home Assistant's custom-integration test harness) |
| `.github/workflows/ci.yml` | CI: configuration validation, Python and shell checks, tests, firmware build, hassfest, HACS; on a release, the release image, its manifest and the install page |
| `runtime/` | Container that runs the Playtime show next to Home Assistant |
| `scripts/` | Backup and eFuse gate, audio preparation, API helper, SD-card tools; the Playtime show (`hatch-show.py`), content build (`show/`) and room-light conductor (`conductor/`) |
| `docs/` | [flashing](docs/flashing.md), [Home Assistant](docs/home-assistant.md), [development](docs/development.md) |
| `CHANGELOG.md`, `CONTRIBUTING.md` | Release notes, contribution guide |

`backups/`, `firmware/`, `extracted/`, `analysis/`, `logs/` and `secrets.yaml` are local only and ignored by git.

## Credits

- [ESPHome](https://esphome.io) and its contributors: the firmware framework, and the `speaker` component
  vendored under `components/speaker/`.
- [Espressif](https://www.espressif.com) for ESP-IDF and esptool.
- "Hatch" and "Hatch Rest" are trademarks of Hatch Baby, Inc. and are used here only to identify the hardware. This
  project is not affiliated with or endorsed by Hatch.

## Licence

[GPL-3.0-or-later](LICENSE). The vendored ESPHome code in `components/speaker/` is GPLv3 (C++) / MIT (Python)
and keeps its own copyright; see [components/speaker/README.md](components/speaker/README.md).
