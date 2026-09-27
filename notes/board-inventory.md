# Board inventory — Hatch Rest 2nd gen ("RIoT")

Main board silkscreen: **"RIoT Main V1.5 2021-06-5"**. HW rev from firmware log: v7.0.0.
Source: FCC internal photos + Chris's hands-on inspection (2026-09-26). Module = ESP32-WROVER-E, 16 MB GigaDevice flash (id 0x00C84018).

## ICs
| Ref | Part | Function |
|---|---|---|
| (module) | ESP32-WROVER-E | main SoC + 16 MB SPI flash + 8 MB PSRAM |
| U1 | boost converter | LED rail supply |
| U2 | NS4188 | mono class-D audio amp (speaker) |
| U4 | QFN-24, "9110B AAU3" | unidentified |
| U5 | SGL8022K | 2-channel capacitive touch controller (near J4) |
| U6 | TM1652 | segment display driver — 1-wire, 19200 baud, 8O1 |
| U7 | DFN, "329" | unidentified |

## Discretes / power
- Q2–Q8: LED driver transistors.
- Q9, Q10: marked "702" = **2N7002** N-ch MOSFETs, by S5/TVS8 → button/level-shift (NOT UART auto-reset).
- TVS8, S5: ESD/switch near Q9/Q10.

## LEDs
- D1–D8: 8× RGB.
- W1–W12: 12× warm-white.

## Connectors / test points (UART hunt)
- **2×6 header:** GND + module pin 11 (GPIO26 / DAC2) confirmed; **no TXD0**. Not the UART port.
- **J5:** unplugged 4-pin JST, LED side — UART candidate.
- **TP01 / TP02:** test points beside J5 — UART candidates.
- **P1:** unpopulated 2×2 pad block, top-right by R1–R3 — UART candidate.
- **J4:** near the touch IC (U5).

## Display module
- SKT18411WAAW segment display + TM1652 driver (16-pin). 1-wire protocol, 19200 8O1 — relevant if we want the clock/segments working under ESPHome.

## ESP32 pins already identified (from log + meter)
- GPIO26 (DAC2, module pin 11) → 2×6 header. DAC → likely audio path to the NS4188 amp, or a control line.
- I2C bus present (log: `i2c_task_main`, slaves at 0x01 and 0x4C not ACKing at boot — 0x4C could be the amp or a sensor).
- Audio: I2S/DAC → NS4188 → speaker.
- Touch: SGL8022K (separate IC, not ESP touch pins).

## For ESPHome
Need to map, before writing a config: RGB (D1–D8) + white (W1–W12) LED drive (via U1/Q2–Q8 — is it PWM per channel, or a serial LED driver?), speaker path (NS4188 enable + I2S/DAC pins), 3 buttons (via SGL8022K touch), and TM1652 display. The DAC2/GPIO26 line and the I2C devices are the first things to scope with the RP2040 logic analyzer.

## Cross-model note (Rest vs Rest+ 2nd gen)
Rest+ 2nd gen (FCC 2AFYZ-HBRESTPLUS2 + base 2AFYZ-HBRESTBASE2) uses the **same main board** as the Rest 2nd gen. Differences:
- **J5** (3-pin JST) is **populated on the Plus = battery connector** (vertical housing); unpopulated on the Rest. → J5 is power, not UART.
- The unidentified **I2C devices at 0x01 and 0x4C** (seen not-ACKing at boot on the Rest, which has no battery) are most likely the **Plus's battery fuel-gauge / charger** — absent on the Rest, hence the boot NAKs.
- Implication: one ESPHome config can target both models, with the battery gauge/charger as a **Plus-only optional** component.
