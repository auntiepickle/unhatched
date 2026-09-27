# Hardware details — AW9110B pin map, buttons, LED topology, touch (fw 7.1.641)

> **READ THE CORRECTIONS FIRST.** GPIO33 is INPUT + PULL-**DOWN** (body says pull-up); GPIO32-low = panic hook only; the Rest's user power-off does not deep-sleep (see notes/recovery-reset.md); analysis/segments.txt offsets ARE correct for the .bin (§7's 'stale' note applies only to the ELF). Independent review: notes/review-2.md (CLEAN).


Static RE of `analysis/riot.elf` (stock Hatch Rest 2nd gen "RIoT" app image). Nothing measured on
hardware yet. Addresses are image vaddrs; "fn" = `entry` of a function, "site" = the instruction.
Companion to `notes/gpio-map.md` and `notes/audio-init.md`; **where this file differs from
gpio-map.md, this file wins** (corrections are listed in §7).

Boot log on this unit (`extracted/Debug-1.lines`): `hal_riot_check_i2c_pins: RIoT Hardware found`
(hw type 1, not the Plus), `GPIO expander initialized at address 0xB0 on port 0`, `HW v7.0.0`.

## 1. AW9110B GPIO expander (I2C0 SDA=GPIO0 / SCL=GPIO22, 8-bit addr 0xB0 = 7-bit 0x58)

### 1.1 How the config was recovered

- `hal_check_riot_hardware` (fn 0x401382f8) calls `gpioe_init_device(0)` (fn 0x401c602c, site
  0x40138497). That fn builds the `gpioe_config_t` on the stack: `name = 0` (AW9110B; 1 would be
  AW9523B), `port = 0`, `addr = 0xB0` (`movi a8,-80; s8i a8,a1,9` @0x401c6080), `pin_count = 10`
  (`s8i @+76`), `use_interrupt = 1` (`s32i @+80`), and **memcpy's the 10-entry pin table from rodata
  0x3f4a800c** (`l32r a11,0x4018deb8` → 0x3f4a800c, 64 bytes, site 0x401c604d) into `cfg+12`.
- Pin table at 0x3f4a800c (u32 × 10, verified by reading the ELF at the correct file offset):
  `[1, 1, 1, 1, 0, 0, 0, 0, 0, 1]` for OUT0..OUT9.
- `gpioe_aw9110b_config_pins(dev, cfg[10], n==10)` (fn 0x401c60e8) interprets each entry as
  `0 = INPUT`, `1 = OUTPUT (initial low)`, `2 = OUTPUT (initial high)` and does, in order
  (I2C helpers: read = 0x401c5874 `i2c_device_read_reg_with_event`, write = 0x401c577c):
  1. read regs **0x04..0x05** (CONFIG_P0/P1, 2 bytes, site 0x401c6129) → for entries 4..9 set bit
     `i-4` of CONFIG_P0 when entry==0 (input) else clear it (loop 0x401c613f; clear path
     0x401c61b8); for entries 0..3 same on CONFIG_P1 (loop 0x401c6166); write back 2 bytes
     (site 0x401c6193).
  2. read regs **0x02..0x03** (OUTPUT_P0/P1, site 0x401c61eb) → set bit when entry==2, clear
     otherwise (loops 0x401c61fe / 0x401c6229); write back (site 0x401c6258).
  3. read regs **0x06..0x07** (INT_P0/P1, site 0x401c6276) → **clear** the bit for every entry==0
     (interrupt enabled for inputs; loop 0x401c6289 and the `and -2/-3/-5/-9` chain
     0x401c62b1..0x401c62d9); write back (site 0x401c6305).
  4. read reg **0x11** (CTL, site 0x401c631d) → `|= 0x10` (GPOMD: OUT4..OUT9 **push-pull**),
     write back (site 0x401c633a). Error string "Failed to set AW9110B OUT4-OUT9 output mode".
  Nothing else is written: no soft reset (0x7F), GPMD 0x12/0x13 (GPIO vs LED mode) left at
  power-on default, no dimming registers.
- Pin index → register bit: table at 0x3f4a80d8 (u16 × 10, used by `gpioe_aw9110b_set_level`
  fn 0x401c63d0 @0x401c641d and get_level fn 0x401c6450): OUT0..OUT3 = `0x100,0x200,0x400,0x800`
  (= P1 bits 0..3, i.e. reg 0x03 / 0x05 / 0x01), OUT4..OUT9 = `0x01..0x20` (= P0 bits 0..5, reg
  0x02 / 0x04 / 0x00).
