# LOW_SPEED LEDC group (GPIO23 / GPIO13 / GPIO32) — what the 171 Hz PWM outputs drive

Static RE of `analysis/riot.elf` (stock Hatch Rest 2nd gen "RIoT" fw 7.1.641), hw type 1 (plain Rest).
Extends `notes/hardware-details.md` §3.1 (and corrects it in a few places, see §8). Nothing has been
measured on hardware yet; "proven" below means the code path is fully read, "inferred" means it is the
best-fitting explanation of the code.

## 0. TL;DR

- The three LS channels are the Rest's **three status-indicator LED drives**, and the firmware calls them
  exactly that: the factory-console commands are `TLL` ("LED level"), `TLB` (LED blink walk), and the same
  three logical indicators are driven on the Rest+ through its GreenPAK instead. **(proven)**
  - indicator 0 = **GPIO13** (LS ch1) = **Wi-Fi / cloud connection status** (proven)
  - indicator 1 = *no output on the Rest* (on the Rest+ it is the **battery** indicator) (proven)
  - indicator 2 = **GPIO32** (LS ch2) = **toddler-lock status** (proven)
  - **GPIO23** (LS ch0) is configured at 50 % and **never written again** (proven).
- Levels are not brightness steps. Each indicator has four states: `50 % in phase`, `100 %`, `0 %`,
  `50 % shifted by half a period (hpoint 0x800)`. The only physical model that makes all four states and
  the fixed 50 % reference on GPIO23 meaningful is a **two-colour (anti-parallel red/green) LED driven
  differentially between the indicator pin and the 171 Hz reference on GPIO23**: in-phase 50 % = OFF,
  100 % = colour A, 0 % = colour B, anti-phase 50 % = both colours alternating (amber). Under that model
  every state the app produces reads naturally: green = cloud connected / battery > 20 % ; amber =
  internet but no cloud / battery 10-20 % ; red = no internet / battery <= 10 % / toddler lock ON.
  **(inferred, medium-high)**
- The 50 % boot default is therefore **"all indicators off"**, not a bias or a half-lit backlight
  **(inferred)**; the app re-sends the indicator state every 900 ms **(proven)**.
- The indicators are **only lit while the accelerometer says the unit is *not* upright** (flipped/tilted
  to look at the underside); standing normally they are forced off. So they are on the bottom/back of the
  unit. **(proven gating, inferred location)**
- They have **nothing to do with** the TM1652 clock display brightness, the RGBW light, buttons or
  time-of-day. **(proven)**
- GPIO32 being driven low is in the **panic (crash) handler hook**, not a user power-off; on the Rest it
  is ineffective/irrelevant. **(proven)**
- ESPHome: **leave GPIO13/23/32 unconfigured (LEDs stay dark)**, or, if you want them: three `ledc` outputs
  at 171 Hz, GPIO23 fixed at 50 %, GPIO13/32 at 50 % = off, 100 % = colour A, 0 % = colour B,
  50 % + `phase_angle: 180` = amber — verify colours with a scope/eyes first.

## 1. Initialisation (proven)

`hal_check_riot_hardware` (fn 0x401382f8), taken only when `hw_type == 1`:

- `ledc_timer_config` (fn 0x401a41ac, site 0x401385cf) with a stack struct filled at 0x40138329..0x40138347:
  `speed_mode = 1 (LOW_SPEED)`, `duty_resolution` = 12 bit, `freq_hz = 171` (`movi a8,171` @0x40138334).
- `ledc_channel_config` (fn **0x401a461c**, call sites 0x401385d7/dd/e3) for three stack structs, each
  `speed_mode = 1`, `duty = 0x800` (`movi.n a7,1; slli a7,a7,11` @0x4013834f), `hpoint = 0`:
  `gpio 23` → ch0 (`movi.n a8,23` @0x40138354), `gpio 13` → ch1 (@0x40138382), `gpio 32` → ch2 (@0x401383b1).
