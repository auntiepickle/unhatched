# Tomorrow's runbook — dump stock flash & flash ESPHome (Hatch Rest 2nd gen)

> **Superseded in parts — see [docs/flashing.md](../docs/flashing.md) for the procedure as it was actually done.**
> This runbook was written the day before flashing. No longer true:
> - §5 first flash with `esphome run hatch-rest.yaml` → `esptool erase-flash`, then `write-flash 0x0` of the `hatch-rest-minimal.yaml` factory image, then the full config by OTA;
> - §6 `i2s_comm_fmt` **msb** → the ESPHome value is `stand_msb`;
> - "colour→pin order is unverified" → confirmed: R GPIO5, G GPIO18, B GPIO19, W GPIO4;
> - the recovery hold "may erase nvs" → the stock bootloader has no factory-reset erase compiled in (notes/flash-layout-nvs.md); what the vendor recovery app does is still not analysed;
> - backup file name `stock-flash-16MB.bin` → the script writes `stock-flash-16MB-<date>.bin`.
>
> The wiring, the eFuse gate and the backup rules are still valid.

Order matters: **confirm comms → read eFuses (gate) → full backup → only then write.** The backup is the single safety net and also the only way back to Hatch's cloud (it contains the AWS device cert/key).

## 0. Prereqs (install tonight — needs sudo)
- `esptool` (5.3.1) and `esphome` (2026.7.4) from pacman. esptool 5.x commands are `esptool`, `espefuse`, `espsecure` (subcommands use dashes, e.g. `flash-id`, `read-flash`).
- Serial access: add the user to the `uucp` group (Arch serial group) and re-login, or run the tools with sudo. FT232RL uses the in-kernel `ftdi_sio` (loads on plug-in) → shows up as /dev/ttyUSB0.

## 0.5 Decide the power source BEFORE soldering
The WROVER must be powered while flashing. Two options:
- **Assembled (main board + base board), powered from the base board's DC jack.** Simplest and what the runbook assumes. Only GND/TX/RX/IO0 go to the UART adapter.
- **Main board alone on the bench:** feed a solid **3.3 V** (≥500 mA; Wi-Fi bursts later need more) to the module's 3V3/GND. Do NOT rely on the FT232's own 3.3 V pin (tens of mA).
Also: set the YP-05's voltage jumper to **3.3 V** and double-check it before connecting — 5 V logic on TX would damage the ESP32.

## 1. Wiring (4 wires soldered to the WROVER-E module)
| Module pin | Signal | To USB-UART (YP-05 @ **3.3 V**) |
|---|---|---|
| pin 35 | TXD0 / GPIO1 | adapter **RX** |
| pin 34 | RXD0 / GPIO3 | adapter **TX** |
| pin 25 | IO0 / GPIO0 | pull **LOW** to enter download (wire to GND or a button). **Pin 25 is the 6th pad up from the bottom of the right side** (WROVER-E has 19 pads per side, no bottom row; pads 20-22 at the bottom are NC) |
| GND | GND | adapter GND (common ground) |
- EN (pin 3) not required — enter download mode by holding IO0 low while power-cycling.
- **POWER: run the board from its normal DC jack (base board). Share GND with the adapter. Do NOT connect the adapter's 3.3 V/5 V to the board** — back-powering the WROVER through a UART pin risks brownout/contention. (If you must power from the adapter, use a solid external 3.3 V, not the FT232's weak 3.3 V rail.)
- Enter download mode: IO0 held low → power-cycle (or pulse EN) → release IO0.

## 2. Confirm comms (non-destructive)
    esptool --port /dev/ttyUSB0 chip-id
    esptool --port /dev/ttyUSB0 flash-id      # expect 16 MB, GigaDevice (id 0xC84018)
If this fails: check TX/RX not swapped, 3.3 V logic, IO0 low at reset, common GND.

    esptool --port /dev/ttyUSB0 read-mac      # capture the base/STA MAC → expect 34:94:54:xx:xx:xx (BT = Wi-Fi MAC + 2)
Record the base MAC (= Wi-Fi STA MAC) for the DHCP reservation before flashing ESPHome.

## 3. eFuse GATE — read before writing anything
    espefuse --port /dev/ttyUSB0 summary
The gate logic in `scripts/backup-and-gate.sh` was **validated against real espefuse output** using esptool's virtual-eFuse mode (`espefuse --virt`): it passes a clean ESP32 and hard-stops one with `FLASH_CRYPT_CNT=1` / `ABS_DONE_1=True`. A clean chip shows exactly:
    FLASH_CRYPT_CNT (BLOCK0) ... = 0 R/W (0b0000000)
    ABS_DONE_0 (BLOCK0)      ... = False R/W (0b0)
    ABS_DONE_1 (BLOCK0)      ... = False R/W (0b0)
CHECK and record:
- **FLASH_CRYPT_CNT** = 0 (flash encryption OFF). If ON → a dump is ciphertext and a plain ESPHome flash may not boot. STOP and reassess.
- **ABS_DONE_0 / ABS_DONE_1** = 0 (secure boot v1/v2 OFF). If ON → cannot boot unsigned ESPHome. STOP.
- **JTAG / DL-mode disable, UART download** not disabled.
- **BLK1/BLK2/BLK3 read-protect** state.
We EXPECT all protections off (unsigned, hash-only OTA image — see flash-paths.md), but VERIFY on the chip. **HARD GATE: if flash-encryption OR secure-boot reads ON, STOP — do not flash ESPHome, do not proceed — and report.** Save the full summary to dumps/local/efuse-summary.txt.