- `gpioe_set_level(dev, pin, level)` (fn 0x401c5d84 → 0x401c63d0): level is an enum
  **1 = LOW, 2 = HIGH** (0 rejected: "Tried to set an output pin state to INPUT"). It
  read-modify-writes the 16-bit OUTPUT pair (reg 0x02, 2 bytes): `bnei a4,1` @0x401c642c → level 1
  clears the bit, otherwise sets it. All HAL callers pass `level = enable + 1`, so
  **enable == HIGH** for every output below.

### 1.2 Resulting register image after init

| reg | value written | meaning |
|---|---|---|
| 0x04 CONFIG_P0 | `(rd & ~0x3F) \| 0x1F` = 0x1F | OUT4..OUT8 inputs, OUT9 output |
| 0x05 CONFIG_P1 | `rd & ~0x0F` = 0x00 (low nibble) | OUT0..OUT3 outputs |
| 0x02 OUTPUT_P0 | `rd & ~0x3F` | all outputs low |
| 0x03 OUTPUT_P1 | `rd & ~0x0F` | all outputs low |
| 0x06 INT_P0 | `rd & ~0x1F` | INT enabled on OUT4..OUT8 (0 = enabled) |
| 0x07 INT_P1 | unchanged | — |
| 0x11 CTL | `rd \| 0x10` | OUT4..OUT9 push-pull (OUT0..3 are always push-pull) |

### 1.3 Pin map

