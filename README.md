# Hatch Rest 2nd gen — reverse engineering notes

**Goal:** custom sounds on the nursery Hatch Rest (2nd gen), later possibly ESPHome.
**Device is irreplaceable (nursery sound machine). Everything here is READ-ONLY until decided otherwise.**

## Device facts
- FCC ID: 2AFYZ-HBREST2
- Home Assistant model string: `RestIot`
- Firmware: 7.1.641
- Wi-Fi MAC: 34:94:54:4f:22:28
- SoC/module: ESP32-WROVER-E (from FCC internal photos)
- Storage: microSD slot on main board
- LEDs: ring of 6 RGB + ~12 white
- Inputs: 3 buttons
- Clock display module: `SKT18411WAAW`, 16-pin driver
- 2x5 header to base board — likely factory programming/UART port (Q9/Q10 auto-program transistors next to the ESP32 module)


> **New session? Read [HANDOFF.md](HANDOFF.md) first** — current state, next steps, hard rules.

## START HERE (flashing day)
1. `notes/flashing-procedure.md` — the runbook (power from the DC jack, IO0 low at power-up, eFuse gate, backup first).
2. `scripts/backup-and-gate.sh /dev/ttyUSB0` — comms → MAC → `espefuse summary` (HARD STOP if secure-boot/flash-enc) → full 16 MB backup + sha256. Copy the backup off-laptop before flashing.
3. `esphome run hatch-rest-minimal.yaml` — first flash: boot + Wi-Fi + light only (all high-confidence). Create `secrets.yaml` first (see `notes/esphome-config.md`).
4. `esphome run hatch-rest.yaml` — OTA the full config (adds I2S audio + amp enable). Same node name `nursery-hatch`.
Hardware truth: `notes/gpio-map.md`, `notes/audio-init.md`, `notes/hardware-details.md`. Rollback: `esptool write-flash 0 backups/stock-flash-16MB-<date>.bin`.

## Repo layout
- `notes/` findings, pinouts
- `backups/` raw images (**untracked**, see .gitignore — keep a second copy off-laptop)
- `dumps/` hashes, file listings, manifests (no secrets)
- `scripts/` helper scripts

## Rules
- Never write to the card or the device flash without an explicit decision.
- Never commit images, certs, keys, Wi-Fi creds. Never push images anywhere.

## Log
- 2026-09-26: Repo created on cutter. Card reader (Realtek 0bda:0301, slots sda–sde) reported no media; backup not yet taken. Added `scripts/backup-sd.sh`.
- 2026-09-26 ~15:40: first attempts blocked: the bare microSD needed an adapter, then the Realtek USB reader kept dropping the USB link with the card inserted. Resolved by using the dock's microSD slot.
- 2026-09-26 15:48: Card read via the CalDigit TS4 dock's microSD slot (the Realtek USB reader kept dropping the USB link with the card inserted). 16 GB card, MBR, one FAT32 partition (label "NO NAME", 32 KiB clusters), ~7.7 GB used.
  ddrescue hit read errors ("Aborted Command / Incompatible medium installed") in the ~5.60–5.67 GB zone, which is exactly where the device's frequently rewritten files live (`RDL_data.ini`, `.tmpwav`, `Logs/`, `Downloaded/`). Possible worn card; watch for this.
  Contents (from the partial image, `scripts/fat32_ls.py`): `RestMini_Sounds/` (134 mp3), `Restore_Sounds/` (273 mp3, 4.6 GB), `Sleep_Sounds/`, `Rest_Sounds/`, `Alarm_Sounds/`, `Downloaded/{COLOR,FW}/`, `Logs/`, `RDL_data.ini`, `Release_date.txt`. Sounds are plain MP3 (ID3v2.3, MPEG-1 L3 128 kbps 44.1 kHz) named like `Amber_20201201.mp3`; a few `.wav` in `Downloaded/`.
- 2026-09-26 18:32: Backup complete. `backups/hatch-sd-20260926.img` sha256 `d140d94dda6c997bfade714f6afbdd4d759097fe0183df235d5cf4b001280b16` (in `dumps/sha256sums.txt`). ddrescue map in `dumps/hatch-sd-20260926.ddrescue.map`: 15931 MB rescued, ~88 KB bad sectors + 196 KB unscraped (stopped by hand), all inside 5.60–5.67 GB: `RDL_data.ini` (12 KB, fully unreadable), free space / `.tmpwav` fragments, part of `Downloaded/RIOT_BrownNoise_CGV3_20240115.wav`. Those bytes are zeros in the image. All other files intact. Findings in `notes/sd-card-contents.md`.
  Plan: keep the original card untouched as fallback; write the image to a new (high-endurance, ≥16 GB) card with `scripts/write-new-card.sh` and run the Hatch from that.