## 3.5 After the dump: read the bootloader too
The bootloader at flash 0x1000 is Hatch-customised (recovery-reset hold, RTC-magic handling). Once the 16 MB image exists: `dd if=backups/stock-flash-16MB-<date>.bin of=dumps/local/bootloader.bin bs=4096 skip=1 count=7` then `strings`/r2 it to learn the hold time and whether it erases nvs. Also read `dumps/local/partitions.txt` for the `factory` (TEST) entry = the recovery image.

## 4. FULL BACKUP (before any write)
    esptool --port /dev/ttyUSB0 --baud 460800 read-flash 0 0x1000000 backups/stock-flash-16MB.bin
    sha256sum backups/stock-flash-16MB.bin | tee -a dumps/local/sha256sums.txt
- **Verify the backup is real** (the rollback depends on it): `scripts/backup-and-gate.sh` can re-read and compare — run it with `VERIFY=1` to do a second full 16 MB read and `cmp` against the first (≈6 min at 460800). At minimum re-read the first 1 MB and cmp.
- **SECRET**: this image holds Wi-Fi creds + the AWS IoT device cert/private key. It is gitignored (backups/ + *.bin). NEVER commit or push it. Keep TWO copies (laptop + off-laptop), like the SD image.
- Optional: parse the partition table for documentation:
    esptool --port /dev/ttyUSB0 read-flash 0x8000 0xc00 dumps/local/parttable.bin
    python3 -m esptool ... (or `gen_esp32part.py dumps/local/parttable.bin`) → dumps/local/partitions.csv
- **What's in the dump (from notes/flash-layout-nvs.md):** the live app runs from an OTA slot (`ota_0`/`ota_1`, active one chosen by `otadata`), NOT from `factory` (that slot is subtype TEST). The AWS IoT identity is in NVS namespace **`NVSC`** as blobs **`PEM`** (device cert), **`PRV`** (private key), **`PUB`**; Wi-Fi creds are plaintext strings **`WFS`/`WFP`** (+ `SSID2/PASS2`, `SSID3/PASS3`). To extract: `dumps/local/partitions.txt` (from the script) gives the real `nvs` offset/size → slice it from the 16 MB image → IDF `nvs_tool.py` (or `esp-idf/components/nvs_flash/nvs_partition_tool`) → read `NVSC:PEM/PRV/PUB/WFS/WFP`. All of that is SECRET. NVS is expected plaintext unless the eFuse gate shows flash encryption (no `nvs_key` partition is referenced by the app).

## 4.5 secrets.yaml
`secrets.yaml` already exists in the repo dir (gitignored, 0600) with a freshly generated `api_encryption_key`, `ota_password` and `ap_password`; only the two Wi-Fi lines are placeholders — fill `wifi_ssid`/`wifi_password` before `esphome run`. When HA adopts `nursery-hatch` it will ask for the API key: paste `api_encryption_key` from this file.

## 5. Flash ESPHome
    esphome run hatch-rest.yaml            # first flash over serial (choose /dev/ttyUSB0); OTA afterwards
(or build then `esptool write-flash` the merged bin). Keep the first config MINIMAL (wifi + status + light + i2s media_player) to prove the board boots and joins; add display/buttons/SD after.

## 6. Verify
Serial monitor for boot + Wi-Fi join; confirm the light responds and I2S audio plays (i2s_comm_fmt **msb**, see audio-init.md; amp enable = AW9110B OUT2). 

## Rollback (restores stock exactly, including cloud identity)
    esptool --port /dev/ttyUSB0 write-flash 0 backups/stock-flash-16MB.bin
The device comes back as a normal cloud Hatch. (De-clouding stays reversible as long as the backup exists.)

## Non-destructive alternative
The SD-card sound-swap path (validated) needs no flashing at all. ESPHome is the bigger step; the flash backup makes it reversible.

## Audit notes for the bench (notes/audit.md)
- `espefuse summary`: a **non-zero BLOCK3** is possible and benign (stock uses it as a WPA-Enterprise salt). The gate only cares about FLASH_CRYPT_CNT / ABS_DONE_0 / ABS_DONE_1.
- Rollback = the FULL 16 MB image (it restores `otadata`, which picks the live OTA slot). Never restore just an app slot.
- First light-on: the config caps LED duty at the stock ceilings (R 50 / G 37.5 / B 25 / W 25 %). Colour→pin order is unverified: test at low brightness and expect to permute R/G/B.

## Bench warnings from Hatch's own docs (notes/manual-spec.md)
- **Do NOT hold the "two arrows" (Bluetooth connect) button = GPIO36 while applying power.** Hatch's 10 s "recovery reset" is implemented in a CUSTOM BOOTLOADER (not in the app image we have — notes/recovery-reset.md): it boots the `factory` partition (subtype TEST = the "recovery base firmware") and may erase `nvs` (PEM/PRV/PUB + Wi-Fi creds). The app signals it via RTC_SLOW_MEM magic 'SKIP'/'FIRE'/'EVAL' @0x50001ffc; Hatch's "unplug ≥5 min" step drains that RTC memory. Hold time and the nvs-erase decision live in the bootloader → **after the 16 MB dump, extract the bootloader (0x1000..0x8000) and read it** before ever using that hold. Holding the button AFTER boot is harmless (2 s → BLE pairing window only).
- Input is **5 V ⎓ 1 A** at the base-board port (label). If bench-powering the assembled unit, a 5 V/≥1 A supply on that port is the stock condition; the 3.3 V for the WROVER is regulated on-board.
- Stock power-off on the Rest = touch ring held **1.0 s** (code; the manual's "≈3 s" isn't in the firmware) → routine/LEDs/audio off, clock shows " OFF" — it does NOT deep-sleep (deep sleep is Plus/console only). Any button held >20 s is treated as "held too long" and ignored; nightlight+touch both held >2 s = factory self-diagnostic. So a "dead-looking" Rest is just off; a tap on the ring turns it on.