| Pin | Dir (init) | Role | Polarity | Evidence | Conf. |
|---|---|---|---|---|---|
| OUT0 (P1.0) | out, low | **LED enable** (boost U1 / LED rail) | HIGH = on | `hal_enable_leds` fn 0x401388ac: `movi.n a11,0; addi.n a12,a2,1` @0x40138964..66 → `gpioe_set_level(dev,0,en+1)` site 0x4013896b; log "LED Enable pin successfully changed" | high |
| OUT1 (P1.1) | out, low | **SD card power enable** | HIGH = on | SD `_set_enabled` fn 0x4010de70: off → `movi a12,1; movi.n a11,1` @0x4010debb/be → level 1 (LOW), on → `movi.n a12,2` @0x4010df10 (HIGH) | high (corrects gpio-map's "looks active-low") |
| OUT2 (P1.2) | out, low | **Audio amp enable** | HIGH = on | audio_amp `_set_enabled` fn 0x40104ae4 (see audio-init.md) | high |
| OUT3 (P1.3) | out, low | **ID_OUT** — drives the hardware-ID divider read by ADC1_CH7 (GPIO35) | HIGH = on | `_enable_id_out` fn 0x40137fec: `addi.n a12,a2,1; movi.n a11,3` @0x40138101/03 → `gpioe_set_level` site 0x4013810e; toggled off/on/off in hal_check sites 0x4013860a/22/37 around `adc1_get_raw(7)` | high |
| OUT4 (P0.0) | **in**, INT | Button → logical **button 4** | active LOW | mask builder fn 0x40138b84: `!(INPUT_P0 & 1)` → mask bit0 @0x40138b9d..a3; decoder fn 0x40137b2c bit0 → button 4 (`movi.n a8,4` @0x40137bae) | high |
| OUT5 (P0.1) | in, INT | Button → **button 1** | active LOW | `bbsi a9,1` @0x40138bac → mask bit2 (value 4); decoder bit2 → button 1 (`movi.n a8,1` @0x40137c1e) | high |
| OUT6 (P0.2) | in, INT | Button → **button 9** ("Nightlight button") | active LOW | `bbsi a9,2` @0x40138bba → mask bit4 (16); decoder bit4 → button 9 (`movi.n a8,9` @0x40137c8e) | high |
| OUT7 (P0.3) | in, INT | Button → **button 3** | active LOW | `bbsi a9,3` @0x40138bc8 → mask bit1 (2); decoder bit1 → button 3 (`movi.n a8,3` @0x40137be6) | high |
| OUT8 (P0.4) | in, INT | Button → **button 2** | active LOW | `bbsi a8,4` @0x40138bd6 → mask bit3 (8); decoder bit3 → button 2 (`movi.n a8,2` @0x40137c56) | high |
| OUT9 (P0.5) | out, low | **Touch controller (SGL8022K) enable** | HIGH = on | `hal_enable_touch_controller` fn 0x40138a44: `addi.n a12,a6,1; movi a11,9` @0x40138ada/dc → `gpioe_set_level` site 0x40138ae2; boot log "Turning touch controller on..." | high |

Bus 0 also hosts the DA213 accelerometer (see audio-init.md §1). The AW9110B `INT` pin goes to
**GPIO34** (see §2.1).

## 2. Buttons

### 2.1 Signal path

1. **Expander interrupt**: `gpioe_config_interrupt` (fn 0x401c5de0, called from hal_check site
   0x401386f7 with `isr = 0x40085df0, arg = 0`) first reads the input registers to clear a pending
   INT, then `0x401c41a0(pin=34, intr=2 NEGEDGE, pull=3 floating, isr, arg)` → `gpio_config` +
   `gpio_install_isr_service` + `gpio_isr_handler_add` (site 0x401c4233). This is the **only**
   GPIO ISR registration in the image.
2. **ISR** 0x40085df0 (IRAM): `gpioe_get_device(0)` → `0x401c5d60(dev, cb=0x40137fa0, from_isr=1)`
   → `gpioe_aw9110b` async read (fn 0x401c6390): I2C job "read reg **0x00**, 2 bytes" into
   `dev+12/13` with completion callback.
3. **Callback** `hal_i2c_rx_callback` (fn 0x40137fa0; name string 0x3f485f3d): on a successful
   read-job event it copies `dev+12` (= INPUT_P0, OUT4..OUT9 levels) to the global byte
   **0x3ffd8823** (`s8i a9,a8,0` @0x40137fcb). hal_check also seeds this byte once at init
   (`gpioe_read_reg(dev, 0x00, 0x3ffd8823, 1)` site 0x401386b1).
4. **Poll**: a "subtask scheduler" table in rodata (0x3f4821f0, entries `{init_fn, poll_fn, id,
   period}`) has `{0x40137acc, 0x40137b2c, 7, 30}` → the button poll fn 0x40137b2c runs every
   **30 ms** (scheduler fn 0x40118414 loads the period @0x4011843d; unit consistent with the
   `1000`-based tick math @0x4011844d). The init fn 0x40137acc reads the mask once and calls
   `hal_enable_touch_controller(1)` (site 0x40137adf).
5. **Mask builder** fn 0x40138b84 (only if `0x3ffd882a == 0xB0`, i.e. expander found) returns a
   bit mask:

   | mask bit | source | active | logical button |
   |---|---|---|---|
   | 0 | OUT4 (INPUT_P0.0) | low | 4 |
   | 1 | OUT7 (P0.3) | low | 3 |
   | 2 | OUT5 (P0.1) | low | 1 |
   | 3 | OUT8 (P0.4) | low | 2 |
   | 4 | OUT6 (P0.2) | low | 9 |
   | 5 | **GPIO36 "CONNECT"** (`gpio_get_level(36)==0`, site 0x40138bf0) | low | 7 |
   | 6 | **GPIO33 TOUCH** (`gpio_get_level(33)!=0`, site 0x40138be1) | **high** | 5 |
   | 7..10 | never set on this hardware | — | 11, 8, 13, 14 (other Hatch products) |

6. **Decoder** fn 0x40137b2c: per bit, compares with the previous sample (globals 0x3ffd87e8..)
   and on change posts `{button, action}` (action 1 = press, 0 = release) to queue **0x3ffd8780**
   (`xQueueSend` sites 0x40137bb6 … 0x40137e15). Log "received button: 5, action: 1".
7. **Consumer** `butt_task_main` (fn 0x401362a4, `Touch_Buttons/Button_handler.c`):
   `xQueueReceive(0x3ffd8780, …, 20 ticks)` @0x40136356, keeps a 16-entry
   `{state, timestamp}` array at 0x3ffd86fc, applies the toddler-lock mask via `butt_not_masked`
   (fn 0x401361ac, log "button = %d, meta_buttonMask.buttons = 0x%04X").

### 2.2 Logical buttons on the Rest (hw type 1)

| Button # | Physical source | Action in `butt_task_main` | Evidence | Conf. |
|---|---|---|---|---|
| 5 | **Touch top (SGL8022K → GPIO33)** | release after a tap < ~1 s → "Restore/Riot button press" → `riot_button_press` (advance routine step / favourites). Held ≥ 1 s (0x3e8 ms) while active → "Shutting down due to long press on button 5" → power-off fn 0x40136240 | sites 0x40136d48..0x40136dd9, 0x401365a0..0x401365f8; log lines 226-242 | high |
| 9 | expander **OUT6** | "Nightlight button pressed/released" (nightlight toggle path 0x4013665d / 0x40136d08); "butt #%lu timed out" after 20 s (0x4e20) | 0x4013657e, 0x401366cf, 0x40136b6b | high (mapping) / med (meaning) |
| 1, 2 | expander **OUT5**, **OUT8** | pair handled by fn 0x40132f50(arg): button 1 → arg 1 (fn 0x401337b8), button 2 → arg 0 (fn 0x401337c4); the handler adjusts the current colour/intensity (calls 0x4013a808 `do_color_series_transition` helpers and the LED update 0x40139e20) → **brightness up / down** | 0x401363bc..0x40136541, 0x401363b4..0x40136a78 | med (up/down direction not proven) |
| 3, 4 | expander **OUT7**, **OUT4** | pair handled by fn 0x40133858(arg) → `update_volume` ("adj volume to: %u"): button 3 → arg 0 (fn 0x401339b4), button 4 → arg 1 (fn 0x401339a8) → **volume down / up** | 0x401363d2..0x40136532, 0x401363ca..0x40136552; string 0x3f41922c | med (direction) |
| 7 | **GPIO36 "CONNECT"** (active low) | only acts on a ≥ 2 s (0x7d0 ms) hold → "BT triggered" → downloader stop (0x4010c9b8), display " ON ", 0x4010348c(1) — looks like Bluetooth pairing / setup mode | 0x40136890..0x4013689e, 0x40136b9d..0x40136bfa | med (path) / low (what CONNECT physically is) |
| 11, 12, 13, 14, 8 | not produced on this hardware | swap / restore-specific | — | n/a |

So: **5 physical back buttons = expander OUT4..OUT8** (S1..S5 on the board), the **top touch = GPIO33**, and one extra active-low input on GPIO36. Which silkscreen switch is which expander pin was not recoverable from firmware — a meter from each switch to U4 (AW9110B) pins settles it.

Boot line `butt_not_masked: button = 9, meta_buttonMask.buttons = 0x0000` is just the first
`butt_not_masked(9)` check in the task loop (site 0x40136580), not a press.

## 3. LED topology

- **Four global LEDC channels, not addressable.** Static structs verified in DRAM (correct file
  offsets): `ledc_timer_config_t` @0x3ffbf6e8 = `{HIGH_SPEED, 12-bit, timer0, 19500 Hz, clk auto}`;
  channels @0x3ffbf658/67c/6a0/6c4 = `{gpio 5, ch0}`, `{gpio 18, ch1}`, `{gpio 19, ch2}`,
  `{gpio 4, ch3}` (all HIGH_SPEED, timer0, duty 0). Colour order R=5, G=18, B=19, W=4 as in
  gpio-map.md (med).
- **No addressable-LED driver in the image**: no `rmt`, `led_strip`, `ws2812`, `sk68`, `apa10x`,
  `neopixel`, `spi_master`/`spi_device` strings; the only SPI string is IDF's `SPI3` periph name.
  All 8 RGB LEDs (D1–D8) share the three R/G/B PWM lines via the boost U1 + Q2–Q8, all 12 white
  LEDs (W1–W12) share the W channel.
- **LED rail enable = AW9110B OUT0** (§1.3). Nothing lights without it; `hal_enable_leds` is called
  from `LED_task_main` (site 0x4013a08b) and the routine/state code (13 call sites).
- Shutdown paths: fn 0x400e2b20 (brownout/reset hook) drives GPIO 5/18/19/4 low; fn 0x40132d4c
  (deep-sleep/power-off prep) clears GPIO_ENABLE bits 4/5/18/19, pulls them up via IO_MUX and
  drives GPIO32 low.

### 3.1 Second, low-speed LEDC group (new finding)

`hal_check_riot_hardware` configures, **only when hw type == 1 (this Rest)** (`beqi a8,1`
@0x401385c4), a `LOW_SPEED` timer `{12-bit, timer0, 171 Hz}` (struct @a1+228, fills
0x40138327..0x4013833f) and three channels with initial duty 0x800 (50 %):

| LS channel | GPIO | struct | runtime use |
|---|---|---|---|
| ch0 | **23** | a1+160 (`movi.n a8,23` @0x40138354) | never changed after init |
| ch1 | **13** | a1+124 (`movi.n a8,13` @0x40138382) | "indicator 0": fn 0x40138c00(idx 0, level) → `ledc_set_duty/update_duty(LOW, ch1)` sites 0x40138c6e/75 |
| ch2 | **32** | a1+88 (`movi.n a8,32` @0x401383b1) | "indicator 2": fn 0x40138c00(idx 2, level) → ch2, sites 0x40138c52/59 |

Levels: 0 → 0x800 (50 %), 1 → 0x1000 (100 %), 2 → 0 (off). They are set from the poll fn
0x40137b2c when a type-2 message arrives on the display queue 0x3ffd881c (bits 0/4 → idx 0,
1/5 → idx 1 (no output on this hw), 2/6 → idx 2; sites 0x40137f20/3d/52). The only producer
found is the factory self-test command `TLL%2lx` (fn 0x40119a24; sibling commands `TLC…` clock
digits and `TLR` = TM1652 `set_segment_brightness`), so these are **"LED level" outputs, most
likely indicator/backlight LEDs of the display module**. Physical function unconfirmed. In the
hw probe (`hal_riot_check_i2c_pins` fn 0x4013819c) GPIO13/32/23 are read as pulled-up inputs and
**all read low** on RIoT hardware (0x40138253..59) — consistent with LED/transistor loads, not
with an I2C bus.

## 4. Touch (SGL8022K, U5)

- Output → **GPIO33**, configured as input with pull-up by `0x401c4118(33, pull=1)` (site
  0x401384bd, error tag "Failed to configure TOUCH GPIO input"). It is **polled** (every 30 ms via
  the mask builder, `gpio_get_level(33)` site 0x40138be1), **not** interrupt-driven. Level HIGH =
  touched → logical button 5 (§2.2).
- Enable → **AW9110B OUT9**, HIGH = on (§1.3); turned on ~1.6 s after boot
  (`hal_enable_touch_controller: Turning touch controller on...`), retried on failure
  ("Trying again to enable touch controller...").
- **Second channel**: none. GPIO33 is the only pin read for touch; the SGL8022K's other channel
  output (if bonded) is not connected to anything the firmware reads.
- ESP32 **internal touch-sensor** code is present (`touch_hal_config_controller` fn 0x4013ea14
  programs `SENS_SAR_TOUCH_THRES*` at 0x3ff48850+, driven by the shadow's
  `"touch":{flags,poll_rate_hz,…}` struct at 0x3ffbf700) but is gated on `flags != 0`
  (`l8ui a8,0x3ffbf700+36; beqz` @0x4013eb56) and only reached from the deep-sleep wake-up setup
  fn 0x400e110e. The shadow reports all-zero touch flags on this unit → **not used**.

## 5. Other GPIOs (resolving gpio-map.md's open items)

| GPIO | Finding | Evidence | Conf. |
|---|---|---|---|
| 13 | **Not I2C1 SDA on the Rest.** `i2c_task_init` (fn 0x401c51a4) configures port 1 (sda 13 / scl 23) only when `hw_type == 2` (RIoT Plus): `callx8 0x40138ce0; beqi a10,2,0x401c5260; j 0x401c52f9` @0x401c5257..5d. On hw type 1 GPIO13 is LEDC LOW_SPEED ch1 (§3.1). The `I2C Driver 1 uninstalled` log line comes from the pre-probe init, where hal_check provisionally sets type 2 (`movi.n a8,2; s32i a8,[0x3ffd8824]` @0x401383bf) and probes both buses. | high |
| 23 | Same: LEDC LOW_SPEED ch0 at 50 % on the Rest, not I2C1 SCL. | §3.1 | high |
| 32 | LEDC LOW_SPEED ch2 "indicator 2" (§3.1); driven low in the power-off prep fn 0x40132d4c (site 0x40132d83). Probed as pulled-up input at boot (reads low). | | high (usage) / low (what it lights) |
| 33 | Touch output, polled input with pull-up. | §4 | high |
| 34 | AW9110B INT, falling edge, floating (external pull-up on the board). | §2.1 | high |
| 35 | ADC1_CH7 hardware-ID sense: raw read with ID_OUT (OUT3) off and on (loops 0x40138610/25 until stable), both converted with `esp_adc_cal_raw_to_voltage` (0x401d3bb4) and fed to fn 0x401d58c4(mv_off, mv_on) → packed HW version bytes (7.0.0) stored at 0x3ffbdec0+17..19 by `hal_update_hardware` fn 0x40138840. | high |
| 36 | "CONNECT": floating input, only reader is the mask builder (`gpio_get_level(36)`, site 0x40138bf0), active LOW → logical button 7 → 2 s hold → "BT triggered". No power-task or charger code reads it. On this board it is either an unpopulated/hidden button or a base-connector detect line; firmware treats it as a button. | med |
| 39 | ADC1_CH3 is read **only in the RIoT-Plus branch** (0x4013871c..0x4013873c, jumped to when hw type != 1); the type-1 path jumps past it (`j 0x401386d9` @0x4013865e). **Unused on the Rest.** | high |
| 0 | Besides I2C0 SDA: driven output-high before reboot (fn 0x40133238 sites 0x401333a2/a9). | high |

GPIO census (all `gpio_set_level`/`gpio_get_level`/`gpio_set_direction`/`gpio_config` call sites
with their immediates, scratch output `gpio_sites.txt`): app-level pins touched are 0, 2, 4, 5,
13, 14, 15, 18, 19, 22, 23, 32, 33, 34, 36 only; everything else is inside IDF drivers.

## 6. For ESPHome

- **AW9110B custom component (I2C bus 0: SDA GPIO0, SCL GPIO22, 400 kHz, addr 0x58)** — init:
  `0x04 = 0x1F`, `0x05 = 0x00` (or RMW as in §1.2), `0x02 = 0x00`, `0x03 = 0x00`,
  `0x06 &= ~0x1F`, `0x11 |= 0x10`. Outputs (reg 0x03 bits): b0 LED enable, b1 SD power, b2 amp
  enable, b3 ID_OUT (leave 0); reg 0x02 bit5 = touch-controller enable. All **active high**.
  Inputs: reg 0x00 bits 0..4 = buttons (0 = pressed): b0→"button 4", b1→"button 1", b2→"button 9
  / nightlight", b3→"button 3", b4→"button 2". Use GPIO34 (input, falling edge, no internal pull
  on an input-only pad — the board has the pull-up) as the "poll now" trigger, or simply poll reg
  0x00 every 30 ms like the stock firmware; reading reg 0x00 clears the INT.
