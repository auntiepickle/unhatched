# Maintainer notes

Short orientation for whoever picks this project up next. User-facing documentation is in
[README.md](README.md) and [docs/](docs/); the history is in [docs/journal.md](docs/journal.md).

## Current state

- One Hatch Rest 2nd gen (HBREST2, ESP32-WROVER-E, 16 MB flash, 8 MB PSRAM) runs ESPHome 2026.7.4
  (`hatch-rest.yaml`), is reassembled, in use in a nursery and adopted by Home Assistant.
- Working and confirmed on hardware: RGBW light, TM1652 clock with `Clock Display` switch, five expander
  buttons plus the connect button, touch ring, I2S audio, looped card playback (`Sound` select), streaming
  through the speaker media player, OTA.
- The unit runs from a cloned microSD card. The original card is kept aside as the golden master.
- The stock firmware exists only as the 16 MB backup (verified by two identical reads; a second copy is
  stored off the build machine). Rollback = write that image to offset 0. A rollback has not been tried.
- Release being prepared: `v0.1.0-alpha.1`. Last bring-up tag: `known-good-clock`.
- The UART wires have been removed. Updates go over the air.

## Known issues

- 44.1 kHz audio plays at exactly half speed; 32 kHz and 48 kHz are correct. Cause unknown.
- `use_apll: true` does not fix that and makes audio scratchy. Do not use it.
- The card loop depends on the patched `speaker` component in `components/` (`HATCH PATCH`); it is only
  tested on ESPHome 2026.7.4.
- Only Water and White Noise have a recorded listening test from the card. Heartbeat (8 kHz) and Birds
  (16 kHz) use sample rates that have no recorded timing test.
- One unit, short test period. Rest+ 2nd gen untested.

## Open items

- On-device light effects and routines (Settle, Nightlight, Sunrise, Off fade, Lantern), started from Home
  Assistant, running on the device.
- Bluetooth (BLE proxy / room sensor): evaluate.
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
