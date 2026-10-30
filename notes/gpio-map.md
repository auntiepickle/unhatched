# ESP32 GPIO map — Hatch Rest 2nd gen ("RIoT"), firmware 7.1.641

> **READ THE CORRECTIONS FIRST.** Body text below predates later traces. Superseded items: GPIO33 is INPUT + PULL-**DOWN** (not pull-up); there is **no I2C-configured amp** and **no I2C1 on GPIO13/23 on the Rest** (13/23/32 = indicator-LED PWM). Authoritative: the 'Corrections' sections at the end, notes/hardware-details.md, notes/audio-init.md, notes/audit.md, notes/review-2.md (independent blind review: CLEAN).


Static reverse-engineering of the stock app image (`riot_DFU_7_1_641.bin`, rebuilt as
`analysis/riot.elf`). Read-only; nothing here was measured on hardware yet. Addresses are
vaddrs in the image. "fn" = function entry (`entry a1,N`), "site" = the call instruction.

## Pin table

| GPIO | Function | Dir | Evidence (fn / site / tag) | Conf. |
|---|---|---|---|---|
| 0 | **I2C0 SDA** (400 kHz). Bus 0 hosts the AW9110B GPIO expander (8-bit addr 0xB0 = 7-bit 0x58) and DA213 accelerometer. Also a strapping pin: `_state_reset_internal` sets it OUTPUT-high before reboot; `_do_shutdown_prepare` calls `gpio_reset_pin(0)` after deleting I2C driver 0. | I/O | `i2c_task_init` fn 0x401c51a4 builds `i2c_config_t` on stack: mode=1 (master), sda=0, scl=22, pullups off, clk 0x61a80=400000; site 0x401c51db → `i2c_param_config` 0x401ddb2c. Reset: sites 0x401333a2/0x401333a9 (`gpio_set_direction(0,2)`, `gpio_set_level(0,1)`); 0x401c5013 `gpio_reset_pin(0)`. | high |
| 1 | **UART0 TX** (console, 115200 8N1) | out | console init fn 0x40115218: `uart_param_config(0, cfg@0x3f481dd4)` (cfg = 115200, 8 data, no parity, 1 stop), then `uart_set_pin(0,-1,-1,-1,-1)` (site 0x4011522e → 0x400d6f84) = keep default IOMUX pins 1/3, then `uart_driver_install(0,4096,…)`. | high |
| 2 | **SDMMC D0** (slot 1, 1-bit) | I/O | `_mount_sd` fn 0x4010e1e8: `gpio_set_pull_mode(14/15/2, PULLUP_ONLY)` sites 0x4010e224/22b/232; `sdmmc_host_t` copied from rodata 0x3f4818c8 (slot=1), flags overwritten to 0x21 (1BIT|DEINIT_ARG), max_freq_khz=40000; slot config width byte forced to 1; `esp_vfs_fat_sdmmc_mount("/mnt",…)` site 0x4010e2d0. SD-off path fn 0x4010de34 configures 14/15/2 as outputs and drives them low. ESP32 slot-1 IOMUX pins are fixed: CLK=14, CMD=15, D0=2. | high |
| 3 | **UART0 RX** (console) | in | same as GPIO1 (default pins kept). | high |
| 4 | **LEDC ch3 — white LEDs (W1-W12)** | out (PWM) | `LED_task_main` fn 0x40139efc: `ledc_timer_config(&0x3ffbf6e8)` + 4× `ledc_channel_config` sites 0x40139f25/2b/31/37 with static structs in DRAM data: ch struct 3 @0x3ffbf6c4 = {gpio=4, HIGH_SPEED, channel=3, timer 0, duty 0}. Timer: 12-bit, 19500 Hz, clk auto. Colour order: fade helper 0x401392fc is called (site 0x40139545) with four consecutive u16 colour fields → channels 0,1,2,3; colour struct/JSON order is r,g,b,w → ch3 = W. | pin: high; W assignment: **med** |
| 5 | **LEDC ch0 — red** | out (PWM) | ch struct 0 @0x3ffbf658 = {gpio=5, HIGH_SPEED, ch0, timer0}. Duty = value>>5 (full scale). Shutdown/brownout handler fn 0x400e2b20 drives 5 and 18 low. | pin: high; R: med |
| 12 | (SD D2 in 4-bit mode) — **not used**; card is mounted 1-bit | — | width=1 in slot config; no pull-up set on 12/13/4. | high (unused) |
| 13 | **I2C1 SDA** (400 kHz). Bus 1 = the devices that NAK on the Rest (0x01, 0x4C), believed Rest+ battery gauge/charger; audio amp init also goes through the I2C task. During boot hw-detect it is briefly a LOW_SPEED LEDC ch1 output and a pulled-up input (Rest vs Rest+ probe). | I/O | `i2c_task_init` 0x401c5260…: sda=13, scl=23, master, 400 kHz; site 0x401c5287. `hal_riot_check_i2c_pins` fn 0x4013819c: `gpio_config` input+pull-up on masks 1<<13, 1<<32, 1<<23. `hal_check_riot_hardware` fn 0x401382f8 stack `ledc_channel_config` {gpio=13, LOW_SPEED, ch1} site 0x401385dd. Shutdown: `gpio_reset_pin(13)` site 0x401c5071. | high |
| 14 | **SDMMC CLK** | out | see GPIO2. Pull-up site 0x4010e224. | high |
| 15 | **SDMMC CMD** | I/O | see GPIO2. Pull-up site 0x4010e22b. | high |
| 18 | **LEDC ch1 — green** | out (PWM) | ch struct 1 @0x3ffbf67c = {gpio=18, HIGH_SPEED, ch1}. Duty = value*3>>7 (75 % of red's scale — looks like green white-balance). | pin: high; G: med |
| 19 | **LEDC ch2 — blue** | out (PWM) | ch struct 2 @0x3ffbf6a0 = {gpio=19, HIGH_SPEED, ch2}. Duty = value>>6. | pin: high; B: med |
| 21 | **I2S DOUT** (audio data to amp) | out | `audio_driver_i2s.c` `_install` fn 0x40104ea8: `i2s_new_channel` (site 0x40104f32) then `i2s_std_config_t` on stack: clk {rate, src=PLL_F160M(6), mclk×256, bclk_div 8}, slot {16-bit, ws_width 16, msb_right=1}, gpio {mclk=-1, bclk=26, ws=25, dout=21, din=-1}; `i2s_channel_init_std_mode` site 0x40104fbf → 0x4019db08. The two -1 values land exactly on mclk/din, confirming the layout. | high |
| 22 | **I2C0 SCL** | out | see GPIO0; `gpio_reset_pin(22)` site 0x401c500b at shutdown. | high |
| 23 | **I2C1 SCL** | out | see GPIO13; `gpio_reset_pin(23)` site 0x401c5069. Also probed as pulled-up input in `hal_riot_check_i2c_pins`. | high |
| 25 | **I2S WS / LRCK** | out | see GPIO21 (ws=25). Not used as DAC1. | high |
| 26 | **I2S BCLK** (this is the pin found on the 2×6 header) | out | see GPIO21 (bclk=26). No `dac_*` functions exist in the image; GPIO26 is a bit clock, not DAC2 output. | high |
| 27 | **UART1 TX → TM1652 display DIN** (19200 baud, 8 data, odd parity, 1 stop) | out | `hal_check_riot_hardware` fn 0x401382f8: `uart_config_t` on stack @a1+196: baud 75<<8=19200, data_bits=3 (8), parity=3 (ODD), stop=1, flow 0, src clk 4; `uart_param_config(1,…)` site 0x40138557; `uart_set_pin(1, tx=27, rx=-1, rts=-1, cts=-1)` site 0x40138564; `uart_driver_install(1,256,256,…)` site 0x40138575; then `uart_write_bytes(1, 0x3f485ebc, 6)` + `(1, 0x3f485ec3, 2)`. Runtime writers: fn 0x40137414 builds `0x08` + 4 segment bytes (TM1652 data cmd), fn 0x4013703c sends `0x18` + brightness (display-control cmd), both via `uart_write_bytes(1,…)`. | high |
| 32 | Boot hw-detect: pulled-up input, then LOW_SPEED LEDC ch2 output; driven low (`gpio_set_level(32,0)`) in a power-off/RTC path fn 0x40132d4c. Purpose unknown (Rest+-related probe?). | I/O | fn 0x4013819c mask 1<<32 input pull-up; fn 0x401382f8 stack `ledc_channel_config` {gpio=32, LOW_SPEED, ch2} site 0x401385e3; `ledc_set_duty_with_hpoint(LOW_SPEED, ch2/ch1)` in fn 0x40138c00; site 0x40132d83. | low (role) |
| 33 | **TOUCH input** — output/IRQ of the SGL8022K (U5), input with pull-up | in | fn 0x401382f8 site 0x401384ba: helper 0x401c4118(pin=33, pull=0→pull-up) tagged "Failed to configure TOUCH GPIO input". | high |
| 34 | **AW9110B expander INT** (neg-edge, floating; input-only pad, needs external pull-up). Buttons/touch events arrive via the expander interrupt. | in | `gpioe_config_interrupt` fn 0x401c5de0 site 0x401c5e2a: helper 0x401c41a0(pin=34, intr=2 NEGEDGE, pull=3 floating, isr, arg) → `gpio_install_isr_service` + `gpio_isr_handler_add` (0x400e3a2c). Only ISR handler registration in the image. | high |
| 35 | **ADC1 ch7 — hardware-ID sense** (read while ID_OUT expander pin toggles) | in (analog) | fn 0x401382f8: `adc1_config_width(12)`, cali (atten 3, 1100 mV), `adc1_config_channel_atten(7,3)` site 0x40138602, `adc1_get_raw(7)` loops 0x40138610/0x40138625 around `_enable_id_out(0/1)` (0x40137fec). Explains the expected "input-only pad has no internal PU" warnings. | high |
| 36 | **"CONNECT" input** (floating; input-only pad) — probably base/charger-connect detect | in | fn 0x401382f8 site 0x401384e2: helper 0x401c4118(pin=36, pull=3 floating) tagged "Failed to configure CONNECT GPIO input". | high (pin) / med (meaning) |
| 39 | **ADC1 ch3 — second analog sense** (hw version / battery?) | in (analog) | fn 0x401382f8 site 0x40138737 `adc1_config_channel_atten(3,3)`, 0x4013873c `adc1_get_raw(3)`. | high (pin) / low (meaning) |
| 6,7,8,9,10,11,16,17 | SPI flash / PSRAM (WROVER-E internal) | — | module-internal; not touched by app. | n/a |

Pins with **no app reference found**: 12, 20 (n/a on ESP32), 24 (n/a), 28-31 (n/a), 37, 38.
No `dac_output_*`/`dac_continuous` code exists in the image; audio is I2S.

## Off-chip GPIO (AW9110B expander, I2C0 @0x58, 10 outputs OUT0-OUT9)

The firmware's "GPIOE" layer (`gpioe_get_device(0)` 0x401c5e70, `gpioe_set_level(dev,pin,level)`
0x401c5d84, read-back 0x401c5dbc) drives these. Pin numbers are the `pin` argument.

