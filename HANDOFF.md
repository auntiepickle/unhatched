# HANDOFF — read this first (cold-start for a fresh session)

_Last updated 2026-10-01 ~17:45. Stock flash backed up (2 verified copies). ESPHome FULL config is running at 192.168.1.4 with every subsystem working: RGBW light, TM1652 clock, 6 buttons, touch ring, I2S audio, and looped playback of the stock sounds from the SD card. Rollback points: git tags `known-good-controls` and `known-good-sd`; stock = `backups/stock-flash-16MB-20261001.bin`._

## Goal
De-cloud Chris's nursery **Hatch Rest 2nd gen** (model HBREST2, ESP32-WROVER-E, 16 MB flash, PSRAM) by flashing **ESPHome**, as a reproducible guide (also valid for the Rest+ 2nd gen, same main board). Secondary track (already proven): custom sounds via the microSD card.

## Where things stand
| Area | State |
|---|---|
| microSD | Original imaged (ddrescue), cloned to a new 32 GB card that runs in the Hatch. Original = golden master on the shelf. |
| Stock firmware | 7.1.641 app image downloaded (gitignored `firmware/`), fully reverse-engineered. Unsigned, hash-only OTA image. |
| Hardware map | Complete: `notes/gpio-map.md`, `notes/hardware-details.md`, `notes/audio-init.md`, `notes/ls-ledc-group.md`, `notes/tm1652-display.md`, `notes/flash-layout-nvs.md`. |
| Validation | Adversarial audit (`notes/audit.md`) + independent blind review (`notes/review-2.md`): **CLEAN**. Older notes carry "read the corrections first" banners — trust the corrections/footers and review-2 over body text. |
| ESPHome | `hatch-rest-minimal.yaml` (boot+Wi-Fi+light) and `hatch-rest.yaml` (adds I2S audio) both validate AND compile on ESPHome 2026.7.4. Node `nursery-hatch`, DHCP-reserved 192.168.1.4. |
| Tooling (laptop "cutter") | esptool 5.3.1, espefuse, esphome 2026.7.4, radare2 installed; user in `uucp` (serial OK without sudo). |
| Bench | **IN PROGRESS (2026-10-01).** UART wired and working both ways (FT232 on /dev/ttyUSB0; TXD0 pin 35, RXD0 pin 34, IO0 pin 25 = 6th pad from the bottom right). Download mode confirmed (`boot:0x0 DOWNLOAD_BOOT`). Chip: ESP32-D0WD-V3 rev 3.0, MAC 34:94:54:4f:22:28. **eFuse gate PASSED**: FLASH_CRYPT_CNT=0, ABS_DONE_0/1=False, UART_DOWNLOAD_DIS=False, RD_DIS/WR_DIS=0 (`dumps/efuse-summary.txt`). **Full 16 MB backup TAKEN and validated offline** (`backups/stock-flash-16MB-20261001.bin`; all four app images pass checksum+SHA-256; NVS carved to `backups/nvs-stock-20261001.bin`). Device firmware is now 7.1.642 (ota_0), 7.1.641 in ota_1. Second full read is byte-identical (VERIFIED). Off-laptop copy DONE and hash-verified (precious `chrisPrivate/hatch-backups/`). **2026-10-01 17:02: flash ERASED and ESPHome `hatch-rest-minimal.yaml` written (hash verified).** The device no longer holds stock firmware; rollback = write the 16 MB backup back. **First boot OK**: ESPHome 2026.7.4 running, expander (0x58) + accelerometer (0x27) found, PSRAM OK, on Wi-Fi at 192.168.1.4 as `nursery-hatch`, API 6053 + OTA 3232 open. From here updates can go over OTA (`esphome run <yaml> --device 192.168.1.4`); the UART wires are only needed for logs/recovery. **Light test PASSED** (R=5, G=18, B=19, W=4 confirmed by eye; LED enable OUT0 works). **Full config OTA'd; clock (TM1652) WORKS; all 6 buttons CONFIRMED** (brightness OUT5/OUT8, volume OUT4/OUT7, nightlight OUT6, connect GPIO36). **AUDIO WORKS** (I2S → NS4188, amp enable OUT2) and **TOUCH RING WORKS** (GPIO33). Every subsystem is confirmed on hardware. **Buttons mapped + on-device actions live** (vol up OUT4 / down OUT7, brightness up OUT5 / down OUT8, nightlight OUT6 toggle warm white, touch = light toggle, connect = HA only). **SD-card loop playback works** (`hatch_sd.h`, `select` "Sound", stock WAVs, lossless/gapless/offline). HA has adopted the node; streaming MP3s from HA is the alternative path. Remaining polish: decide bedtime source (SD select vs HA stream), optional restore-last-sound after power loss, status indicator LEDs, touch gestures (hold = off), final entity naming. Bench helper: `scripts/hatch-api.py list|light r g b w brightness|off|switch <name> on|off`. |