- `ledc_channel_config` has exactly **7 callers in the whole image**: these three and the four HIGH_SPEED
  RGBW channels in `LED_task_main` (0x40139f25/2b/31/37). `ledc_timer_config` has exactly two callers
  (hal_check and LED_task_main). Nothing ever reconfigures 13/23/32.

## 2. Every writer of the LS channels after init (proven)

Resolved LEDC API addresses (from the `ESP_RETURN_ON_FALSE` tag strings): `ledc_set_duty_with_hpoint` =
0x401a4510, `ledc_update_duty` = 0x401a43d8, `ledc_set_fade_time_and_start` = 0x401a4cf0,
`ledc_get_duty` = 0x401a4874, `ledc_channel_config` = 0x401a461c, `ledc_timer_config` = 0x401a41ac.
`ledc_set_duty`, `ledc_set_fade_with_time`, `ledc_stop` are **not linked** (no tag strings).

| API | callers (call8 + l32r/callx8 scan of all code) | speed mode |
|---|---|---|
| `ledc_set_duty_with_hpoint` | 0x40138c52, 0x40138c6e (both in fn **0x40138c00**); 0x401a47a4 (inside `ledc_channel_config`) | a10 = 1 → LOW |
| `ledc_update_duty` | 0x40138c59, 0x40138c75 (fn 0x40138c00); 0x401a44f8 (ledc internal), 0x401a47ab (channel_config) | LOW |
| `ledc_set_fade_time_and_start` | 8 sites in colour-fade helper 0x401392fc (speed_mode from the static HS channel structs), 4 in `LED_task_main` 0x40139efc, 4 in 0x40133238 (`(0,ch,0,0,0)` = HS all-off) | HIGH only |
| `ledc_get_duty` | 0x40137f88 in fn 0x40137f7c (`any HS ch0..3 duty != 0`) | HIGH only |

So **the only runtime writer of the LS group is fn 0x40138c00**, and it only ever touches **ch1 (GPIO13)
and ch2 (GPIO32)**. ch0 (GPIO23) stays at the init value 50 %/hpoint 0 for the life of the firmware.

## 3. The indicator setter `set_indicator(idx, level)` = fn 0x40138c00 (proven)

Args: a2 = indicator index 0..2, a3 = level 0..3. Per-indicator cached level in DRAM
`0x3ffbf654` (idx0), `0x3ffbf650` (idx1), `0x3ffbf64c` (idx2) — returns early if unchanged (0x40138c14..19).
These sit directly below the HS `ledc_channel_config_t` array at 0x3ffbf658, i.e. same C file as the LED task.

Rest path (`hw_type` at 0x3ffd8824 == 1, test @0x40138c27):

| level | duty | hpoint | code |
|---|---|---|---|
| 0 | 0x800 (50 %) | 0 | `l32r a12,=0x800` @0x40138c39, a13 = 0 |
| 1 | 0x1000 (100 %) | 0 | `movi a12,1; slli a12,a12,12` @0x40138c30/34 |
| 2 | 0 (0 %) | 0 | @0x40138c62/64 |
| 3 | 0x800 (50 %) | **0x800** | `l32r a13,=0x800; mov a12,a13` @0x40138c44/47 → second half of the period |
| 4 | (ignored) | | `bnei a3,3,ret` @0x40138c41 |

then `ledc_set_duty_with_hpoint(1, ch, duty, hpoint); ledc_update_duty(1, ch)` with
**idx0 → ch1 (GPIO13)** (0x40138c6a..75), **idx2 → ch2 (GPIO32)** (0x40138c4e..59), **idx1 → return
without output** (`bnei a2,2,ret` @0x40138c4b).

Rest+ path (`hw_type != 1`): the same idx/level goes to `greenpak_write_ram_bits(part 0, 1, bit_offset,
6 bits, code)` (fn 0x401176e8, tag string @0x3f481fc5) with bit offsets 0x192 / 0x198 / 0x1a4 for idx 0/1/2
and 6-bit codes level0→17, level1→0, level2→23, level3→16 (0x40138c87..0x40138cdd). So on the Plus the
three indicators are driven by the base-board GreenPAK; on the Rest by these three LEDC pins. Same three
logical indicators on both boards.

