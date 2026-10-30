# Flashing the Hatch Rest 2nd gen ("RIoT") — de-cloud with ESPHome

Goal: replace the stock firmware with ESPHome, as a reproducible process any owner can repeat. Module is an **ESP32-WROVER-E** (from FCC internal photos + the log). Everything below is analysis of logs and the publicly downloadable firmware; nothing has been flashed.

## Chip / module facts (from Logs/Debug-1.log)
- App partition `factory`, hash-checked at boot (`partition_app_validity_check_hash: Image hash is valid`).
- Flash partition `samples` @ 0x800000, 8 MiB (audio cache).
- Flash chip: GigaDevice, JEDEC id 0x00C84018 → **16 MB** SPI flash (GD25Q127 class).
- Hardware rev: `hal_update_hardware: HW v7.0.0`.
- ESP-IDF app built with **v5.5.4**, project `riot`, version string `7.1.641` (image internal string `X.711.641-dirty` — built from a dirty git tree).
- OTA present (`OTA_task_main`), NVS-based OTA watchdog. `esp_reset_reason 1` = power-on.

## Firmware OTA image (how it's obtained + what it is)
- **Source (each owner gets their own):** the device logs its own OTA URL. Seen in `Logs/Debug-1.log`:
  `OTA_task_main: file=https://firmware.hatch.co/prod/riot/riot_DFU_7_1_641.bin?f=g`
  That host is a public AWS S3/CloudFront bucket; a plain HTTPS GET returns the file (no auth). So: read the URL from your own device's log, then download.