**Latest (2026-10-01 18:25):** device runs tag `known-good-sd2` = full config + patched `speaker` component (`components/`, "HATCH PATCH"; needed or SD loops die after the first stream) + `binary_sensor` "SD Sound Playing". 15-min Water soak from the card passed (by log/state, not by ear). Chris still to do: swap the clone card (in the laptop dock reader) into the unit and reassemble; delete `nursery-hatch-api-key.txt` from `chrisPrivate/hatch-backups/`; ~~remove the temporary ufw rule for port 8099~~ (Chris reports done 2026-10-01). Then ping HA for its select test. Open: restore-last-sound on boot (HA says off), touch hold gesture, indicator LEDs, mixer-based audio instead of the patch.

**KNOWN BUG (2026-10-01 19:00): 44.1 kHz audio plays at half speed** (32k and 48k fine; measured, see README). Until fixed, feed only 32k/48k audio (re-encode: `ffmpeg -ac 1 -ar 32000`). Media player format is now 48000 so HA streams are fine; `use_apll: true` did NOT fix direct 44.1k (still open).

**Audio recipe (confirmed by ear):** prepare music with `scripts/prep-audio.sh` (48 kHz 16-bit mono FLAC, HPF 150 Hz, ~-5 dB peak). Never 44.1 kHz, never `use_apll`. Device = tag `known-good-clock` (adds `Clock Display` switch; HA turns it off at bedtime, on at 06:00).

