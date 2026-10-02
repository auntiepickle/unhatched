# ESPHome for the Hatch Rest (2nd gen)

Local-only firmware for the **Hatch Rest 2nd gen** night light / sound machine (model HBREST2, ESP32-WROVER-E).
It replaces the stock cloud firmware with [ESPHome](https://esphome.io), so the light, the clock, the buttons,
the touch ring and the speaker become ordinary Home Assistant entities, and the sounds that ship on the
device's own microSD card keep playing with no cloud and no Wi-Fi.

![status: alpha](https://img.shields.io/badge/status-alpha-orange)
![version: 0.1.0-alpha.1](https://img.shields.io/badge/version-0.1.0--alpha.1-blue)
![ESPHome 2026.7.4](https://img.shields.io/badge/ESPHome-2026.7.4-lightgrey)
![framework: esp-idf](https://img.shields.io/badge/framework-esp--idf-lightgrey)

**Status: alpha.** Every subsystem works on one unit that is in nightly use. Nothing has been tested on a
second unit. See [Known issues](#known-issues).

> [!WARNING]
> - This project is **not affiliated with, endorsed by or supported by Hatch**.
> - You have to **open the device and solder four wires** to the ESP32 module. That voids the warranty and
>   can permanently break the device.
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
- **Streaming**: the speaker is a Home Assistant media player for music, lullabies and TTS.
- **Physical controls work on the device itself**: volume up/down, brightness up/down, nightlight button,
  touch ring. Each is also exposed to Home Assistant.
- **OTA updates**, encrypted native API, fallback access point.

## Hardware

Hatch Rest 2nd gen, main board "RIoT Main V1.5". Details and evidence: [docs/hardware.md](docs/hardware.md).

| Part | Details |
|---|---|
| MCU | ESP32-WROVER-E (ESP32-D0WD-V3), 16 MB flash, 8 MB PSRAM |
| Light | 8 RGB + 12 warm-white LEDs on four PWM channels: R GPIO5, G GPIO18, B GPIO19, W GPIO4 |
| I/O expander | AW9110B, I2C address 0x58 (SDA GPIO0, SCL GPIO22): LED power, SD power, amp enable, touch enable, five buttons |
| Buttons | Five through the expander, plus the connect button on GPIO36 |
| Touch ring | SGL8022K touch controller, output on GPIO33 |
| Clock | TM1652 display driver, UART TX GPIO27, 19200 baud 8O1 |
| Audio | I2S (BCLK GPIO26, WS GPIO25, DOUT GPIO21, MSB format) into an NS4188 class-D amplifier |
| microSD | SDMMC 1-bit: CLK GPIO14, CMD GPIO15, D0 GPIO2 |
| Not used yet | DA213 accelerometer (I2C 0x27), two status indicator LEDs (GPIO13 / GPIO32 / GPIO23) |

The Rest+ 2nd gen appears to use the same main board, but it is **untested** and its battery hardware is
not supported.

## Home Assistant entities

Names as defined in [`hatch-rest.yaml`](hatch-rest.yaml). More detail and example automations:
[docs/home-assistant.md](docs/home-assistant.md).

| Entity | Type | What it does |
|---|---|---|
| Light | `light` | RGBW light. Colour and white are separate modes (`color_interlock`). |
| Speaker | `media_player` | Plays streams from Home Assistant (media and TTS); volume is shared with the card sounds. |
| Sound | `select` | Loops a track from the microSD card: Off, Water, White Noise, Ocean, Rain, Wind, Crickets, Heartbeat, Dryer, Birds, Brahms, Twinkle, Rock-a-bye. |
| SD Sound Playing | `binary_sensor` | On while a card track is looping (the media player stays idle then). |
| Clock Display | `switch` | Off blanks the clock. The state survives reboots. |
| Volume Up Button, Volume Down Button | `binary_sensor` | Physical buttons; also change the speaker volume on the device. |
| Brightness Up Button, Brightness Down Button | `binary_sensor` | Physical buttons; also dim the light on the device. |
| Nightlight Button | `binary_sensor` | Physical button; toggles a dim warm-white light on the device. |
| Touch Ring | `binary_sensor` | Touch ring on top; toggles the light on the device. |
| Connect Button | `binary_sensor` | The "two arrows" button. No built-in action; free for automations. |
| LED Power Enable, Amp Enable | `switch` (config) | Low-level power enables. Managed by the firmware; leave them alone. |
| Restart | `button` | Reboots the device. |

## Quick start

The full procedure, with wiring table, commands and troubleshooting, is in **[docs/flashing.md](docs/flashing.md)**.
Read it completely before you pick up the soldering iron.

**Prerequisites**

- A Hatch Rest 2nd gen with its microSD card and its own 5 V power supply.
- A 3.3 V USB-UART adapter, a soldering iron, four thin wires.
- A computer with `esptool` 5.x and ESPHome 2026.7.4. Other ESPHome versions are untested, and the patched
  `speaker` component is a copy of that release.

**Steps**

1. **Configure.** Copy `secrets.yaml.example` to `secrets.yaml` and fill it in. Set your time zone in the
   `time:` section of `hatch-rest.yaml`.
2. **Wire.** Solder GND, TXD0, RXD0 and IO0 to the module ([solder map](docs/wrover-solder-map.html)).
   Power the device from its own supply and hold IO0 low while applying power to enter download mode.
3. **Backup and eFuse gate.** Run `VERIFY=1 scripts/backup-and-gate.sh /dev/ttyUSB0`. It checks the eFuses
   and stops if flash encryption or secure boot is enabled, then reads the whole 16 MB flash twice and
   compares the reads. Copy the backup off the computer before going on.
4. **First flash.** Compile `hatch-rest-minimal.yaml` (boot, Wi-Fi, light only), erase the flash and write
   the factory image at offset 0:
   ```sh
   esphome compile hatch-rest-minimal.yaml
   esptool --port /dev/ttyUSB0 erase-flash
   esptool --port /dev/ttyUSB0 write-flash 0x0 .esphome/build/nursery-hatch/build/firmware.factory.bin
   ```
5. **Full config over the air.** Release IO0, power-cycle, wait for the device to join Wi-Fi, then:
   ```sh
   esphome run hatch-rest.yaml --device <device-ip>
   ```
6. **Add to Home Assistant.** The ESPHome integration discovers the device; enter the
   `api_encryption_key` from your `secrets.yaml` when asked.

## Using it

- **Sounds from the card.** Pick a track in `Sound`; it loops until you select `Off`. The card must contain
  the stock `Rest_Sounds/WAV/` folder. If the card or the file is missing, the select falls back to `Off`.
  The selection is not restored after a reboot.
- **Streaming.** Play media or TTS to the `Speaker` media player from Home Assistant. Starting a stream
  switches the card sound off; selecting a card sound stops the stream.
- **Preparing music.** The small speaker distorts on bass and full-scale peaks. `scripts/prep-audio.sh`
  produces what was confirmed to sound right: 48 kHz, 16-bit, mono FLAC, high-pass at 150 Hz, peaks around
  -5 dB. Never feed the device 44.1 kHz audio directly ([Known issues](#known-issues)).
- **Buttons and touch.** Volume buttons change the speaker volume. Brightness buttons dim the light in 10 %
  steps. The nightlight button toggles warm white at 30 % brightness. Touching the ring toggles the light.
- **Clock.** 12-hour time; shows `----` until the time is synchronised. Use the
  `Clock Display` switch to blank it at night.

More: [docs/audio.md](docs/audio.md), [docs/home-assistant.md](docs/home-assistant.md).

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
- The clock is 12-hour only, has a fixed brightness, and the time zone is set in the YAML.
- The status indicator LEDs, the accelerometer and Bluetooth are not used.

## Roadmap

- On-device light effects and routines (Settle, Nightlight, Sunrise, Off fade, Lantern), triggered from
  Home Assistant but running on the device on their own.
- Bluetooth (BLE proxy / room presence sensor): under evaluation.
- Fix 44.1 kHz playback.
- Option to restore the last sound after a power loss.
- Status indicator LEDs.
- Touch-ring hold gesture.

## Recovery and rollback

- **Bad update:** if the device no longer joins Wi-Fi it opens the `Hatch-Rest Fallback` access point. If
  it does not boot at all, re-attach the UART wires and flash again as in the first flash.
- **Back to stock:** write your backup to offset 0. This restores the stock firmware and the cloud identity
  exactly as they were.
  ```sh
  esptool --port /dev/ttyUSB0 write-flash 0 backups/stock-flash-16MB-<date>.bin
  ```
  Always restore the full 16 MB image, never a single partition. See [docs/flashing.md](docs/flashing.md#rollback-to-stock).

## Repository layout

| Path | Content |
|---|---|
| `hatch-rest.yaml` | The full ESPHome configuration |
| `hatch-rest-minimal.yaml` | Boot + Wi-Fi + light only, used for the first serial flash |
| `hatch_sd.h` | microSD mount and WAV loop player, included by the full config |
| `components/speaker/` | Patched copy of ESPHome's `speaker` component (GPLv3) |
| `secrets.yaml.example` | Template for your `secrets.yaml` |
| `scripts/` | Backup and eFuse gate, audio preparation, API test helper, SD-card tools |
| `docs/` | [Hardware](docs/hardware.md), [flashing](docs/flashing.md), [audio](docs/audio.md), [Home Assistant](docs/home-assistant.md), [development](docs/development.md), [journal](docs/journal.md) |
| `notes/` | Reverse-engineering working notes ([index](notes/README.md)) |
| `dumps/` | Non-secret listings and checksums from the original unit |
| `CHANGELOG.md`, `CONTRIBUTING.md`, `HANDOFF.md` | Release notes, contribution guide, maintainer notes |

`backups/`, `firmware/`, `extracted/`, `analysis/`, `logs/` and `secrets.yaml` are local only and ignored by git.

## Credits

- [ESPHome](https://esphome.io) and its contributors: the firmware framework, and the `speaker` component
  vendored under `components/speaker/`.
- [Espressif](https://www.espressif.com) for ESP-IDF and esptool.
- "Hatch" and "Rest" are trademarks of their owner and are used here only to identify the hardware.

## Licence

Licence: to be decided. The vendored ESPHome code in `components/speaker/` is GPLv3 (C++) / MIT (Python)
and stays under those terms; see [components/speaker/README.md](components/speaker/README.md).
