# Flashing

This is the procedure that was used on the one unit this project runs on. The order is fixed:

**wire → confirm communication → eFuse gate → full backup (verified, copied elsewhere) → erase and write → OTA.**

Nothing is written to the device before the backup exists. The backup is the only way back to the stock
firmware and to the vendor cloud, because it contains the device's own certificate and key.

There are two ways to do the "erase and write" part. The **release image** is installed from the browser
([step 4b](#4b-install-the-release-image-from-the-browser)) and needs no ESPHome on your computer; it carries no
credentials and takes its Wi-Fi after the install. **Your own build** ([steps 1, 5 and 7](#1-prepare-the-firmware-first))
compiles your Wi-Fi, API key and OTA password in. Steps 2 to 4 are the same for both.

> [!WARNING]
> You can permanently break the device. If the eFuse gate says STOP, stop. If you are not comfortable
> soldering to small module pads, do not start.

## What you need

- 3.3 V USB-UART adapter (an FT232RL board was used). **Set it to 3.3 V before connecting anything.**
- Soldering iron, four thin wires.
- `esptool` 5.x (5.3.1 was used; the commands are `esptool` and `espefuse`, with dashed subcommands).
- Chrome or Edge, to install the release image from the browser; or ESPHome 2026.7.4, to build your own.
- Permission to use the serial port (membership of the `dialout` group on most distributions, `uucp` on Arch Linux).
- The device's own 5 V power supply.

Opening the enclosure is not documented in this repository yet (the maintainer's unit was opened once, before these
notes were kept); the WROVER module and its pads are shown in [hardware.md](hardware.md) and the solder map.

## 1. Prepare the firmware first

Skip this step if you install the release image from the browser (step 4b).

Do this before you open the device, so a build problem cannot leave you with an erased unit.

```sh
cp secrets.yaml.example secrets.yaml      # then fill it in; never commit this file
esphome compile hatch-rest.yaml           # the full firmware: a build problem shows up now, not after the erase
esphome compile hatch-rest-minimal.yaml   # last: both configs build into .esphome/build/nursery-hatch/, and step 5
                                          # flashes the image that is there, which must be the minimal one
```

The first compile downloads the ESP-IDF toolchain and takes a while. The image for the first flash is
`.esphome/build/nursery-hatch/build/firmware.factory.bin` (`nursery-hatch` is the `name` substitution in
the YAML; if you change it, change it in both files and adjust the path).

`hatch-rest-minimal.yaml` only brings up boot, Wi-Fi, API, OTA and the light. It exists so the first boot
has as little as possible that can go wrong.

Also reserve an IP address for the device on your router, or be ready to look the address up after the
first boot.

## 2. Wiring

Solder four wires to the ESP32-WROVER-E module. The module has 19 pads per long side and none on the
bottom edge; with the antenna at the top, the right side counts 38 (top) down to 20 (bottom). See the
drawing in [wrover-solder-map.html](wrover-solder-map.html).

| Module pin | Signal | Connect to |
|---|---|---|
| 38 (top right) | GND | adapter GND |
| 35 (4th from top, right) | TXD0 / GPIO1 | adapter **RX** |
| 34 (5th from top, right) | RXD0 / GPIO3 | adapter **TX** |
| 25 (6th from bottom, right) | IO0 / GPIO0 | GND, only while powering up |

- Power the device from **its own 5 V supply**. Do not connect the adapter's VCC pin.
- EN is not needed.
- The three bottom pads on each side are not connected. Counting IO0 from the wrong end lands on one of them.
- Check pins 34 and 35 for a solder bridge.
- While the unit still runs the stock firmware, **do not hold the connect ("two arrows") button while
  applying power**. That starts the vendor's recovery app, whose behaviour has not been analysed.

## 3. Enter download mode

Hold IO0 to GND, apply power, then release IO0. A serial terminal at 115200 baud shows `boot:0x0` /
`DOWNLOAD_BOOT` when it worked.

## 4. Backup and eFuse gate

```sh
VERIFY=1 scripts/backup-and-gate.sh /dev/ttyUSB0
```

The script does not write to the device. It runs, in order:

1. `esptool chip-id` and `flash-id` to confirm communication (expect a 16 MB flash).
2. `esptool read-mac`. Hatch units start `34:94:54`; set `HATCH_EXPECTED_MAC` if you want the script to print what you expect.
3. `espefuse summary`, saved to `dumps/local/efuse-summary.txt`, followed by the **hard gate**: it continues only
   if the summary positively shows `FLASH_CRYPT_CNT = 0`, `ABS_DONE_0 = False` and `ABS_DONE_1 = False`.
   Anything else ends with `STOP`. Do not flash in that case. A non-zero BLOCK3 is harmless.
4. A full read of the 16 MB flash to `backups/stock-flash-16MB-<date>.bin` and its SHA-256 in
   `dumps/local/sha256sums.txt`.
5. With `VERIFY=1`: a second full read and a byte-for-byte compare with the first.
6. The partition table (`dumps/local/partitions.txt`), the NVS partition (`backups/nvs-stock-<date>.bin`) and the
   bootloader (`dumps/local/bootloader.bin`), carved from the image.

Then:

- **Copy the backup to a second location and check its SHA-256 there.**
- Treat the backup as a secret. It contains your Wi-Fi credentials and the device's cloud certificate and
  private key. `backups/` is ignored by git; keep it that way.
- The script ends by pointing back here; continue with step 4b (release image, from the browser) or step 5 (your
  own build) below.

If a later `esptool` call fails with "No serial data received" after a command that used
`--baud 460800 --after no-reset`, run `scripts/stub-baud-reset.py /dev/ttyUSB0` and try again.

## 4b. Install the release image from the browser

This replaces steps 5 and 7. The backup in step 4 comes first either way: the install page erases the flash.

1. Leave the device in download mode with the UART adapter plugged in. Close any serial terminal that still has
   the port open.
2. Open <https://auntiepickle.github.io/unhatched/> in Chrome or Edge (they have Web Serial; Firefox and Safari do
   not), click **Install** and pick the adapter's serial port. The page is ESP Web Tools; it erases the flash and
   writes the release image (`unhatched.factory.yaml`, built by CI and attached to the GitHub release) at offset 0.
3. Give the device its Wi-Fi, one of two ways:
   - on the install page, when it offers to connect the device to Wi-Fi: the credentials go over the same serial
     wires (Improv Serial); or
   - release IO0, power-cycle, and join the hotspot **Hatch-Rest Fallback** from a phone or laptop; the captive
     portal lists the networks in range and takes the password.
4. The device joins your network as `hatch-rest-` followed by the last six digits of its MAC address, and Home
   Assistant's ESPHome integration discovers it. Wi-Fi is stored in flash and survives updates.

What the release image does not have: a Wi-Fi password, an API encryption key or an OTA password compiled in. Set
an API encryption key from Home Assistant once the device is adopted; it is kept in flash too. Until then the API
is unencrypted and there is no OTA password, like every ready-made ESPHome image, so this path is for a home
network you trust. If you want credentials compiled in from the first boot, use steps 1, 5 and 7 instead.

Continue with step 6 to check the first boot, then step 8.

## 5. Erase and write the minimal image

Your own build only; the browser path is step 4b.

This is the point of no return (short of restoring the backup). With the device still in download mode:

```sh
esptool --port /dev/ttyUSB0 erase-flash
esptool --port /dev/ttyUSB0 write-flash 0x0 .esphome/build/nursery-hatch/build/firmware.factory.bin
```

`write-flash` must end with "Hash of data verified". The factory image contains ESPHome's own bootloader
and partition table, so nothing of the stock layout remains.

## 6. First boot

Make sure IO0 is no longer connected to GND (the pin is also the I2C data line), then power-cycle.
On the serial console at 115200 baud, or with `esphome logs hatch-rest-minimal.yaml` (your own build; the release
image keeps the logger's serial output off and shows its log in Home Assistant or on its web page), expect:

- the I2C scan finding `0x58` (expander) and `0x27` (accelerometer),
- `aw9110b: expander configured` without write warnings,
- 8 MB PSRAM available,
- the device joining your Wi-Fi.

Test the light at low brightness: red, green, blue and warm white should each light the matching LEDs.

## 7. Full configuration over the air

Your own build only; the release image is already complete after step 4b.

```sh
esphome run hatch-rest.yaml --device <device-ip>
```

From now on all updates go over Wi-Fi: `esphome run` from the new tag for your own build, the `Firmware` update
entity in Home Assistant for the release image ([README: Updates](../README.md#updates)). Check the clock, each button, the touch ring, a card sound and a
stream before closing the device. The speaker and the touch ring are connected through a cable to the top
of the unit; they only work with that cable plugged in.

The UART wires are only needed for serial logs and recovery. Remove them before reassembly if you like.

## 8. Add to Home Assistant

See [home-assistant.md](home-assistant.md).

## Rollback to stock

Enter download mode (step 3) and write the full backup to offset 0:

```sh
esptool --port /dev/ttyUSB0 write-flash 0 backups/stock-flash-16MB-<date>.bin
```

Restore the complete 16 MB image, never a single partition: the image also carries the data that selects
the active stock firmware slot. The device then comes back as the stock product with its original identity.
A rollback has not been performed on the reference unit yet; the backup itself was verified by two
identical reads and by checking every application image in it.

## Recovering a failed ESPHome update

- No Wi-Fi: the device opens the `Hatch-Rest Fallback` access point with a captive portal.
- No boot: enter download mode and repeat step 4b or step 5.

## Troubleshooting

| Symptom | Check |
|---|---|
| `esptool` gets no reply | TX/RX swapped, adapter not at 3.3 V logic, no common ground, IO0 not low at power-up |
| "No serial data received" after the backup | `scripts/stub-baud-reset.py` (see step 4) |
| IO0 wire seems to do nothing | You may be on a not-connected pad; IO0 is the 6th pad from the bottom on the right |
| ESPHome warns about strapping pins GPIO0 and GPIO5 | Expected; the stock firmware uses the same pins the same way |
| The install page does not offer a serial port | Chrome or Edge only; another program has the port open; the serial-port permission (`dialout` or `uucp`) is missing |

## Background

- [notes/flashing-procedure.md](../notes/flashing-procedure.md): the original runbook (partly superseded by this page)
- [notes/flash-paths.md](../notes/flash-paths.md): why the UART route was chosen
- [notes/flash-layout-nvs.md](../notes/flash-layout-nvs.md): what the stock flash contains
- [notes/recovery-reset.md](../notes/recovery-reset.md): the vendor recovery mechanism
- [journal.md](journal.md): what happened on the bench, in order