- **Light**: single RGBW light, `ledc` outputs R=GPIO5, G=GPIO18, B=GPIO19, W=GPIO4 at 19.5 kHz
  (12-bit), plus the AW9110B OUT0 enable (turn on before, off after). No addressable strip.
- **Touch**: `gpio` binary_sensor on GPIO33 (INPUT_PULLUP, active high) after setting AW9110B
  OUT9 high. Stock semantics: tap → toggle/advance; hold ≥ 1 s → power off.
- **Buttons**: 5 back buttons via the expander (map above; volume 3/4, brightness 1/2,
  nightlight 9 — physical order to confirm), CONNECT on GPIO36 (active low, 2 s hold).
- **I2C1 / GPIO13/23**: do **not** configure an I2C bus on 13/23 on the Rest; leave 13/23/32
  unconfigured (or drive them as LEDC outputs at 171 Hz once their function is known).
- **Audio**: unchanged from audio-init.md (I2S 26/25/21, amp enable OUT2).
- **SD**: SDMMC 1-bit 14/15/2, power = OUT1 **high**.
- **ADC**: GPIO35 hardware-ID divider (optional, only meaningful with OUT3 toggled); GPIO39 unused.

## 7. Corrections to earlier notes

- gpio-map.md: **I2C1 on GPIO13/23 does not exist on the Rest** (Plus-only, hw type 2). On the
  Rest GPIO13/23/32 are LEDC LOW_SPEED PWM outputs (171 Hz, 12-bit). The 0x01/0x4C NAKs come from
  the pre-probe dummy transactions, when both buses were provisionally configured.
