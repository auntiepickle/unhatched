# Board inventory — Hatch Rest 2nd gen ("RIoT")

Main board silkscreen: **"RIoT Main V1.5 2021-06-5"**. HW rev from firmware log: v7.0.0.
Source: FCC internal photos + the maintainer's hands-on inspection (2026-09-26). Module = ESP32-WROVER-E, 16 MB GigaDevice flash (id 0x00C84018).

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


## Corrections from firmware RE (see notes/gpio-map.md — authoritative)
Static disassembly of fw 7.1.641 (SUPERSEDED by gpio-map.md where they differ):
- **Audio is I2S, not DAC.** No `dac_*` code in the image. I2S BCLK=GPIO26, WS=GPIO25, DOUT=GPIO21. So the 2×6-header pin (GPIO26) is the I2S bit clock, not DAC2. The amp is configured over I2C (log: "Audio amp init failed / PLL lock failed"), i.e. an I2S codec/amp with I2C control rather than the simple NS4188-from-DAC path assumed earlier.
- **Buttons/touch go through an I2C GPIO expander.** An **AW9110B** (I2C0 @0x58) provides the button inputs and enable lines (LED/boost enable, SD power, touch-controller enable) via its OUT pins; its INT is on GPIO34. A **DA213 accelerometer** is also on I2C0. The SGL8022K touch output lands on GPIO33.
- **Two I2C buses:** I2C0 = GPIO0(SDA)/GPIO22(SCL) [AW9110B + DA213]; I2C1 = GPIO13(SDA)/GPIO23(SCL) [the 0x01/0x4C devices that NAK on the Rest = Plus battery gauge/charger; amp init also runs here].
- **SD is SDMMC 1-bit:** CLK=GPIO14, CMD=GPIO15, D0=GPIO2 (D1-3 unused; GPIO12 free).
- **LEDs via LEDC** (4 PWM ch, 12-bit ~19.5 kHz): R=GPIO5, G=GPIO18, B=GPIO19, W=GPIO4 (colour→pin order med-confidence).
- **Display:** TM1652 on GPIO27 via UART1 TX, 19200 8O1.
- **Console:** UART0 default GPIO1(TX)/GPIO3(RX), 115200 8N1.

## Audio path — open question + physical test plan (2026-09-26)
Confirmed chip markings (the maintainer's photos): U2 = **NS4188** SOIC-8 (Nsiway), by the 2×6 board-to-board header with FB1–FB3 ferrites + C7/C8. No public NS4188 datasheet is indexed; the family is analog-in (NS4148/4150/4158) or I2S-in (NS4168), none with I2C/PLL. Firmware never runs the "amp init/PLL lock" path on the Rest; it only logs `audio_amp: ENABLED/DISABLED` at play start/stop.
Base board = **RIoT_Base_V1.5** (has the power jack). The maintainer's continuity test: module **pin 11 = GPIO26 (I2S BCLK)** goes to a pin of the 2×6 header → the I2S clock leaves the main board, so part of the speaker path may run through the base board.
**Decisive meter test (Hatch open, power OFF):** continuity from module pads **GPIO21 (pin 33, I2S DOUT)**, **GPIO25 (pin 10, I2S WS)**, **GPIO26 (pin 11, I2S BCLK)** to U2 (NS4188) pins.
- If all three reach U2 → NS4188 is an NS4168-style **I2S-input** class-D amp; its EN/CTRL pin = the `audio_amp ENABLED` line (likely driven by the AW9110B expander). ESPHome audio = I2S speaker on 26/25/21 + assert enable.
- If they do NOT reach U2 → an I2S→analog DAC sits between (possibly on the base board); find it.
Also record which U2 pin goes to the expander/enable line.

## Correction (see notes/hardware-details.md)
The "I2C1 = GPIO13/23 (Plus battery)" note above is Rest+-only. On the plain **Rest**, GPIO13/23/32 are a **low-speed LEDC PWM group** (171 Hz, function unconfirmed — suspected indicator/backlight), not an I2C bus. The 0x01/0x4C NAKs at boot are the Rest+ probe. AW9110B OUT1 (SD power) is active-high.

## U2 continuity probe, targeted (NS4168-family pinout, ESOP-8)
NS4188 isn't documented publicly, but "NS4188 2145" follows Nsiway's NS4168 silkscreen scheme (part + YYWW = week 45 of 2021) and the same ESOP-8 outline. NS4168 datasheet (ChipSourceTek V1.3) pinout: **1 CTRL** (L/R channel select **and chip on/off**), **2 LRCLK**, **3 BCLK**, **4 SDATA**, **5 VoN**, **6 VDD**, **7 GND**, **8 VoP**. Pin 1 is the dot/notch corner.
If U2 is NS4168-family, expect (meter, power off):
| ESP32 pad | signal | → U2 pin |
|---|---|---|
| GPIO26 (module pin 11) | I2S BCLK | **3** |
| GPIO25 (module pin 10) | I2S WS/LRCLK | **2** |
| GPIO21 (module pin 33) | I2S DOUT | **4** |
| AW9110B OUT2 (via a resistor) | amp enable | **1 CTRL** |
| speaker + / − | | **8 VoP / 5 VoN** |
All three I2S lines landing on 2/3/4 = I2S-input amp confirmed and the audio config is right. CTRL doubling as "chip on/off" matches the firmware toggling ONE line (`audio_amp ENABLED`), and CTRL also picking left-vs-right explains the firmware's mono `slot_mask=RIGHT`: the amp plays whichever slot CTRL selects, so in ESPHome `channel: mono` (sample in both slots) is safe either way. No crystal needed: the NS4168 clocks itself from BCLK (internal oscillator/DAC), consistent with "no crystal seen".