- 2026-09-26 18:50: Image written to a new 32 GB card (`scripts/write-new-card.sh`, log in logs/): dd 15931539456 B in 219 s, first 8.6 GB cmp-verified against the image (VERIFY OK). Clone has the same 14.8 GiB FAT32 partition; the rest of the 32 GB card is unpartitioned. `RDL_data.ini` is zero-filled on the clone. Original card = golden master, going back into the Hatch tonight; the clone is for the swap tests in `notes/sound-map.md`.
- 2026-09-26 ~19:00: Chris put the CLONE into the Hatch; it boots and plays normally. So the firmware tolerates (or regenerates) a zero-filled `RDL_data.ini`. Original card is now the shelf spare / golden master. Next time the clone is read on the laptop: check whether `RDL_data.ini` was rewritten, and what appeared in `Logs/`.
- 2026-09-26 19:40: Read the clone after its first session in the Hatch (ro udisks mount, no imaging needed). Firmware regenerated `RDL_data.ini` (binary: favorites + sound URLs), truncated `.tmpwav`, wrote `Logs/Debug-1.log` (58 KB ESP-IDF log). Log shows playback = URL basename → card-wide filename cache → `/mnt/<folder>/<name>`, per-track volume scale, 8 MiB flash `samples` cache for small tracks, AWS IoT MQTT shadow control. Details: `notes/boot-log-findings.md`. Raw files kept in `extracted/` (gitignored).
- 2026-10-01: Off-laptop copy of the SD image DONE: `hatch-backups/hatch-sd-20260926.img` (+ sha256sums.txt, ddrescue map) on precious `chrisPrivate` share. Verified by hashing the remote copy back over SMB: sha256 matches `d140d94d…0b16`.
- 2026-10-01 (bench): 4 wires on the WROVER-E; first IO0 attempt landed on pin 20 (NC) because the early diagram wrongly drew a WROOM-style bottom row (fixed: 19 pads per side, IO0 = 6th from the bottom right). UART boot log captured (`dumps/uart-boot-stock-20261001.log`) → real partition table. Download mode entered (`boot:0x0`). `esptool chip-id`: ESP32-D0WD-V3 rev 3.0, 40 MHz, MAC 34:94:54:4f:22:28. **eFuse gate PASSED** (no flash encryption, no secure boot; `dumps/efuse-summary.txt`).
- 2026-10-01 (bench): **Full 16 MB flash backup taken** (`backups/stock-flash-16MB-20261001.bin`, 16,777,216 B, sha256 in dumps/sha256sums.txt; gitignored, SECRET). Validated offline: partition table matches the UART log; bootloader, factory, ota_0, ota_1 all pass checksum + embedded SHA-256; NVS holds NVSC/PEM/WFS. Device is now on **7.1.642** (ota_0, built Sep 17 2026); 7.1.641 is in ota_1. Bootloader: test-app boot (recovery) yes, factory-reset erase no. Script bug found+fixed: after a 460800-baud read the stub stays at 460800 → next esptool call can't sync; `scripts/stub-baud-reset.py` restores 115200.
- 2026-10-01 (bench): Flash backup **VERIFIED**: a second independent full read is byte-identical (`cmp` clean, sha256 `7318e4e6b0f4504c293f6a83e45d39590c2180dc98af0b372ceb6bd0595dbd68` both times).
- 2026-10-01 (bench): Flash backup copied off-laptop to precious `chrisPrivate/hatch-backups/` (stock-flash-16MB-20261001.bin, nvs-stock-20261001.bin, efuse-summary, partitions) and sha256-verified by read-back (`7318e4e6…5dbd68`). Backup now exists in two places.
- 2026-10-01 17:02 (bench): **FIRST WRITE.** With Chris's explicit go: `esptool erase-flash` (9.9 s) then `write-flash 0x0 .esphome/build/nursery-hatch/build/firmware.factory.bin` (ESPHome 2026.7.4 `hatch-rest-minimal.yaml`, 1,015,632 B, hash verified). ESPHome layout: otadata 0x9000, phy 0xb000, app0 0x10000, app1 0x7d0000, nvs 0xf90000. Stock firmware now exists only in the backups (laptop + precious). Rollback: `esptool write-flash 0 backups/stock-flash-16MB-20261001.bin`.
- 2026-10-01 17:05 (bench): **ESPHome boots on the Hatch.** First boot of `hatch-rest-minimal.yaml`: ESP-IDF v5.5.5 bootloader, app from 0x10000; I2C0 (GPIO0/22) scan finds **0x58 (AW9110B)** and **0x27 (DA213 accelerometer)**; `aw9110b: expander configured`; PSRAM 8 MB available; LEDC outputs on GPIO5/18/19/4; Wi-Fi joined, **IP 192.168.1.4**, hostname `nursery-hatch`; API (noise encryption) on 6053 and OTA on 3232 reachable; ARP shows MAC 34:94:54:4f:22:28. IO0 must be unclipped from GND after flashing (it is the I2C SDA line).
- 2026-10-01 17:07 (bench): **Light test passed.** Over the native API (`scripts/hatch-api.py`): red, green, blue, warm-white each lit the expected LEDs → colour order R=GPIO5 / G=GPIO18 / B=GPIO19 / W=GPIO4 confirmed; LED power enable (expander OUT0) confirmed. UART adapter disconnected; the unit runs standalone on Wi-Fi.
- 2026-10-01 17:13-17:18 (bench): OTA'd the full config (first OTA over Wi-Fi: 8 s). **Clock works** (TM1652 driven directly from a lambda; `----` then the correct time). **All 6 buttons confirmed**: brightness = OUT5/OUT8, volume = OUT4/OUT7, nightlight = OUT6, connect = GPIO36. Touch ring + speaker not yet tested (their cable to the top of the unit is still disconnected). Note: the state-watch helper misses fast events; use `esphome logs hatch-rest.yaml --device 192.168.1.4` as ground truth.
- 2026-10-01 17:23 (bench): **AUDIO WORKS under ESPHome.** With the speaker/touch cable reconnected: FLAC clip of the stock Water track played through `media_player.speaker` → I2S (BCLK 26 / WS 25 / DOUT 21, `stand_msb`) → NS4188, amp enable on expander OUT2 switched automatically. **Touch ring works** (GPIO33 + OUT9 enable). First attempt with a .wav failed only because the build compiled the FLAC decoder alone (`ESP_ERR_NOT_SUPPORTED`); fixed by adding `audio: codecs: {flac, mp3, wav}`. Every subsystem is now confirmed on hardware: light, clock, 6 buttons, touch, speaker.
- 2026-10-01 17:31-17:44 (bench, Chris away): OTA'd on-device controls (volume/brightness up-down confirmed OUT4/OUT7 and OUT5/OUT8, nightlight toggle, touch = light toggle). Then **SD-CARD PLAYBACK WORKS**: `hatch_sd.h` (ESPHome include) mounts the card with ESP-IDF's SDMMC host (slot 1, 1-bit, CLK 14 / CMD 15 / D0 2; card power = expander OUT1) and loops the stock WAVs from `/Rest_Sounds/WAV/` straight into the I2S speaker — lossless, gapless, no Wi-Fi. New entity `select` "Sound" (Off, Water, White Noise, Ocean, Rain, Wind, Crickets, Heartbeat, Dryer, Birds, Brahms, Twinkle, Rock-a-bye). Gotchas solved: ESPHome excludes the `fatfs` IDF component by default (`include_builtin_idf_components: [fatfs, wear_levelling]`) and forces `CONFIG_FATFS_LFN_NONE` (must set it to `n` plus `LFN_HEAP: y`, otherwise long file names can't be opened). Verified: play through the loop point, Off (amp off after 3 s), second track, and hand-over to/from the streaming media player. Git tags: `known-good-controls`, `known-good-sd`.
- 2026-10-01 18:00-18:22 (bench, Chris away): **First SD soak was invalid, bug found and fixed.** After any media_player stream had played once, ESPHome's speaker pipeline (`audio_pipeline.cpp`) kept a stale `is_finishing_` flag and reported PLAYING whenever the speaker ran, so starting an SD loop looked like an announcement → `on_announcement` set the select Off ~100 ms later. Fix: local copy of the `speaker` component in `components/` (search "HATCH PATCH") loaded via `external_components`; plus stream→card hand-over (select stops a running stream, waits for idle, then starts the card), a truthful select (falls back to Off if the card/file is missing) and `binary_sensor` "SD Sound Playing". Verified by log: stream→stop→card, card→stream, stream→card all correct. **Real soak: Water looped 18:07:13-18:22:28 (15 min, ~16 loop points) with zero errors/stops; state read back at the end: SD Sound Playing = true, amp on, media player idle.** Not listened to by a human. Git tag `known-good-sd2`. When upgrading ESPHome, re-copy `speaker` and re-apply the patch (or drop it if upstream fixed it).
- 2026-10-01 18:27: Clone card swapped into the unit and verified: Water and White Noise played from it, confirmed by ear (Chris). Original card back out (it auto-mounted rw on the laptop for ~1 min before being unmounted; nothing written by us).
- 2026-10-01 18:45: Unit reassembled (serial wires removed, clone card inside), back online. Card sound + red/green/blue/white light tested and confirmed by Chris; HA's own select test passed (18:45:31). Firmware frozen at `known-good-sd2`.