| Expander pin | Function | Evidence | Conf. |
|---|---|---|---|
| OUT0 | **LED enable** (boost/U1 enable; nothing lights without it) | `hal_enable_leds` fn 0x401388ac: `gpioe_set_level(dev, 0, level)` site 0x4013896b, tag "LED Enable pin successfully changed" | med |
| OUT1 | **SD card power enable** (off path writes level 1 → looks active-low, e.g. P-FET) | `_set_enabled` fn 0x4010de70: off → `gpioe_set_level(dev,1,1)` site 0x4010dec5 + read-back; on path 0x4010df10 | med (pin) / low (polarity) |
| OUT9 | **Touch-controller (SGL8022K) enable** | `hal_enable_touch_controller` fn 0x40138a44: `movi a11,9` at 0x40138adc before the write, tag "touch controller enable pin" | med |
| ? | ID_OUT (drives the hw-ID divider read on GPIO35) | `_enable_id_out` fn 0x40137fec; pin arg not recovered | low |
| inputs | buttons S1-S5 are read through the expander (interrupt on GPIO34, "GPIOE read callback") | fn 0x40137fa0 "Failed to get GPIOE device on GPIOE read callback" | med |

## Method & caveats

- Located IDF driver functions by their `__func__` strings (ESP_RETURN_ON_FALSE loads them with
  `l32r`), scanned the code segments for `call8` (±512 KB, `byte0 & 0x3f == 0x25`) and
  `l32r`-literal (`callx8`) references to find app call sites, then read `movi`/`s32i`
  immediates for the argument registers/stack structs at each site (r2 `pd`, no `aaa`).