Note that level 0 and level 3 are the same 50 % duty and differ only in phase; a plain single-LED design
would have no reason to distinguish them (and the Plus does distinguish them too: codes 17 vs 16).

## 4. How the app reaches `set_indicator` (proven)

Only caller: the 30 ms scheduler job 0x40137b2c (scheduler table entry @0x3f482200 `{fn, id 7, 30}`),
which drains the display task's queue (`GPIO_seg_queue`, handle at 0x3ffd881c, created in fn 0x40137150,
tag `GPIO_seg_queue_init`). Message = 3 words `{type, w1, w2}`. **Type 2 = "indicator bitmask" in w2**:

```
bit0 → idx0 "B" flag     bit4 → idx0 "A" flag
bit1 → idx1 "B" flag     bit5 → idx1 "A" flag
bit2 → idx2 "B" flag     bit6 → idx2 "A" flag
level = both set ? 3 : B ? 2 : A ? 1 : 0        (0x40137f08..0x40137f61; calls @0x40137f20/3d/52)
```

("A"/"B" are my names; A = 100 % duty, B = 0 % duty, both = anti-phase 50 %, neither = in-phase 50 %.)

All 15 send sites to that queue were checked; **exactly three send type 2**:

1. **Periodic display refresh** fn 0x40137630 — scheduler table entry @0x3f482210 `{fn, id 8, period 0x384
   = 900 ms}`. Site 0x4013788e:
   ```
   0x40137873 call8 accelerometer_is_device_upright (0x400ff864)
   0x40137876 movi a8,0
   0x40137879 bnez a10 -> send 0            ; upright  -> all indicators level 0 (off)
   0x4013787b call8 indicator_status_bits (0x40133564) ; not upright -> live status
   0x40137880 type = 2 ; w2 = a8 ; xQueueSend(0x3ffd881c)
   ```
   This runs every 900 ms whenever the display task is up (flag 0x3ffd882b) and the factory
   "display test" flag 0x3ffd8818 is clear (set by console cmd `TAA`, cleared by `TA0`).
2. Factory console `TLL%2lx` (fn 0x40119a24): `sscanf` the hex mask straight into w2, type 2.
3. Factory console `TLB` (fn 0x401199cc): type 2 with w2 = 0x100, then every 300 ms `w2 >>= 1` until 0
   (0x401199f6..0x40119a20) — i.e. idx2-A, idx1-A, idx0-A, (bit3 nothing), idx2-B, idx1-B, idx0-B, all off:
   a **blink walk of each indicator through colour A then colour B**.

Console command table (rows of 32 bytes `{name[..], ..., minlen, fn}` at 0x3f4828c4..0x3f4835a4) for
context: `TL1/TL2/TL3` → TM1652 driver queue 0x3ffd6ff0, `TL7`/`TL8` → segment text (`%10i`, `rESt`,
`LOVE`), **`TLB`** (0x401199cc), **`TLL`** (0x40119a24), `TLC` (0x40119a54, clock chars), `TLR`
(0x40119ad4, TM1652 `set_segment_brightness` 0..15), `SELFTEST` (0x4011b860, which uses `TLR15`,
`TLC…` but never `TLL`).

The other 12 producers send type 0 (segment text: `TL7`, `TL8`, button task 0x401363b2, ` OFF` at shutdown
0x40134948), type 1 (a display flag byte 0x3ffbf64a: SELFTEST 0x4011bc59, refresh 0x401376fe) or type 3
(0x40137500, 0x40137584). None touch the indicators.

## 5. What the status bits mean = `indicator_status_bits()` fn 0x40133564 (proven)

