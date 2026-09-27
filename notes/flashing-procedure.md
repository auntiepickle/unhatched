# Tomorrow's runbook — dump stock flash & flash ESPHome (Hatch Rest 2nd gen)

Order matters: **confirm comms → read eFuses (gate) → full backup → only then write.** The backup is the single safety net and also the only way back to Hatch's cloud (it contains the AWS device cert/key).

## 0. Prereqs (install tonight — needs sudo)
- `esptool` (5.3.1) and `esphome` (2026.7.4) from pacman. esptool 5.x commands are `esptool`, `espefuse`, `espsecure` (subcommands use dashes, e.g. `flash-id`, `read-flash`).
- Serial access: add the user to the `uucp` group (Arch serial group) and re-login, or run the tools with sudo. FT232RL uses the in-kernel `ftdi_sio` (loads on plug-in) → shows up as /dev/ttyUSB0.

## 1. Wiring (4 wires soldered to the WROVER-E module)
| Module pin | Signal | To USB-UART (YP-05 @ **3.3 V**) |
|---|---|---|
| pin 35 | TXD0 / GPIO1 | adapter **RX** |
| pin 34 | RXD0 / GPIO3 | adapter **TX** |
| pin 25 | IO0 / GPIO0 | pull **LOW** to enter download (wire to GND or a button) |
| GND | GND | adapter GND (common ground) |
- EN (pin 3) not required — enter download mode by holding IO0 low while power-cycling.
- **POWER: run the board from its normal DC jack (base board). Share GND with the adapter. Do NOT connect the adapter's 3.3 V/5 V to the board** — back-powering the WROVER through a UART pin risks brownout/contention. (If you must power from the adapter, use a solid external 3.3 V, not the FT232's weak 3.3 V rail.)
- Enter download mode: IO0 held low → power-cycle (or pulse EN) → release IO0.

## 2. Confirm comms (non-destructive)
    esptool --port /dev/ttyUSB0 chip-id
    esptool --port /dev/ttyUSB0 flash-id      # expect 16 MB, GigaDevice (id 0xC84018)
If this fails: check TX/RX not swapped, 3.3 V logic, IO0 low at reset, common GND.

    esptool --port /dev/ttyUSB0 read-mac      # capture the base/STA MAC → expect 34:94:54:4F:22:28 (BT = ...:2A)
Record the base MAC (= Wi-Fi STA MAC) for the DHCP reservation before flashing ESPHome.

## 3. eFuse GATE — read before writing anything
    espefuse --port /dev/ttyUSB0 summary
CHECK and record:
- **FLASH_CRYPT_CNT** = 0 (flash encryption OFF). If ON → a dump is ciphertext and a plain ESPHome flash may not boot. STOP and reassess.
- **ABS_DONE_0 / ABS_DONE_1** = 0 (secure boot v1/v2 OFF). If ON → cannot boot unsigned ESPHome. STOP.
- **JTAG / DL-mode disable, UART download** not disabled.
- **BLK1/BLK2/BLK3 read-protect** state.
We EXPECT all protections off (unsigned, hash-only OTA image — see flash-paths.md), but VERIFY on the chip. **HARD GATE: if flash-encryption OR secure-boot reads ON, STOP — do not flash ESPHome, do not proceed — and report.** Save the full summary to dumps/efuse-summary.txt.

## 4. FULL BACKUP (before any write)
    esptool --port /dev/ttyUSB0 --baud 460800 read-flash 0 0x1000000 backups/stock-flash-16MB.bin
    sha256sum backups/stock-flash-16MB.bin | tee -a dumps/sha256sums.txt
- **SECRET**: this image holds Wi-Fi creds + the AWS IoT device cert/private key. It is gitignored (backups/ + *.bin). NEVER commit or push it. Keep TWO copies (laptop + off-laptop), like the SD image.
- Optional: parse the partition table for documentation:
    esptool --port /dev/ttyUSB0 read-flash 0x8000 0xc00 dumps/parttable.bin
    python3 -m esptool ... (or `gen_esp32part.py dumps/parttable.bin`) → dumps/partitions.csv
- Also worth keeping: `esptool read-flash 0x9000 0x6000 backups/nvs-stock.bin` (the NVS holding creds), same secrecy rules — handy if you ever want the certs without re-dumping all 16 MB.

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
