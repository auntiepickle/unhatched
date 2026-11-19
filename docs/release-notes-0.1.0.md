# Unhatched 0.1.0

First public release. Local-only ESPHome firmware for the Hatch Rest 2nd gen nursery sound machine, plus a
preview of a Home Assistant integration. The device keeps playing the sounds on its own microSD card with no
cloud and no Wi-Fi, and everything else becomes ordinary Home Assistant entities.

## Who it is for

Owners of a Hatch Rest 2nd gen (model HBREST2) who are comfortable opening the device and soldering four wires.
The firmware installs from the browser, or you build it yourself from the command line; Home Assistant is where
most of it is automated, but the device also works on its own. This is an early release:
everything in it has run on exactly one unit, in nightly use since 2026-10-01. The Rest+ 2nd gen appears to
use the same main board but is untested, and its battery hardware is not supported.

## What it does

- **Sounds from the card.** The stock tracks (Water, White Noise, Ocean, Rain, Wind, Crickets, Heartbeat,
  Dryer, Birds, Brahms, Twinkle, Rock-a-bye) loop gaplessly from the microSD card, chosen with a `Sound`
  select. Works with Wi-Fi and Home Assistant down, and after a power cut the sound that was looping comes back
  by itself.
- **A library on the card.** `Card Sync` copies your own songs, stories and clips from Home Assistant into
  `/Playtime/` on the card; `Card Play` plays one file, and `Card Ack` and `Now Playing` report what the
  device is doing, from the device itself. The firmware writes only inside `/Playtime/`.