- gpio-map.md: SD power (OUT1) is **active high**, not "looks active-low".
- gpio-map.md: ID_OUT = **OUT3** (pin arg recovered).
- gpio-map.md: GPIO39 is not read on the Rest.
- board-inventory.md: "3 buttons via the SGL8022K" → the SGL8022K is the single touch surface;
  the five back buttons are mechanical switches on the expander.
- `analysis/segments.txt` has **stale file offsets** (off by 0xe0/0xdc/0xd4). `readelf -lW` gives
  DROM 0x100, DRAM 0xc1710, IROM 0xd0100, DRAM2 0x225e00, IRAM 0x22f720. r2 is unaffected (it reads
  the ELF headers); any Python scan that used segments.txt's offsets is shifted. All addresses in
  this file were cross-checked against r2 disassembly.

## 8. Confidence / to confirm with the logic analyzer

| Item | Conf. | How to confirm |
|---|---|---|
| AW9110B register init sequence (§1.2) | high (code decoded, table read) | sniff I2C0 (GPIO0/22) at boot: expect W 0x04 [rd] …, W 0x04 1F 00, W 0x02 00 00, W 0x06 xx xx, W 0x11 xx |
| OUT0 LED en, OUT1 SD, OUT2 amp, OUT3 ID_OUT, OUT9 touch en; all active high | high | sniff writes to reg 0x02/0x03 while lights / SD / sound / touch-enable change |
| OUT4..OUT8 = buttons, active low, INT on GPIO34 | high | press a button, watch GPIO34 fall and the reg 0x00 read |
| Expander pin → logical button number | high | press each back button, compare with log "received button: N" |
| Logical button → function (1/2 brightness, 3/4 volume, 9 nightlight, 5 touch, 7 connect) | med | UART log while pressing |
| Physical switch (S1..S5) → expander pin | unknown | continuity meter switch → U4 pins |
| GPIO33 touch polarity (high = touched), poll 30 ms | high / med (period unit) | scope GPIO33 while tapping |
| GPIO36 CONNECT — what it is physically | low | find what pulls GPIO36 low (button? base pin?) |
| GPIO13/23/32 LOW_SPEED PWM "LED level" outputs — what they drive | low | scope them; run factory cmd `TLL..` if the console accepts it |
| LEDC HS 19.5 kHz / 12-bit, R5 G18 B19 W4, no addressable driver | high (structs read, strings absent) | set pure colours, scope |
| GPIO35 hw-ID divider via OUT3, GPIO39 unused | high | measure GPIO35 with OUT3 low/high |