- LEDC channel structs and the I2C/SD host structs are static initialised data in the DRAM/rodata
  segments, so their values were read directly from the image (not from code) — the strongest
  evidence in this table.
- Struct layouts assumed from ESP-IDF v5.5 headers (`ledc_channel_config_t` 36 B,
  `i2c_config_t`, `uart_config_t`, `i2s_std_config_t` with `bclk_div`, `sdmmc_slot_config_t`
  56 B). The I2S layout is self-validated by the -1 sentinels.
- Colour→channel order (R=5, G=18, B=19, W=4) is inferred from the fade helper receiving four
  consecutive u16 fields in colour-struct order plus the per-channel scaling; it was not traced
  to a named field. Trivial to verify on hardware.
- GPIO0 is *both* I2C0 SDA and the boot-strap pin: for serial download hold it low at power-up
  (the I2C pull-up is weak); the stock firmware deliberately drives it high before rebooting.
- The stock firmware's function entries were located heuristically (`entry a1,N` byte pattern);
  every fn address above was cross-checked by r2 disassembly.

## For ESPHome

- **LED (RGB + white), `ledc` outputs**: R=GPIO5, G=GPIO18, B=GPIO19, W=GPIO4, 19.5 kHz, 12-bit.
  Plus **LED enable on AW9110B OUT0** (I2C0, addr 0x58) — needs a small custom I2C component
  (AW9110B: write IO config / OUT4-9 mode registers, then set OUT0 high).