```
bits = xEventGroupGetBits(wifi_bits)            ; event group handle 0x3ffd6024
state = (bits >> 2) & 3
v0 = (state == 1) ? (3 - bit9(bits)) : 1        ; 0x40133574..0x40133589
mask = ((v0>>1)&1) << 4 | (v0 & 1)              ; idx0 A/B flags
if (shadow->meta_buttonMask.buttons != 0) mask |= 4   ; idx2 B flag   (u16 @ shadow+0x3ac, 0x4013359d)
if (hw_type == 2) {                              ; Rest+ only
    pct = shadow->battery_pct (u16 @ +0x150)
    v1 = pct > 20 ? 2 : pct <= 10 ? 1 : 3        ; 0x401335b0..0x401335c2
    if (charger struct says ... ) v1 = 0         ; 0x401335c5..0x401335d9
    mask |= (v1&1) << 1 | ((v1>>1)&1) << 5       ; idx1 A/B flags
}
```

- `wifi_bits` is created in `global_wifi_bits_init` (fn 0x400da858, site 0x400dafc7).
  - **bit 0** = has IP (`is_connected_to_wifi` fn 0x4012131c returns it; set in `evt_handler_ip:sta_got_ip`
    0x401218a3, cleared in `evt_handler_wifi:sta_disconnected` 0x40121a44).
  - **bits 2/3**: `Time_set_main` (fn 0x400e28ac) sets 4 and clears 8 once SNTP/time set succeeds
    (0x400e292a..0x400e2931, 0x400e29f2..0x400e29f9) → `state == 1` = **internet reachable / time synced**.
  - **bit 9 (0x200)**: set in `iot_task_main` right after `hatch_mqtt_register_all_topics` (0x40131d68),
    cleared next to `hatch_mqtt_disconnect_session` (0x40131f4e, 0x401321cb) → **cloud MQTT session up**.
    Fn 0x40131a54 is the `is_cloud_connected()` getter (bit 9).
- So **indicator 0 (GPIO13)**: no internet → `B`; internet but no cloud session → `A+B`; cloud connected →
  `A`. **It is the Wi-Fi/cloud status LED.**
- **indicator 2 (GPIO32)**: `shadow+0x3ac` is `meta_buttonMask.buttons` (read in `butt_not_masked`
  0x401361e2/0x40136211 and printed by its log line; log shows `meta_buttonMask.buttons = 0x0000`). It is
  written 0x00FE by fn 0x40132eec together with `toddlerLockOn = 1` (byte at +0x2e30) and 0 by fn
  0x40132f0c (`toddlerLockOn = 0`); both are called from `state_act_on_riot_delta` (app command) and
  `state_check_every_second` (scheduled turnOn/turnOff). **Toddler lock ON → `B`, OFF → nothing.**
- **indicator 1** (Plus only): battery > 20 % → `A`, 10-20 % → `A+B`, <= 10 % → `B`.

Consistency check: `A` is always the "good" state (cloud up, battery fine), `B` always the "alert" state
(offline, battery low, lock on), `A+B` the "in between" state. That is a textbook green / amber / red
status LED, which is what makes the two-colour reading in §6 convincing.

## 6. Physical model (inferred) and why

Facts to explain: (a) a *shared* 171 Hz timer with GPIO23 permanently at 50 % / phase 0 and never
mapped to an indicator; (b) indicator states 50 %-in-phase, 100 %, 0 %, 50 %-anti-phase (`hpoint 0x800`
= output high during the second half of the period, i.e. exactly the complement of GPIO23); (c) the
"neither" state (in-phase 50 %) is what the firmware forces while the unit is upright and at boot;
(d) semantics in §5.

- **Differential two-colour LED (best fit)**: a bi-colour anti-parallel LED (or two LEDs back-to-back)
  with series resistor between the indicator pin and GPIO23, possibly via driver transistors. Pin in phase
  with GPIO23 → 0 V across the LED → **off**. Pin high (100 %) → current one way during GPIO23's low half
  → **colour A at ~50 % duty**. Pin low (0 %) → current the other way during GPIO23's high half → **colour B**.
  Pin anti-phase → alternating A and B at 171 Hz → **mixed colour (amber)**. 171 Hz is above flicker
  fusion, which is why they chose it instead of the 19.5 kHz used for the RGBW light. Explains (a)-(d).