- **This copy:** 2,412,112 bytes, sha256 `bc71440d3bb2bd0359eaff0a883e39afbc648fb918fc62470f85b18a911393e1`. Stored under `firmware/` (gitignored — Hatch's copyrighted code, never committed/redistributed).
- **What it is:** a standard **ESP-IDF app-only OTA image**, NOT a full-flash image.
  - magic `0xE9`, 6 segments, entry `0x40081b5c`, load addresses in the ESP32 DROM/IROM/IRAM/RTC ranges (0x3f4x/0x400dx/0x40080x/0x50000x) — classic ESP32 (not -S3/-C3).
  - `esp_app_desc_t` magic `0xABCD5432` at 0x20: project `riot`, idf `v5.5.4`, built Sep 11 2026, **secure_version=0**.
  - **hash_appended=1**: a SHA-256 is appended (integrity/`esp_ota` verification), image ends cleanly at that hash.
  - **No secure boot v2 signature block**: the file ends exactly at the appended SHA-256; there are 0 bytes at the next 4 KiB boundary where an `0xE702…` RSA-PSS signature block would sit. A secure-boot-signed distribution image would carry that block. Its absence is a strong hint that **secure boot is not enforced** (to be confirmed by eFuses on the chip).

## Update integrity vs. signing vs. encryption — what we can say
- (a) **Applied from SD `Downloaded/FW/`?** No evidence. The OTA in the log pulls over **HTTPS from firmware.hatch.co**, not from the card. `Downloaded/FW/` and `Downloaded/COLOR/` exist but are **empty**. SD is used for *sounds*, not firmware, in this firmware version.
- (b) **Signed or only hash-checked?** The image itself carries only an appended SHA-256 (integrity). No signature block in the image. ESP-IDF app-image "secure boot" would require a signature block; none present. So an OTA/flash is gated by hash integrity, not by an app-level signature — **pending eFuse confirmation** that hardware secure boot isn't on.
- (c) **Flash encryption / secure boot hints:** the distributed image is plaintext (readable strings, standard magic), which is normal even when flash encryption is on (encryption happens on-device). The definitive check is **eFuses**, not the image.

## restPlus_DFU_9_9_9.bin (in Rest_Sounds/BIN) — NOT firmware
Despite the "DFU" name, this is a **sound-pack container**, not an ESP image (no `0xE9` magic). Header: `ver=1, type=2, hdrlen=0x0c`, then a linked list of records `{action, data_off, size, next, enabled, sample_rate}`. Its 13 payloads match, byte-for-byte in size, the `Rest_Sounds/BIN/NNN_*` raw 8-bit PCM clips (heartbeat 8 kHz, waterstream/pinknoise/… 32 kHz, birdschorus 16 kHz). "9_9_9" is a sentinel/max version. It's legacy Rest/Rest+ (nRF-era) audio packaging carried along on the card, unrelated to the ESP32 firmware.

## The three flash paths
### Path 1 — SD-card firmware update
**Not available in this firmware.** Updates come over HTTPS, not from `Downloaded/FW/`. No unsigned SD-side firmware channel to exploit. (If an older/other firmware read FW from SD, that would need its own analysis.)

### Path 2 — UART, no solder (PREFERRED, to be mapped)
ESP32 enters serial download by holding **GPIO0 low at reset** (EN low→high). A 3.3 V USB-UART (YP-05 FT232RL set to 3.3 V) can then `esptool` it with no soldering — IF a header/pad exposes EN, IO0, TXD0, RXD0, GND.

**Hands-on findings (2026-09-26, the maintainer's meter) — narrows the search:**
- The **2×6 header** is NOT the programming port for UART: continuity shows only GND and one pin → module pin 11 (**GPIO26 = DAC2**); **TXD0 (module pin 35) is NOT on it**. (Correction: Q9/Q10 are marked "702" = **2N7002 MOSFETs** sitting by S5/TVS8, so they're button/level-shift parts, not the classic NPN auto-reset pair. Don't rely on auto-reset.)
- **J5 ruled OUT (2026-09-26):** comparing Rest+ 2nd gen FCC internal photos (FCC IDs 2AFYZ-HBRESTPLUS2 + 2AFYZ-HBRESTBASE2) — same main board — shows the Plus populates J5 (3-pin JST) as the **battery connector** in its vertical housing; it's just unpopulated on the Rest. So J5 is power, not UART.
- **Remaining no-solder UART candidates:** **TP01/TP02** and **P1** (unpopulated 2×2 pads, top-right by R1–R3) — buzz these out; but the working plan is now Path 3 (solder).
- **Next step:** meter each of J5 / TP01 / TP02 / P1 against module pins EN(3), IO0(25), TX0/GPIO1(35), RX0/GPIO3(34), GND, 3V3. Then `esptool.py --port … chip_id / flash_id` at 3.3 V. Manual EN+IO0 reset if no auto-reset line is found.
- **First action once connected (do this before anything else):** `espefuse.py summary` to read `FLASH_CRYPT_CNT`, `ABS_DONE_0/1` (secure boot), `JTAG disable`, and read-protect bits. That answers (b)/(c) definitively and tells us whether a full backup + reflash is even possible.
- If secure boot/flash-encryption eFuses are **unset** (expected, given the unsigned image): back up the whole 16 MB (`esptool.py read_flash 0 0x1000000 stock-full.bin`), then flash ESPHome.

### Path 3 — Solder to module pads (CHOSEN plan, 2026-09-26)
No no-solder point exposes TXD0, so the plan is 4 jumpers to the WROVER-E castellations:
- **GND**
- **TXD0 / GPIO1 (module pin 35)** → UART adapter RX
- **RXD0 / GPIO3 (module pin 34)** → UART adapter TX
- **IO0 / GPIO0 (module pin 25)** → hold LOW at power-up to enter serial-download mode
- **EN not needed** — power-cycle the board with IO0 held low instead of toggling EN.
USB-UART = YP-05 FT232RL set to **3.3 V**. Then the esptool/espefuse flow: `espefuse.py summary` first, then full 16 MB `read_flash` backup, then ESPHome.

## Reproducible-guide checklist (for the public repo)
1. Each owner reads their **own** OTA URL from `Logs/Debug-1.log` and downloads their own firmware copy (we never redistribute Hatch's binary).
2. **Back up the microSD** (ddrescue) and keep the original card — see repo scripts.
3. Get UART access (Path 2 header, else Path 3 pads).
4. `espefuse.py summary` FIRST — record secure boot / flash encryption state.
5. Full `read_flash` backup of the 16 MB (this holds Wi-Fi creds + AWS device cert/key in NVS — treat as secret, never commit).
6. Flash ESPHome; keep the stock flash backup to restore if needed.

## Audit corrections (notes/audit.md)
- "App partition `factory`" above is wrong: `factory` is only hash-checked at boot (subtype TEST); the **running app lives in an OTA slot** (`ota_0`/`ota_1`, selected by `otadata`). Rollback support (`esp_ota_mark_app_valid_cancel_rollback` after cloud connect) is compiled in → **restore the FULL 16 MB dump including `otadata`**, never just an app slot.
- The app reads the flash-encryption state (0x400e496c) but only logs it; there are **no secure-boot or secure_version/anti-rollback checks** anywhere.
- The app can **burn eFuse BLK3** (fn 0x401d517c) with 16 random bytes as a WPA-Enterprise credential-encryption salt (only via the enterprise-credential wrappers; not used on this unit). A non-zero BLK3 on some units is therefore normal — never "fix" it. Harmless to ESPHome.