## Method

Same as gpio-map.md/audio-init.md (unique string → literal → `l32r` → `entry`; callers via
`call8` PC-relative scan and literal scan; arguments from `movi`/`s32i` at call sites; r2 `pd`
without `aaa`). Data tables (pin config, pin mask, LEDC structs, scheduler table) were read directly
from the ELF using the program-header file offsets. Scratch scripts: `scan.py`, `r2d.sh` in the
session scratchpad (not committed).

## Correction (see notes/ls-ledc-group.md — authoritative for GPIO13/23/32)
The low-speed LEDC group is the Rest's **status-indicator LED drive**, not a display/backlight: GPIO13 = Wi-Fi/cloud indicator, GPIO32 = toddler-lock indicator, GPIO23 = fixed 171 Hz/50 % reference (never rewritten) for a two-colour differential LED (in-phase 50 % = off, 100 % = colour A/green, 0 % = colour B/red, anti-phase 50 % = amber). Indicators are forced off whenever the DA213 accelerometer reports the unit upright. GPIO32 "driven low in power-off prep" was wrong: that fn's only caller is the panic handler (crash safe-state), not user power-off (which goes to deep sleep).

## Audit corrections (notes/audit.md)
GPIO33 is pull-DOWN (not pull-up). GPIO36 is the power/connect button and the ULP/ADC deep-sleep wake source (see gpio-map.md audit section). GPIO32-low is the panic hook only. The brownout ISR drives 5/18/19/4 low. No hardware factory-reset combo; NVS erase only as nvs_flash_init failsafe.