- Single LED, active-high (50 % = half bright): boot and "upright" would leave all indicators glowing at
  half forever; toddler lock ON = off, battery low = off. Contradicts (c) and inverts semantics. Rejected.
- Single LED, active-low: lock ON = full on (fine) but "upright"/boot = half-lit forever and
  level 0 == level 3. Rejected.
- Display backlight / brightness rail: no link to `DISP_FLAG`, `set_segment_brightness` (`TLR`, TM1652
  0x18 writes, brightness NVS 655) or `get_display_brightness_NVS`; indicators are updated by a different
  message type and only while flipped. Rejected (proven not the case).
- RGBW light brightness, buttons, time-of-day: no data path from any of these to fn 0x40138c00 (§2, §4).
  The only time-related input is the "time synced" bit. Rejected (proven).

Open point (does not change the conclusion): in the hw probe (`hal_riot_check_i2c_pins` fn 0x4013819c)
GPIO13, GPIO32 and GPIO23 are read as pulled-up inputs and the Rest is detected when **all three read
low** (0x40138253..59; the Plus, with I2C pull-ups on 13/23, reads high). A bare LED between two pulled-up
pins would read high, so on the Rest each pin most likely drives a transistor/level stage (base or gate
to ground) rather than the LED directly. Worth a look at the underside/back PCB with a meter.

## 7. Accelerometer gating (proven) and where the LEDs are (inferred)

`accelerometer_is_device_upright` (fn 0x400ff864) dispatches to the DA213 driver's ops[2]
(table @0x3f444ef8, fn 0x40100538): `read_axis(Z) < -511 → 1`. The boot log confirms the Rest has one
(`accelerometer_init: Found accelerometer model DA213.`). The refresh job (§4.1) sends **all-off
whenever upright** and the live status only when not upright. Indicators you only get to see when you
tip the unit over are on the **bottom (or lower back) of the housing**, which also matches the factory
`TLB` walk being a visual test.

## 8. Answers to the four questions

1. **Writers / events**: only fn 0x40138c00, fed by display-queue type-2 messages from (i) the 900 ms
   refresh job (state derived from Wi-Fi/time/MQTT event bits and toddler-lock button mask, gated by
   accelerometer "upright"), (ii) console `TLL`, (iii) console `TLB`. Duty values: 0x800/hp 0, 0x1000,
   0, 0x800/hp 0x800 (§3). GPIO23 never changes.
2. **Tracks**: GPIO13 = internet/cloud connection state; GPIO32 = toddler lock; neither tracks display
   brightness, RGBW brightness, button presses or time-of-day (time-sync bit only). Battery is the Plus's
   third indicator and is not driven on the Rest.
3. **50 % default**: a fixed **phase reference on GPIO23** plus the **"off" state** of the two indicator
   pins (in-phase with the reference). Not a bias/charge-pump enable (nothing else reads or depends on
   it; it is set with the indicators inside hal_check and the only consumer is the LEDC hardware), and
   not an adjustable brightness (the app never uses intermediate duties).
4. **GPIO32 low**: fn 0x40132d4c is called from exactly one place, the panic handler
   (0x402237e4: `Guru Meditation Error`, `ELF file SHA256:`, `Rebooting...`), reached via 0x400de174. It
   disables outputs 4/5/18/19 (RGBW off), pulls them up, resets a DPORT peripheral (bit 21, not LEDC's
   bit 11) and `gpio_set_level(32, 0)`. It is a crash "safe-state" hook, not user power-off; normal
   shutdown (`state_shutdown` 0x40134948, `GOODBYE`, ULP + deep sleep) does not touch it. On the Rest
   the pad is still matrix-routed to LEDC LS ch2, so the GPIO_OUT write has no effect anyway; on the
   Plus GPIO32 is presumably a plain GPIO with a power-related role (unconfirmed). Consistent with
   "kill anything on 32", not evidence of a backlight.