- **Audio**: `i2s_audio` with `i2s_bclk_pin: 26`, `i2s_lrclk_pin: 25`, `i2s_dout_pin: 21`,
  no MCLK. The amp is configured over I2C by the stock i2c task ("Audio amp init failed… PLL
  lock failed"), so the NS4188-marked U2 is probably an I2S-input amp with I2C control on bus 1
  (or the enable is another expander pin). No ESP-GPIO amp-enable/mute call was found.
- **Display**: TM1652 on **GPIO27** via UART1 TX, 19200 8O1, protocol: `0x08 d1 d2 d3 d4`
  (segments) and `0x18 brightness`. ESPHome has no TM1652 component — a `uart` write custom
  component is enough.
- **SD**: SDMMC slot 1, 1-bit: CLK=14, CMD=15, D0=2, 40 MHz; power via AW9110B OUT1 (polarity
  to confirm). D1-D3 (4/12/13) are used elsewhere — keep 1-bit.
- **Buttons / touch**: SGL8022K output → GPIO33 (input, pull-up). Buttons S1-S5 are read through
  the AW9110B (interrupt on GPIO34, falling edge, external pull-up). Touch IC enable = AW9110B OUT9.
- **I2C**: bus 0 SDA=0 / SCL=22 (expander 0x58, DA213 accel); bus 1 SDA=13 / SCL=23 (Rest+ gauge/
  charger at 0x01/0x4C, absent on the Rest; amp?). Both 400 kHz, external pull-ups.
- **Analog**: GPIO35 (ADC1_CH7) hw-ID sense, GPIO39 (ADC1_CH3) unknown sense; GPIO36 "CONNECT".
- **Console**: UART0 GPIO1/GPIO3, 115200.

## Confirm with the RP2040 logic analyzer

1. Colour order of LEDC pins 5/18/19/4 (set pure red/green/blue/white from the app, watch PWM).
2. AW9110B pin roles: OUT0 = LED enable, OUT1 = SD power (and its polarity), OUT9 = touch enable,
   ID_OUT pin; sniff I2C0 (GPIO0/22) at boot.
3. GPIO32: what it drives (only seen in hw-detect PWM and a power-off `set_level(32,0)`).
4. GPIO36 "CONNECT" and GPIO39 ADC: what they sense.
5. Audio amp control: sniff I2C1 (GPIO13/23) for the amp init sequence to identify the chip and
   address; confirm no separate mute/enable line.
6. TM1652: scope GPIO27 for the 19200 8O1 frames (`0x08 …`, `0x18 …`) to confirm.
7. Confirm I2C1 SCL is 23 (vs the GPIO32 alt probed at boot) on the Rest (non-Plus) board.

## Corrections from the full expander/button trace (see notes/hardware-details.md — authoritative)
- **There is NO I2C bus 1 on the plain Rest.** GPIO13/23/32 are a **low-speed LEDC group** (171 Hz) on the Rest; the I2C1 bus + the 0x01/0x4C devices exist only on the Rest+. (Corrects the earlier "I2C1 = GPIO13/23" line.)
- **AW9110B OUT1 (SD power) is ACTIVE-HIGH** (drive high = on). (Corrects the earlier "active-low?".)
- Full AW9110B map: OUT0=LED/boost enable, OUT1=SD power, OUT2=amp, OUT3=ID_OUT, OUT4-8=5 button inputs (active-low, INT→GPIO34), OUT9=touch-IC enable. Buttons: OUT5/OUT8=brightness pair, OUT4/OUT7=volume pair, OUT6=nightlight; GPIO33=touch top (active-high), GPIO36=connect/BT (active-low). All enables active-high (level enum 1=LOW/2=HIGH, callers pass enable+1).

## Audit corrections (notes/audit.md — independent re-derivation, 2026-09-27)
- **GPIO33 (touch out) is configured INPUT + PULL-DOWN**, not pull-up (helper 0x401c4118 → pull_down_en). Active-high.
- **GPIO36 = the power/connect button** and the **deep-sleep wake source**: state_shutdown loads a ULP program (38 words @0x3f485cb3) that averages 4× ADC1_CH0 (GPIO36) samples and wakes when < 666 (~0.5 V), thresholds in RTC_SLOW_MEM[35/36]; `esp_sleep_enable_ulp_wakeup`. Also digital button 7 (2 s hold → BT).
- **GPIO12** is in the map after all: `rtc_gpio_isolate(0,2,12,15,36)` before sleep, `rtc_gpio_hold_dis` at boot (SD D2 pad on slot 1; unused in 1-bit mode).
- **Stock LED duty ceilings** (fade helper 0x401392fc): R(5) = v>>5 → 50 %, G(18) = v*3>>7 → 37.5 %, B(19) = v>>6 → 25 %, W(4) = v>>6 → 25 % of 12-bit. ESPHome max_power set to exactly these.
- Full app-level GPIO census: 0,1,3,2,4,5,12,13,14,15,18,19,21,22,23,25,26,27,32,33,34,35,36,39. No rmt/dac/touch_pad/spi/pcnt/twai/mcpwm/adc2/sdspi APIs in the image.
- Colour→channel order (R/G/B) COULD NOT be verified statically (chain through fn 0x40139748 unresolved) — confirm on hardware at ≤25 % brightness.

## CONFIRMED ON HARDWARE (2026-10-01, ESPHome light test)
Colour→pin order verified by eye under ESPHome: **GPIO5 = red, GPIO18 = green, GPIO19 = blue, GPIO4 = warm-white** (the white LEDs are separate emitters from the RGB ones). AW9110B **OUT0 = LED power enable** confirmed (LEDs light only with it asserted). I2C0 scan under ESPHome: 0x58 (AW9110B) and 0x27 (DA213). Note: in ESPHome an `rgbw` light commanded with RGB = (0,0,0) and white = 1 lights the RGB LEDs too unless `color_brightness` is 0.
- **Buttons + clock confirmed on hardware (2026-10-01):** pressing each physical button under ESPHome (50 ms poll of AW9110B INPUT_P0): brightness pair = **OUT5 + OUT8**, volume pair = **OUT4 + OUT7**, nightlight = **OUT6**, connect (two arrows) = **GPIO36** — all exactly as derived from the firmware. Up/down within each pair still to be assigned (needs the cover on). **TM1652 clock works** from ESPHome over UART1 TX GPIO27 @19200 8O1 using the decoded frames (`08 d1 d2 d3 d4 grid5`, `18 <brightness>`): shows `----` until SNTP time is valid, then 12 h time with colon.
