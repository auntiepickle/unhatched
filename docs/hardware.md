# Hardware

Hatch Rest 2nd gen (model HBREST2, FCC ID 2AFYZ-HBREST2). Main board silkscreen "RIoT Main V1.5",
hardware revision v7.0.0 according to the stock firmware log. Input: 5 V DC, 1 A.

Everything on this page was first derived from the stock firmware and then confirmed on a running unit
under ESPHome, unless marked otherwise. The evidence is in the [working notes](../notes/README.md).

## Board facts

| Item | Value |
|---|---|
| Module | ESP32-WROVER-E; chip reported by esptool as ESP32-D0WD-V3 rev 3.0, 40 MHz crystal |
| Flash | 16 MB, GigaDevice (JEDEC id 0xC84018) |
| PSRAM | 8 MB, quad SPI |
| Wi-Fi MAC (this unit) | `34:94:54:xx:xx:xx` |
| Security eFuses (this unit) | Flash encryption off, secure boot off, UART download enabled |
| I/O expander | AW9110B (U4), I2C 0x58 |
| Audio amplifier | NS4188 (U2), I2S input, mono class D |
| Touch controller | SGL8022K (U5) |
| Display driver | TM1652 (U6) with a 4-digit segment display |
| Accelerometer | DA213, I2C 0x27 (not used by this firmware) |
| LEDs | 8 RGB (D1-D8) and 12 warm white (W1-W12), not addressable |
| Boost converter | U1, LED rail supply |

Always check the eFuses of your own unit before flashing; [flashing.md](flashing.md) makes that a hard gate.

## ESP32 pin map

| GPIO | Function | Used by this firmware |
|---|---|---|
| 0 | I2C SDA (also the boot strapping pin) | yes |
| 1 / 3 | UART0 TX / RX, 115200 baud: console and serial flashing | yes (logger) |
| 2 | SDMMC D0 | yes |
| 4 | PWM warm white | yes |
| 5 | PWM red | yes |
| 13 | Status indicator LED (Wi-Fi/cloud indicator in stock) | no |
| 14 | SDMMC CLK | yes |
| 15 | SDMMC CMD | yes |
| 18 | PWM green | yes |
| 19 | PWM blue | yes |
| 21 | I2S DOUT | yes |
| 22 | I2C SCL | yes |
| 23 | Indicator LED reference (fixed 171 Hz, 50 % in stock) | no |
| 25 | I2S WS / LRCLK | yes |
| 26 | I2S BCLK | yes |
| 27 | UART TX to the TM1652 clock driver, 19200 baud 8O1 | yes |
| 32 | Status indicator LED (toddler-lock indicator in stock) | no |
| 33 | Touch ring (SGL8022K output), active high, pull-down | yes |
| 34 | Expander interrupt | no (the expander is polled every 50 ms) |
| 35 | ADC, hardware-ID sense | no |
| 36 | Connect ("two arrows") button, active low | yes |
| 39 | ADC, meaning unknown | no |

GPIO0 is both the I2C data line and the boot strapping pin. It must be high at power-up for a normal boot
and is only pulled low to enter the serial bootloader.

On the Rest+ 2nd gen, GPIO13/23 are reported to be a second I2C bus for the battery hardware. That is from
firmware analysis only; no Rest+ has been tested.

## AW9110B expander map

I2C address 0x58 on GPIO0 / GPIO22, 400 kHz. No ESPHome component exists for this chip; the configuration
drives it with raw I2C writes from lambdas and mirrors the stock firmware's initialisation.

| Expander pin | Direction | Function | Level |
|---|---|---|---|
| OUT0 | output | LED rail (boost converter) enable | high = on |
| OUT1 | output | microSD card power | high = on |
| OUT2 | output | Audio amplifier enable | high = on |
| OUT3 | output | Hardware-ID sense drive (not used) | - |
| OUT4 | input | Volume up button | low = pressed |
| OUT5 | input | Brightness up button | low = pressed |
| OUT6 | input | Nightlight button | low = pressed |
| OUT7 | input | Volume down button | low = pressed |
| OUT8 | input | Brightness down button | low = pressed |
| OUT9 | output | Touch controller enable | high = on |

## Light

Four PWM channels at 19531 Hz (12-bit), one channel per colour for all LEDs together. The outputs are
capped at the maximum duty the stock firmware ever uses:

| Channel | GPIO | `max_power` |
|---|---|---|
| Red | 5 | 50 % |
| Green | 18 | 37.5 % |
| Blue | 19 | 25 % |
| Warm white | 4 | 25 % |

**Do not raise these limits.** They are the only known-safe operating point for the LEDs and their supply.
Nothing lights unless the LED rail enable (expander OUT0) is high.

## Audio, clock, microSD

- **Audio:** I2S, 16-bit, MSB / left-justified framing (`i2s_comm_fmt: stand_msb`), no MCLK. The amplifier
  is enabled through expander OUT2. See [audio.md](audio.md).
- **Clock:** the TM1652 is written over a one-wire UART: `0x08` + four segment bytes + one byte for the
  colon, and `0x18` + a brightness byte. Protocol and font: [notes/tm1652-display.md](../notes/tm1652-display.md).
- **microSD:** SDMMC slot 1 in 1-bit mode at 20 MHz; the card is powered through expander OUT1 and mounted
  one second later. The firmware only reads the card and never formats it.

## Soldering reference (serial flashing)

The WROVER-E module has **19 pads on each long side and none on the bottom edge**. With the antenna at the
top, the left side counts 1 to 19 downwards and the right side counts 38 down to 20.

| Module pin | Signal | Position |
|---|---|---|
| 38 | GND | top pad on the right |
| 35 | TXD0 (GPIO1) | 4th from the top on the right |
| 34 | RXD0 (GPIO3) | 5th from the top on the right |
| 25 | IO0 (GPIO0) | 6th from the bottom on the right |

A drawing with these four points and the checks to make before soldering is in
[wrover-solder-map.html](wrover-solder-map.html) (download it and open it in a browser; GitHub shows the source). The wiring procedure is in
[flashing.md](flashing.md).

## Stock flash layout

Read from the stock unit before flashing. Useful only for understanding the backup.

| Partition | Offset | Size | Content |
|---|---|---|---|
| bootloader | 0x001000 | - | Vendor bootloader (old ESP-IDF v3.3 base) |
| nvs | 0x009000 | 0x014000 | Wi-Fi credentials and the cloud device certificate and key |
| otadata | 0x01d000 | 0x002000 | Selects the active OTA slot |
| phy_init | 0x01f000 | 0x001000 | RF calibration data |
| factory | 0x020000 | 0x1e0000 | Vendor recovery app (BLE firmware upgrade) |
| ota_0 / ota_1 | 0x200000 / 0x500000 | 0x300000 each | Stock application slots |
| samples | 0x800000 | 0x800000 | Audio sample cache |

## Sources

- [notes/gpio-map.md](../notes/gpio-map.md): pin map with evidence and hardware confirmations
- [notes/hardware-details.md](../notes/hardware-details.md): expander, buttons, LED topology, touch
- [notes/board-inventory.md](../notes/board-inventory.md): chips and connectors
- [notes/audio-init.md](../notes/audio-init.md): I2S and amplifier
- [notes/ls-ledc-group.md](../notes/ls-ledc-group.md): the status indicator LEDs
- [notes/flash-layout-nvs.md](../notes/flash-layout-nvs.md): partitions and NVS