Corrections to `notes/hardware-details.md` §3.1 / §5: level 3 (anti-phase 50 %) was missing; the
"only producer is TLL" statement is wrong (the 900 ms refresh is the real producer, `TLB` is the second
console producer); fn 0x40132d4c is the panic hook, not "deep-sleep/power-off prep"; the indicators are
not "of the display module" but standalone status LEDs (Wi-Fi/cloud, toddler lock).

## 9. ESPHome recommendation

Safe default: **do not configure GPIO13, GPIO23, GPIO32 at all** (inputs, no drive) — with the
differential drive that leaves the indicator LEDs dark; this also avoids any surprise if the
transistor-stage guess in §6 is wrong.

If you want the indicators (after confirming with a scope on GPIO23 vs GPIO13 while flipping the stock
unit, or by eye on the underside):

```yaml
output:
  - platform: ledc
    id: ind_ref            # GPIO23: fixed 50 % reference, never change
    pin: GPIO23
    frequency: 171 Hz
  - platform: ledc
    id: ind_wifi           # GPIO13: 0.5 = off, 1.0 = colour A (green?), 0.0 = colour B (red?)
    pin: GPIO13
    frequency: 171 Hz
  - platform: ledc
    id: ind_lock           # GPIO32: same encoding
    pin: GPIO32
    frequency: 171 Hz
# on boot: ind_ref.set_level(0.5); ind_wifi.set_level(0.5); ind_lock.set_level(0.5)
# amber = 0.5 with phase_angle: 180 on that output (ESPHome ledc supports phase_angle)
```

Keep all three on the same frequency so ESPHome puts them on one LEDC timer (phase-locked); they will be
placed in the same speed group automatically. Expose them as a `select` (off/green/red/amber) rather
than a dimmer, and mirror the stock behaviour if desired (Wi-Fi/API connected → A, Wi-Fi only → A+B,
offline → B; lock → B).

## 10. Confidence summary

| Claim | Status |
|---|---|
| LS timer 171 Hz/12-bit, ch0=23, ch1=13, ch2=32, all 50 % at init; nothing reconfigures them | proven |
| fn 0x40138c00 is the only runtime writer; idx0→GPIO13, idx2→GPIO32, idx1→no output; GPIO23 never written | proven |
| Level→duty/hpoint table incl. anti-phase level 3 | proven |
| Producers: 900 ms refresh (0x40137630), `TLL`, `TLB`; message bit layout | proven |
| idx0 = internet/cloud state (wifi event bits 2-3 and 9), idx2 = toddler lock (`meta_buttonMask.buttons`), idx1 = battery (Plus) | proven |
| Indicators forced off while accelerometer says upright | proven |
| Not display brightness / RGBW / buttons / time-of-day | proven |
| GPIO32 low = panic-handler hook, not power-off | proven |
| Two-colour differential LED drive; colours A/B = green/red; LEDs on the underside | inferred (medium-high) |
| Rest pins drive a transistor stage (from "reads low" probe) | inferred (low) |

## 11. Method notes

radare2 6.2 (`af`/`pdf`/`pd` only, no `aaa`) on `analysis/riot.elf`; Python scans of
`firmware/riot_DFU_7_1_641.bin` with `analysis/segments.txt` for: literal-pool words equal to a target
(then the `l32r` that loads them, resolved by the l32r PC-relative rule), `call8` targets, function-pointer
tables in DROM (scheduler table 0x3f4821f0.., console command table 0x3f4828c4.., accelerometer ops
0x3f444ef8..), and `l16ui/s16i off 0xac` after `addmi 0x300` to find all users of `shadow+0x3ac`.
Function starts were taken from the `entry a1` instruction preceding each site; call8 targets are
4-byte aligned (hence `ledc_channel_config` = 0x401a461c, not the odd address r2 guessed).