## NEXT STEPS (in order) — this is the work for the next session
0. (State 2026-10-01 evening: steps 2-5 below are DONE — wires on, eFuse gate passed, backup verified and stored in two places. Remaining: step 1, then step 6 with Chris's explicit go.)
1. Fill `wifi_ssid` / `wifi_password` in `secrets.yaml` (gitignored; api/ota keys already generated).
2. Decide power (assembled unit on its 5 V/1 A jack is simplest) and set the YP-05 FT232RL adapter to **3.3 V**.
3. (Visual pin diagram: `docs/wrover-solder-map.html`, also published at https://claude.ai/artifact/P4noRRFofUgivcjb7JZq4w.) Solder 4 wires to the WROVER-E module (**19 pads per long side, NO bottom row**; right side counts 38 at the top down to 20 at the bottom): **GND, TXD0 = pin 35 (4th from top right, →adapter RX), RXD0 = pin 34 (5th from top right, →adapter TX), IO0 = pin 25 (6th from the BOTTOM on the right; the bottom three pads 20-22 are NC)** (hold LOW at power-up for download mode; EN not needed).
4. `scripts/backup-and-gate.sh /dev/ttyUSB0` (use `VERIFY=1` for a second read+cmp): comms → MAC → **eFuse HARD GATE** → partition table → full 16 MB backup + sha256 → NVS dump. If the gate says STOP, stop and report.
5. Copy the backup off-laptop. Then carve + read the bootloader (`notes/flashing-procedure.md` §3.5).
6. `esphome run hatch-rest-minimal.yaml` → confirm boot, Wi-Fi at 192.168.1.4, light (test colour order at LOW brightness; expect to permute R/G/B).
7. `esphome run hatch-rest.yaml` (OTA) → audio. Before that, meter U2 (NS4188): GPIO26→pin 3, GPIO25→pin 2, GPIO21→pin 4, expander OUT2→pin 1.
8. Then iterate: buttons (AW9110B inputs), TM1652 clock (custom component, protocol fully decoded), indicators, SD.
Full detail: `notes/flashing-procedure.md` (the runbook) and README "START HERE".

## Hard rules
- **Backup before any write.** The 16 MB dump holds Wi-Fi creds + the AWS device cert/key (NVS `NVSC`: PEM/PRV/PUB, WFS/WFP) and is the only rollback to stock cloud. Rollback = write the FULL image back.
- **eFuse gate is a hard stop**: if FLASH_CRYPT_CNT ≠ 0 or ABS_DONE_0/1 = True, do not flash. (Non-zero BLK3 is benign.)
- **Don't hold the "two arrows"/connect button (GPIO36) while applying power** — it makes the bootloader boot the `factory_boot` BLE recovery app. The bootloader itself does not erase NVS (factory-reset feature not compiled in), but what the recovery app does is not analysed.
- **esptool gotcha:** after any command with `--baud 460800 --after no-reset` run `scripts/stub-baud-reset.py` or the next esptool call fails with "No serial data received".
- **LED duty ceilings are stock limits**: R 50 %, G 37.5 %, B 25 %, W 25 %. Never raise `max_power`.
- **Never commit or push**: `firmware/`, `backups/`, `analysis/`, `extracted/`, `secrets.yaml`, any `*.bin`/`*.img`. All are gitignored; audit `git ls-files` before pushing.
- The original SD card and (until backed up) the device flash are irreplaceable: read-only unless Chris decides otherwise.

## Key facts at a glance
- LEDs: LEDC 19.5 kHz 12-bit — R GPIO5, G GPIO18, B GPIO19, W GPIO4 (one RGBW group; LED rail enable = expander OUT0).
- Audio: I2S port 1, BCLK 26 / WS 25 / DOUT 21, 16-bit, MSB (`i2s_comm_fmt: stand_msb`), no MCLK → NS4188 I2S class-D amp; enable = expander OUT2 high.
- Expander: AW9110B @0x58 on I2C0 (SDA GPIO0, SCL GPIO22). OUT0 LED en, OUT1 SD power (active-high), OUT2 amp, OUT3 ID, OUT4-8 buttons (active-low; INT GPIO34), OUT9 touch enable.
- Touch ring: SGL8022K → GPIO33 (pull-down, active-high). Connect/power button: GPIO36.
- Clock: TM1652 on UART1 TX GPIO27, 19200 8O1 (frames + font in `notes/tm1652-display.md`).
- SD: SDMMC 1-bit CLK 14 / CMD 15 / D0 2. Indicators: GPIO13 (Wi-Fi), GPIO32 (lock), GPIO23 (50 % reference).
- Flash: live app in an OTA slot; `factory` = recovery image (TEST subtype); `samples` 8 MiB @0x800000.

## Open questions — bench only
~~eFuse state~~ (passed) · whether I2S really lands on U2 pins 2/3/4 (or just test audio) · ~~R/G/B colour order~~ (confirmed) · button up/down direction · what the bootloader's recovery hold erases · indicator LED colours on a scope.

## Loose ends
- ~~Off-laptop copy of the SD image~~ DONE 2026-10-01: `chrisPrivate/hatch-backups/` on precious, sha256 verified by read-back. (Do the same for the 16 MB flash backup once it exists: `gio mount smb://192.168.1.41/chrisPrivate`, copy, hash the remote file.)
- Chris gives the `api_encryption_key` from `secrets.yaml` to the HA session directly when it adopts the node.

## Working conventions
- Repo: `~/projects/hatch-rest-hack`, remote `origin` = `gitea-precious:piekel/hatch-rest-hack.git` (Chris's Gitea). Commit as Chris; push after auditing tracked files.
- A sibling Claude session "HA" (Home Assistant, on precious 192.168.1.41) coordinates the HA side; relay findings to it.
- This shell has no sudo: put any sudo command on Chris's clipboard (`wl-copy`) for him to run. Serial tools don't need sudo.
- If precious/Gitea is unreachable, check `ip -4 -br addr` — the laptop sometimes drops onto a phone hotspot.
- Firmware RE method (if more is needed): radare2 Xtensa with targeted `pd`/`af` only (never `aaa`), `analysis/riot.elf`; see any `notes/*.md` for the approach.