- **Streaming.** The speaker is a Home Assistant media player for music, lullabies and text to speech. Home
  Assistant sends streams as Opus (about a sixth of FLAC's data), and the device buffers a few seconds before it
  starts and pauses to refill rather than stutter, so a weak nursery Wi-Fi link still plays through.
- **Light.** The RGBW light is one Home Assistant light, limited to the stock LED duty ceilings, with two
  effects that follow the sound (`Audio Reactive`, `Beat`) and hold still at night.
- **Clock and display.** The 4-digit display shows the time, can be blanked for the night, and can show
  animations, a scrolling ticker, short text and a talking face. Every change shows briefly as an overlay.
- **The device's own controls.** Volume, brightness and nightlight buttons, the connect button and the touch
  ring work on the device and are exposed to Home Assistant, including tap, double tap, triple tap and hold
  gestures.
- **Home Assistant integration (preview).** `custom_components/hatch_rest/` picks the ESPHome device in a
  config flow, adds a Playback sensor and a `hatch_rest.stop` action, and serves Hatch Studio, a panel for
  the device, from the sidebar. Later releases move more of the behaviour into it.
- **Optional, around the device.** The Playtime show, a container that runs a daytime programme of songs,
  jokes and stories from the card ([runtime/](../runtime/README.md)); a Spotify Connect receiver and bridge
  that lets a phone play to the Hatch ([runtime/spotify/](../runtime/spotify/README.md)); and a scrubbed export
  of one household's Home Assistant configuration ([homeassistant/](../homeassistant/README.md)).
- **Install from the browser.** A ready-made release image with no credentials inside, flashed from Chrome or
  Edge at <https://auntiepickle.github.io/unhatched/> over the same four soldered wires. The device then takes
  its Wi-Fi through the `Hatch-Rest Fallback` hotspot's captive portal, and Home Assistant discovers it as
  `hatch-rest-` plus the last six digits of its MAC address. Or build your own with your credentials compiled in.
- **Updates from the device.** On the release image, a `Firmware` update entity checks the latest GitHub release
  once a day; Home Assistant shows the release notes and an Install button that flashes it over the air. During
  any update the light breathes blue and the clock shows a spinner and the percentage; a short chime follows by day.
- **Works without Home Assistant.** The device's own web page at `http://<device-ip>/` has every control, and an
  on-device schedule (`Schedule`, `Bedtime`, `Wake Time`, `Bedtime Sound`) starts the sound, dims the light and
  blanks the clock at bedtime, then reverses it at wake time, with no network involved.
- OTA updates, native API (encrypted when a key is set), fallback access point.

The full list of changes is in [CHANGELOG.md](../CHANGELOG.md).

## What you need

- A Hatch Rest 2nd gen with its microSD card and its own 5 V power supply.
- A 3.3 V USB-UART adapter, a soldering iron and four thin wires. You have to open the device and solder
  GND, TXD0, RXD0 and IO0 to the ESP32 module. There is no other way in.
- **A full, verified flash backup before anything is written.** Flashing erases the stock firmware and the
  device's cloud identity (its certificate and key). Hatch does not distribute its firmware, so the 16 MB
  backup you take is the only way back to stock. `scripts/backup-and-gate.sh` reads the flash twice,
  compares the reads, and refuses to continue if flash encryption or secure boot is enabled. Keep two copies.
  The backup holds your Wi-Fi password and the device's private key: never share it.
- A computer with `esptool` 5.x, and Chrome or Edge to install the release image from the browser. To build your
  own firmware instead, **ESPHome 2026.7.4 exactly.** The firmware uses a patched copy of that release's `speaker`
  component; other versions are untested and will not build. Do not update the device from an ESPHome builder that
  runs another version.
- Home Assistant 2026.3.0 or newer with the ESPHome integration, for the entities, the update entity and the
  integration preview. The device also works without it (its own web page and schedule), with the limits below.

The release image has no Wi-Fi password, API key or OTA password inside. Wi-Fi is entered after the install
and kept in flash; an API encryption key can be set from Home Assistant after the device is adopted, and is kept
too. Until then the API is unencrypted and there is no OTA password, as with every ready-made ESPHome image, and
the device's web page has no password. Install it on a home network you trust, or build your own copy from
`hatch-rest.yaml` with the credentials compiled in.

## What is not in this release

- The Rest+ 2nd gen is untested; its battery hardware is not supported.
- The port to ESPHome 2026.10. 0.1.0 is pinned to 2026.7.4; the port comes later, and with it Improv Serial (Wi-Fi
  set from the install page over the wires). On 0.1.0 the release image takes Wi-Fi only through the hotspot.
- A story and song picker on the device itself. The web page plays one card file by its path; choosing from the
  library by name, the Playtime show, Spotify start and stop, and routines beyond the two schedule times need
  Home Assistant (or another ESPHome API client).

Not supported: Bluetooth (the `hatch-rest-ble.yaml` variant compiles but is experimental), the status indicator
LEDs and the accelerometer.

## Known issues

Numbers refer to [docs/ISSUES.md](ISSUES.md).

- Tested on a single unit (HBREST2) in one nursery. No second device, no long-term data beyond that unit.
- When a stream starts, the clock, buttons and light can pause for a fraction of a second (up to about half a second in testing) while the Hatch fills its 6-second buffer; the sound is not affected (#56).
- Testers on 0.1.0-rc.6: turn the light off before updating from it. An update from rc.6 can stop partway with the light dimly lit; it fails safe and rc.6 keeps running (#54, fixed in 0.1.0). Earlier builds had no update feedback and are not affected.
- Needs the patched `speaker` component, so only ESPHome 2026.7.4 builds it (#5).
- 44.1 kHz audio plays at half speed; 32 kHz and 48 kHz are correct. Prepare audio at 48 kHz with
  `scripts/prep-audio.sh` (#4).
- After a Wi-Fi stall a stream reconnects and keeps reading as far as the logs show; whether it is always
  audible afterwards is not confirmed (#38).
- `Sound = Off` does not stop a stream; it only stops the card loop (#10).
- Turning the light on from off drops the effect; set the effect after the light is on (#17).
- Small clicks and pops on some audio transitions (#11); an occasional glitch at the start of a card song
  when the light and the display change at the same moment (#33).
- The Beat effect does not follow every song well (#18).
- The 7-segment display cannot draw K, M, W or X, so some scrolled names read oddly (#34).
- The heartbeat sound is barely audible at night volumes (#9).
- Loop Time is about 20 ms idle and 50 ms or more while streaming (#8).
- No sound-level calibration at the pillow has been done (#3). See the safety notes.
- Spotify: a toot during a Spotify story does nothing (#40); direct mode without Home Assistant has only been
  tested against a simulated device (#41).
- Spotify: a story can still end early when the receiver's connection to Spotify dies while it plays. The bridge
  restarts the receiver when that happens between plays and reports it (`spirc_fault_s`, `position` in its
  `/status`); the automation that resumes a story is in the maintainer's Home Assistant, not in this release (#57).
- A short network drop ends a stream: a story stops and the sound loop comes back (#60).
- `Custom` display animations generated with a local language model are hit and miss (#6).
- The clock is 12-hour only, has a fixed brightness, and the time zone is set in the YAML.
- After a power cut the loop sound, the light and `Clock Display` come back; a stream, story or song does not.

## Safety notes

This is a child's device. Read these before you rely on it at bedtime.

- **Volume.** The firmware does not limit the speaker beyond what the hardware allows, and no sound-level
  calibration at the pillow has been done. Start low and set the volume by ear at the cot, not from across the
  room. Every automation that starts playback should set the volume first.
- **Light.** The LED duty ceilings are the stock firmware's limits (red 50 %, green 37.5 %, blue 25 %, white
  25 %) and the firmware does not raise them. Which colours you allow at night is up to you: the household
  that built this runs a no-red-at-night rule, but that is an automation choice in their Home Assistant
  configuration, not a feature of the firmware.
- **Test by day.** Try every routine while you are in the room before the first night. Keep the device's
  stock backup, and know how to restore it.
- **You are responsible for your unit.** You modify the hardware, you flash the firmware (or build and flash it),
  and you decide what runs in the nursery. The maintainer has tested this on one device only.

## Disclaimer

"Hatch" and "Hatch Rest" are trademarks of Hatch Baby, Inc. This project is not affiliated with, endorsed by
or supported by Hatch, and the names are used only to identify the device the firmware runs on.

Opening the device and flashing it voids the warranty and can permanently break it. No Hatch firmware and no
Hatch audio is distributed here; the sound loops are read from the microSD card that came in your own device.
Writing your full flash backup back to offset 0 restores the stock firmware and the device's cloud identity
exactly as they were ([docs/flashing.md](flashing.md#rollback-to-stock)).

## Licence

GPL-3.0-or-later. The vendored ESPHome code in `components/speaker/` keeps its own copyright and licence
(GPLv3 for the C++ code, MIT for the Python code); see
[components/speaker/README.md](../components/speaker/README.md).

## Install

**Firmware.** Follow the README's [Quick start](../README.md#quick-start) and read
[docs/flashing.md](flashing.md) completely before you pick up the soldering iron. Either way: solder the four
wires and run the backup and eFuse gate first. Then either open <https://auntiepickle.github.io/unhatched/> in
Chrome or Edge and install the release image over the wires, enter your Wi-Fi through the `Hatch-Rest Fallback`
hotspot, and let the ESPHome integration in Home Assistant discover the device (set an API
encryption key from Home Assistant afterwards); or, from a checkout of the `v0.1.0` tag, copy
`secrets.yaml.example` to `secrets.yaml` and fill it in, flash `hatch-rest-minimal.yaml` over the wires, send the
full configuration over the air with ESPHome 2026.7.4, and enter your API encryption key when Home Assistant asks.

**Updates.** On the release image, the `Firmware` entity in Home Assistant offers each new release with its notes
and an Install button. This first release can read the manifest and compare versions; installing from one release
to the next is first possible when the second release exists. A build from `hatch-rest.yaml` is updated by
rebuilding from the new tag with `esphome run`.

**Home Assistant integration (preview).** Either:

- Home Assistant 2026.11 or newer: Settings > Marketplace > *Add from link*, paste
  `https://github.com/auntiepickle/unhatched`, then install **Unhatched**. (The Marketplace is HACS built into Home
  Assistant from 2026.11; it needs the GitHub connection the Marketplace asks for.)
- Home Assistant 2026.10 or older: in HACS choose *Custom repositories*, add the same link with the type
  *Integration*, then install **Unhatched**.
- By hand: copy `custom_components/hatch_rest/` into your Home Assistant `custom_components/` folder and
  restart.

Then add **Unhatched** under Settings > Devices & services and pick the Hatch.

Problems and questions: open an issue at <https://github.com/auntiepickle/unhatched/issues> using the bug
report form. Remove secrets first; never post `secrets.yaml`, API keys, Wi-Fi credentials or flash dumps.
