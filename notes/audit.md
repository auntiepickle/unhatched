# Independent audit of the RE notes — Hatch Rest 2nd gen, fw 7.1.641 (2026-09-27)

Adversarial re-derivation of the load-bearing claims in `notes/gpio-map.md`, `audio-init.md`,
`hardware-details.md`, `flash-layout-nvs.md`, `tm1652-display.md`, `ls-ledc-group.md`,
`flash-paths.md` and the two ESPHome YAMLs, done from scratch against
`firmware/riot_DFU_7_1_641.bin` / `analysis/riot.elf` with radare2 6.2 (`pd` only, no `aaa`) and
my own Python scanner (l32r-literal index, call8 index, `entry` finder). Nothing was measured on
hardware. Addresses are image vaddrs; "fn" = `entry`, "site" = instruction address.

Tooling note: `analysis/segments.txt` file offsets are **correct for the .bin** (I re-parsed the
image header: seg0 0x20, seg1 0xc1634, seg2 0xd0020, seg3 0x225d24, seg4 0x22f64c, seg5 0x24cda8).
The "stale offsets" remark in hardware-details §7 only applies to the ELF's program headers
(0x100/0xc1710/0xd0100/…), not to the .bin. `analysis/strings.txt` drops strings shorter than
4 chars, so 3-letter NVS keys (PEM/PRV/PUB/WFS/WFP) are absent from it — they are in the binary.

Verdict legend: **VERIFIED** (re-derived from bytes/instructions), **CONTRADICTED**,
**PARTIAL**, **COULD-NOT-VERIFY**.

## A. Claim-by-claim verdicts

| # | Claim | Verdict | My evidence |
|---|---|---|---|
| 1 | I2S port 1, BCLK 26 / WS 25 / DOUT 21, MCLK −1, DIN −1, 16-bit, MSB (bit_shift 0), mono = RIGHT slot | **VERIFIED** | `_install` fn 0x40104ea8. `i2s_chan_config_t` @a1+64: id=1 (`movi.n a3,1; s32i @64`), role 0, dma_desc_num = 0x4800/(ch<<10) (=9 stereo / 18 mono), dma_frame_num 0x200 @76, flags 1 @80; `i2s_new_channel` = callx8 0x4019cedc @0x40104f35. `i2s_std_config_t` @a1+0: rate ← [0x3ffbe7cc] @0, clk_src 6 (PLL_F160M) @4, mclk_multiple 0x100 @8, bclk_div 8 @12 (so this build's `i2s_std_clk_config_t` has no `ext_clk_freq_hz`), data_bit_width 16 @16, slot_bit_width 0 @20, slot_mode ← [0x3ffbe7c8] @24, slot_mask = 2 (RIGHT) when mode==1 (`movi.n a5,2` @0x40104ee2) @28, ws_width 16 @32, ws_pol/bit_shift 0 @36/37 (zeroed by the 11-word loop @0x40104f42), msb_right 1 (`s8i a9,a1,38`), mclk −1 @40, bclk 26 @44, ws 25 @48, dout 21 @52, din −1 @56. This is exactly `I2S_STD_MSB_SLOT_DEFAULT_CONFIG(16, …)` with slot_mask changed. |
| 2 | Amp enable = AW9110B OUT2 high; no I2C codec register init anywhere | **VERIFIED** (enable) / **PARTIAL** (absence) | `_set_enabled` fn 0x40104ae4: `addi.n a4,a2,1` (level = en+1), `gpioe_get_device(0)` 0x401c5e70, `movi.n a11,2` @0x40104afc → `gpioe_set_level` 0x401c5d84, read-back via 0x401c5dbc and compare. `gpioe_aw9110b_set_level` fn 0x401c63d0: reads reg 0x02 as 2 bytes (`movi.n a11,2; movi a13,2` → read 0x401c5874), mask from table 0x3f4a80d8 (`addx2`, OUT2 → 0x400 = reg 0x03 bit 2), `bnei a4,1` → level 1 clears, else sets, writes 2 bytes back. Absence of a codec init: no `es8311/es83xx/tas57/nau88/max98/codec_dev` strings; I did not re-enumerate every `i2c_master_cmd_begin` producer (accepted from audio-init.md). The "PLL lock failed" counters are printf-only (not re-verified). Tick rate = 1 ms (log `[tick]` prefix advances 1:1 with the ms timestamps), so the 0xbb8-tick off-timer is really 3 s. |
| 3 | LEDC high-speed R=5, G=18, B=19, W=4; channel→gpio; colour order | **VERIFIED** (pins/timer) / **COULD-NOT-VERIFY** (colour order) + **new finding on duty scaling** | DRAM structs read from the .bin: 0x3ffbf658 {gpio 5, speed 0, ch 0}, 0x3ffbf67c {18, 0, 1}, 0x3ffbf6a0 {19, 0, 2}, 0x3ffbf6c4 {4, 0, 3}; timer 0x3ffbf6e8 {speed 0, res 12, timer 0, freq 0x4c2c = 19500, clk 0}. `ledc_channel_config` (0x401a461c) has exactly 7 call sites (4 in `LED_task_main` 0x40139efc, 3 in hal_check). Fade helper fn 0x401392fc(mode, v0..v3) drives ch0 ← v0>>5, ch1 ← v1·3>>7, ch2 ← v2>>6, ch3 ← v3>>6 (sites 0x40139321/0x4013932e/0x4013933a/0x4013934f; unscaled only when hw major byte [0x3ffbdec0+17] == 5). **So stock never exceeds 50 % duty on GPIO5, 37.5 % on GPIO18, 25 % on GPIO19, 25 % on GPIO4.** The colour struct is r@6, g@8, b@10, w@12 (u16, `process_sr_color` printf loads @0x4013b65f..0x4013b67c), but the message that reaches the fade task (`xQueueSend` @0x40139825 in fn 0x40139748: slots @0=a6, @2=a3, @4/@6=a7, flags @8/@9/@11) is assembled after float scaling and register shuffling that I could not resolve statically. Channel→colour therefore stays *inferred*; confirm on hardware (trivial). |
| 4 | UART1 TX=27, 19200 8-O-1 (TM1652); UART0 console | **VERIFIED** | hal_check fn 0x401382f8: `uart_config_t` @a1+196 = {75<<8 = 19200, data_bits 3 (8), parity 3 (ODD), stop_bits 1, flow 0, thresh 0, source_clk 4}; `uart_param_config(1,…)` @0x40138557; `uart_set_pin(1, 27, −1, −1, −1)` @0x40138564; `uart_driver_install(1, 0x100, 0x100, 0, 0, 0)` @0x40138575; then `uart_write_bytes(1, 0x3f485ebc, 6)` = `08 00 00 00 00 00` and `(1, 0x3f485ec3, 2)` = `18 00`. Console: fn 0x40115218 → uart_param_config/uart_set_pin/uart_driver_install on port 0. Font table @0x3f485dd0 (`00 86 22 7e 6d d2 …`), TABLE21 @0x3f41a277 and TABLE16 @0x3f432968 match tm1652-display.md byte for byte. |
| 5 | SDMMC slot 1, 1-bit, CLK 14 / CMD 15 / D0 2 | **VERIFIED** | `_mount_sd` fn 0x4010e1e8: `gpio_set_pull_mode(14/15/2, 0=PULLUP_ONLY)` @0x4010e224/22b/232; `sdmmc_host_t` template @0x3f4818c8 = {flags 0x37, **slot 1**, 20000 kHz, 3.3 V, …} memcpy'd then flags ← 0x21, max_freq ← 0x9c40 (40 MHz); slot config template @0x3f48192c (GPIO-matrix layout {6,11,7,8,9,10,16,17,5,18,−1,−1,width 0,flags 0}) with width byte @+48 forced to 1 (`s8i a8,a5,48`, a8 = 1); `esp_vfs_fat_sdmmc_mount("/mnt", …)` = callx8 0x401c98ec @0x4010e2d0. On ESP32 SDMMC is IOMUX-only, so slot 1 → 14/15/2 regardless of the template pins; corroborated by the off path fn 0x4010de34 configuring 14/15/2 as outputs and driving them low. |
| 6 | AW9110B: OUT0 LED en, OUT1 SD pwr (active-high), OUT2 amp, OUT3 ID_OUT, OUT4-8 buttons (active-low, INT GPIO34), OUT9 touch en; touch out on GPIO33 | **VERIFIED** except **GPIO33 pull direction CONTRADICTED** | Pin table @0x3f4a800c = `[1,1,1,1,0,0,0,0,0,1]` (memcpy 64 B in `gpioe_init_device` 0x401c602c, addr `movi a8,-80`=0xB0, count 10, use_interrupt 1). `gpioe_aw9110b_config_pins` 0x401c60e8: read 2 B @0x04 → bit=1 for entry 0 (input), 0 otherwise → write; read 2 B @0x02 → bit=1 only for entry 2 → write; read 2 B @0x06 → clear bits for inputs → write; (CTL 0x11 |= 0x10 accepted from notes, string present). Mask table @0x3f4a80d8 = {0x100,0x200,0x400,0x800, 0x01..0x20}. Mask builder 0x40138b84: P0 bit0 low→mask 1, bit1→4, bit2→16, bit3→2, bit4→8; `gpio_get_level(33)!=0` → 64; `gpio_get_level(36)==0` → 32. SD `_set_enabled` 0x4010de70: off → level 1 (LOW) on pin 1; amp pin 2; touch pin 9 / ID_OUT pin 3 accepted from notes. INT: `gpioe_config_interrupt` 0x401c5de0 → helper 0x401c41a0(34, intr 2 NEGEDGE, pull 3 = none, isr, arg). **GPIO33**: hal_check @0x401384b6 `movi.n a11,1; movi.n a10,33` → helper 0x401c4118 whose pull arg means 0 = pull-up, **1 = pull-down** (`s32i a3,a1,16` = `pull_down_en` @0x401c4194), 2 = both, 3 = none. gpio-map/hardware-details say "pull-up" — wrong; it is INPUT + PULL-DOWN, consistent with an active-high touch output. GPIO36 CONNECT: (36, 3) = floating. |
| 7 | NVS: `NVSC` PEM/PRV/PUB = AWS identity; WFS/WFP (+SSID2/3, PASS2/3) Wi-Fi; app in ota_x; `factory` = subtype TEST; `samples` 8 MiB | **PARTIAL** | NUL-delimited strings present in the .bin: PEM×2, PRV×2, PUB×2, WFS, WFP, SSID2, SSID3, NVSC×2, nvs, phy_init, CERT_VALID, IS_ENT1; `nvs_key`/`coredump` absent. **PASS2/PASS3 do not occur as standalone strings** (may be built differently — check with `nvs_tool` on the dump). `factory` lookup verified: fn 0x4010a878 → `movi.n a10,32; l32r "factory"` → fn 0x401d0bd4 → `esp_partition_find_first(0, 32, "factory")` (@0x401d0bdb, callx8 0x400e45ec). `samples` @0x800000/8 MiB from the log. I did not re-derive the OTA writer / next-update-partition logic or the key→wrapper table. |
| 8 | OTA image unsigned/hash-only, secure_version 0; app does no eFuse/secure-boot/anti-rollback/flash-enc-dependent behaviour | **VERIFIED** (image) / **CONTRADICTED in two details** (see B.5) | `esp_app_desc_t` @0x20: magic 0xabcd5432, **secure_version 0**, `X.711.641-dirty`, `v5.5.4-dirty`; file length multiple of 16 with SHA-256 appended, no signature block. App-side: (a) `global_current_init` 0x400da858 calls 0x400e496c (reads the flash-encryption eFuse state) @0x400daea4, stores the flag at shadow+0x2e48 and only logs "This device's flash is encrypted. This is highly unusual" — read-only. (b) **Rollback is compiled in**: fn 0x4010a5e8 (`ota_image_valid`) calls `esp_ota_mark_app_valid_cancel_rollback` (0x4018197c) once cloud-connected (event bit 9) and a counter ≥ 3 → "Marked primary CPU image (v%s) as valid; rollback cancelled". (c) **The app can BURN eFuse BLK3**: fn 0x401d517c `_derive_key`/`_efuse_salt_component`: `esp_efuse_get_coding_scheme(3)` must be NONE (else "not NONE-coded; skipping"), `esp_efuse_read_block(3, buf, 0, 128)` (0x400d412c); if all 16 bytes are zero → `esp_fill_random(16)` (0x4013ecac) → **`esp_efuse_write_block(3, buf, 0, 128)` (0x400d417c @0x401d5362)** → re-read + verify ("eFuse BLK3 salt component provisioned"). Reached only from the WPA-Enterprise credential encrypt/decrypt wrappers (0x401d54e8 ← fn 0x4011f2d8 store; 0x401d55c4 ← fns 0x4011f3f4 / 0x40130180). Not in this unit's log (no salt/BLK3 lines) → on this unit BLK3 is most likely still virgin, but any unit that ever stored enterprise Wi-Fi creds has a random 128-bit value burned in BLK3. No secure-boot check and no `secure_version` compare exist in the app. |

## B. GPIO inventory (every app-level touch found) and new findings

Method: callers (call8 + literal/callx8) of `gpio_config` 0x400e3784, `gpio_set_direction`
0x400e36d8, `gpio_set_level` 0x400e3568, `gpio_get_level` 0x400e3600, `gpio_set_pull_mode`
0x400e363c, `gpio_reset_pin` 0x400e396c, `gpio_isr_handler_add` 0x400e3a2c, `gpio_pullup_en`
0x400e2e3c, `gpio_pulldown_en` 0x400e2f64, `rtc_gpio_*` 0x400e3f04..0x400e42b8,
`uart_set_pin` 0x400d6f84, `i2c_param_config` 0x401ddb2c, `ledc_channel_config` 0x401a461c,
`adc1_config_channel_atten` 0x401a4ff4, `adc1_get_raw` 0x401a5238, `sdmmc_host_init_slot`
0x401a2a1c, plus the three app GPIO helpers 0x401c4118 (input+pull), 0x401c41a0 (input+ISR),
0x401c4258 (output). Strings for `rmt_*`, `dac_*`, `touch_pad_*`, `spi_bus_*`, `pcnt_*`,
`twai_*`, `mcpwm_*`, `adc2_*`, `sdspi_*`, `hall_*` are **absent** (only IRQ-source names
"PCNT"/"TWAI" from the IDF interrupt table, and `touch_hal_config_controller`).

| GPIO | Every use found | In gpio-map? |
|---|---|---|
| 0 | I2C0 SDA (`i2c_task_init` 0x401c51a4: sda 0, scl 22, master, 400 kHz, pull-ups off); `gpio_set_direction(0,OUT)`+`set_level(0,1)` before reboot (0x401333a2/a9); `gpio_reset_pin(0)` at I2C shutdown; **`rtc_gpio_isolate(0)` before deep sleep (0x40134a31), `rtc_gpio_hold_dis(0)` at boot (0x4013492d)** | yes (isolate/hold: no) |
| 1, 3 | UART0 console 115200 (fn 0x40115218) | yes |
| 2 | SD D0: pull-up @0x4010e232, output-low when SD off (0x4010de51/65); **rtc_gpio_isolate/hold_dis** | yes (isolate: no) |
| 4 | LEDC HS ch3 (struct 0x3ffbf6c4); driven low by brownout hook 0x400e2b20 and panic hook 0x40132d4c | yes |
| 5 | LEDC HS ch0; brownout/panic low | yes |
| 12 | **`rtc_gpio_isolate(12)` before deep sleep, `rtc_gpio_hold_dis(12)` at boot** (standard IDF MTDI leakage advice). Not SD D2. | **no** (benign) |
| 13 | LS LEDC ch1 (hal_check @0x40138382, 171 Hz, duty 0x800); probed as pulled-up input (`gpio_config` mask 1<<13, `gpio_get_level(13)` @0x40138227); I2C1 SDA only when hw_type==2 (`beqi a10,2` @0x401c525a) | yes |
| 14 | SD CLK: pull-up, output-low when off | yes |
| 15 | SD CMD: pull-up, output-low when off; **rtc_gpio_isolate/hold_dis** | yes (isolate: no) |
| 18, 19 | LEDC HS ch1 / ch2; brownout low | yes |
| 21, 25, 26 | I2S DOUT / WS / BCLK (A.1) | yes |
| 22 | I2C0 SCL; `gpio_reset_pin(22)` at shutdown | yes |
| 23 | LS LEDC ch0 (fixed 50 %); probed input; I2C1 SCL only hw_type 2 | yes |
| 27 | UART1 TX (TM1652) | yes |
| 32 | LS LEDC ch2; probed input; `gpio_set_level(32,0)` in panic hook 0x40132d4c (only caller: panic handler 0x402237e4) | yes |
| 33 | Touch input: `gpio_config` INPUT **+ PULL-DOWN** (helper arg 1), polled `gpio_get_level(33)` @0x40138be1, active high → logical button 5 | yes, **pull direction wrong** |
| 34 | AW9110B INT: INPUT, NEGEDGE, no pull, ISR 0x40085df0 (only `gpio_isr_handler_add` in the image) | yes |
| 35 | ADC1_CH7, atten 3 (11 dB), 12-bit: hw-ID read around ID_OUT toggles (@0x40138602/610/625) | yes |
| 36 | (1) `gpio_config` INPUT floating (helper arg 3) @0x401384e0, polled `gpio_get_level(36)==0` → logical button 7 ("CONNECT", 2 s hold → BT); (2) **ADC1_CH0 sampled by the ULP coprocessor as the deep-sleep WAKE source** (see B.1); (3) `rtc_gpio_isolate(36)` before sleep / `hold_dis(36)` at boot | pin yes, **wake role missing** |
| 39 | ADC1_CH3 only in the hw_type≠1 branch (@0x4013871e..0x4013873c) | yes |
| 6–11, 16, 17 | flash/PSRAM; `psram_gpio_config` only (IDF) | n/a |
| 37, 38, 20, 24, 28–31 | no reference | — |

### B.1 New finding — deep-sleep wake source is GPIO36 via a ULP ADC monitor

`state_shutdown` fn 0x40134948 (Rest path, hw_type 1; the hw_type 2 path returns after
0x401318b8 and writes the RTC magic instead):
1. writes `0x534b4950` ("PIKS") to RTC_SLOW_MEM 0x50001ffc (@0x401349c9) and 0xc0dec0de to
   0x50000214 (fn 0x40132814) — boot-time "clean shutdown / skip" markers (readers: fn 0x40133238,
   0x401327e0, 0x401329b4);
2. shows " OFF" on the TM1652, shuts the display down (0x401370b8);
3. `ulp_load_binary(0, 0x3f485cb3, 38 words)` (0x401d583c @0x401349d4; the blob has the
   `ulp\0` magic, text 140 B, bss 20 B);
4. **`adc1_config_channel_atten(ADC1_CHANNEL_0 = GPIO36, atten 3)`, `adc1_config_width(12)`,
   `adc1_ulp_enable()`** (0x401349f3..0x40134a04);
5. ULP variables: RTC_SLOW_MEM[35] @0x5000008c ← **666** (low threshold), [36] @0x50000090 ←
   **2933** (high threshold), [37] @0x50000094 ← sample counter (0x40134a0a..0x40134a55);
   0x401d5718 ≈ `ulp_set_wakeup_period`;
6. `rtc_gpio_isolate(0)`, `(2)`, `(12)`, `(15)`, `(36)` (0x40134a31..0x40134a45);
7. `ulp_run(0)` (0x401d5784), `esp_sleep_enable_ulp_wakeup()` (0x400e14ac, checked with
   `ESP_ERROR_CHECK`), log "GOODBYE.", `esp_deep_sleep_start` (0x400835d0 @0x40134a90).

Decoded ULP program (my decoder, all 35 words parse cleanly):
```
00 R3=0x25; [R3]++                        ; sample counter
04 R0=0; STAGE=0
06 R1 = ADC(SAR1, ch0 = GPIO36); R0 += R1; STAGE++; loop while STAGE<=4   ; 4 samples
10 R0 >>= 2 ; [0x26] = R0                 ; average
13 R3 = R0 - [0x23](=666) ; if borrow (avg < 666) -> 29 (WAKE path)
17 R3 = [0x24](=2933) - R0; if borrow (avg > 2933) -> 25
21 [0x27] = 1 ; HALT                      ; mid band: arm flag, sleep on
25 R2 = [0x27]; if R2 == 0 -> HALT        ; high band only wakes if previously armed
29 RD_REG RTC_CNTL_LOW_POWER_ST[19] (RDY_FOR_WAKEUP); if 0 -> HALT
32 WAKE ; WR_REG RTC_CNTL_STATE0[24]=0 (stop ULP timer) ; HALT
```
So the unit wakes from "off" when **GPIO36 falls below ≈0.5 V** (raw 666 @ 11 dB) or when it goes
above ≈2.2 V after having been in the middle band. Combined with the digital read
(`gpio_get_level(36)==0` → button 7, 2 s hold → "BT triggered") this is the **power / connect
button (or a base-connector detect) — the only thing that can turn a sleeping Rest back on**. The
notes' "no power-task or charger code reads it" is wrong in spirit: the ULP program reads it.
Boot side: fn 0x40134928 (called from `app_main` 0x400e227c @0x400e22f9) does
`rtc_gpio_hold_dis(0/2/12/15/36)`.

For ESPHome: expose GPIO36 (input-only, no internal pulls, board pulls it to the mid band) as a
`binary_sensor` (inverted) or `adc` sensor; if ESPHome deep sleep is ever used, wake with
`esp_sleep_enable_ext0_wakeup(GPIO_NUM_36, 0)` or the same ULP approach. Without deep sleep the
"power button" is just another input.

### B.2 Shutdown / crash pin states
- Deep sleep: digital-domain pads (LEDC 4/5/18/19, I2S 21/25/26, UART1 27, I2C 22, LS LEDC
  13/23/32) lose their function (high-Z); RTC pads 0/2/12/15/36 explicitly isolated; 33/34/35/39
  untouched. The AW9110B keeps its registers — I did **not** verify that the state machine clears
  OUT0/OUT1/OUT2/OUT9 before `state_shutdown`; assume it does (LEDs are off in the "off" state).
- Brownout: `hatch_brownout_init` 0x400e2c44 programs RTC_CNTL_BROWN_OUT_REG = 0x78028000 and
  registers RTC ISR 0x400e2b20, which writes the 0xc0dec0de marker, stores NVS `NVSC/BO`, then
  `gpio_set_level(5,0)`, `(18,0)`, `(19,0)`, `(4,0)` (0x400e2b7c..0x400e2b92) → LEDs off. ESPHome/IDF
  default brownout (reset) is fine; nothing to mirror.
- Panic: hook 0x40132d4c (only caller: panic handler 0x402237e4) disables UART2 clock, drives
  GPIO32 low, rewrites IO_MUX for GPIO4/5/18/19 — crash safe-state only.
- Watchdogs: standard IDF TWDT (`esp_task_wdt_init(&twdt_config)`), app-level "IoT Lockup
  detected. Restarting WiFi". Nothing hardware-relevant.

### B.3 Factory-reset / erase behaviours
- `nvs_flash_erase` only as a failsafe when `nvs_flash_init` returns 0x110d
  (NO_FREE_PAGES / NEW_VERSION) — fn 0x400da010 ("Erasing NVS flash as a failsafe"), called once
  from `app_main` @0x400e2299. No button-combination factory reset found.
- Console `SFACTORY` (fn 0x4011b3d0 → `set_factory`) and cloud deregistration overwrite NVS
  identity blobs; SD erase limited to `/downloaded/`. None are hardware-triggered.
- Rollback (B.5b): the stock bootloader is built with app rollback; a restored stock image whose
  `otadata` slot state is PENDING_VERIFY would be rolled back if it never reaches the cloud. A
  full-dump restore (incl. otadata) preserves the VALID state, so this only bites if you restore the
  app partition alone.

### B.4 Hardware-version branches (hw_type @0x3ffd8824, 1 = Rest, 2 = Rest+; version bytes
@0x3ffbdec0+17..19 from the GPIO35 divider)
- hw_type 2 only: I2C1 on 13/23 (`beqi a10,2` @0x401c525a), GreenPAK + wireless-power drivers,
  ADC1_CH3/GPIO39, indicators via GreenPAK, and a *different* `state_shutdown` path (no ULP/deep
  sleep). hw_type 1 only: LS LEDC on 23/13/32. hw major == 5: unscaled LED duty in the fade helper.
  Nothing else changes pin usage.

### B.5 Security-relevant app behaviour (expands A.8)
a. Flash encryption: read-only check + warning (0x400da858 → 0x400e496c). No dependency.
b. Anti-rollback: `esp_ota_mark_app_valid_cancel_rollback` used (0x4010a5e8); no `secure_version`
   compare; no `esp_secure_boot_*` callers found.
c. **eFuse BLK3 burn** (fn 0x401d517c, see A.8). Consequences for tomorrow: `espefuse.py summary`
   may show a non-zero BLK3 on units that used WPA-Enterprise (this unit: probably not). Do not
   attempt to "fix" or write BLK3. It has no effect on ESPHome (IDF uses BLK0 MAC; BLK3 ADC
   calibration is only used when `BLK3_PART_RESERVE` is set). Record the summary before flashing.

## C. YAML contradictions and risks (`hatch-rest.yaml`, `hatch-rest-minimal.yaml`)

Matches the binary: I2C0 SDA 0 / SCL 22 400 kHz; AW9110B @0x58; register/bit usage (0x02/0x03
output, 0x04/0x05 config with 1 = input, 0x06/0x07 INT with 0 = enabled, 0x11 |= 0x10, P1 bits
0–3 = OUT0–3, P0 bits 0–5 = OUT4–9); LEDC pins 5/18/19/4 @ 19531 Hz (→ 12-bit); I2S 26/25/21,
`i2s_comm_fmt: stand_msb` (bit_shift 0), 16-bit, `channel: mono` (safe whichever slot the amp
uses); amp enable = OUT2 with a 3 s off delay; SD 14/15/2 1-bit with OUT1 active-high; UART1 27
19200 8O1.

Contradictions / risks:
1. **LED duty ceiling.** Stock never drives GPIO5 above 50 %, GPIO18 above 37.5 %, GPIO19 or GPIO4
   above 25 % duty (A.3). The YAML caps only green (`max_power: 75%`) and leaves R/B/W at 100 %
   → up to 2–4× the stock maximum current through the LED strings/boost. Set `max_power` to
   50 % / 37.5 % / 25 % / 25 % (R/G/B/W) for the first flash and raise only if the hardware is known
   to tolerate it.
2. **Expander init leaves stock outputs floating.** `wr(0x05, 0x0A)` makes OUT1 (SD power) and
   OUT3 (ID_OUT) inputs and `wr(0x04, 0x3F)` makes OUT9 (touch enable) an input; stock configures
   all of OUT0–3 and OUT9 as outputs driven LOW at init (pin table `[1,1,1,1,…,1]`). A floating SD
   power-switch control can leave the card half-powered. Mirror stock: `0x05 = 0x00`, `0x04 = 0x1F`,
   with `0x02 = 0x00`, `0x03 = 0x00` first.
3. **GPMD writes (0x12 = 0x3F, 0x13 = 0x0F) and the soft reset are not something the stock firmware
   does** — it relies on power-on defaults and never touches 0x12/0x13/0x7F. The GPIO-vs-LED-mode
   bit polarity cannot be verified from the firmware, and the cited "Linux gpio-aw9110.c" driver
   does not exist in mainline (the mainline driver is `pinctrl-aw9523.c`, a different part). If the
   polarity were inverted the outputs would silently go into LED-dimming mode. Safest: drop the
   0x12/0x13 writes (keep the reset if you like — it just restores the power-on defaults stock
   depends on), or confirm against the Awinic AW9110B datasheet.
4. **GPIO33 touch (stretch section): `pullup: true` is wrong** — stock uses INPUT + PULL-DOWN and the
   signal is active-high. With a pull-up and the touch IC disabled (OUT9 low) the sensor would
   read "touched" permanently. Use `pulldown: true`, no inversion.
5. **GPIO36 is missing** as the power/connect button and deep-sleep wake source (B.1). Add at least
   `binary_sensor` gpio GPIO36, `inverted: true`, no pull (input-only pad). The comment "CONNECT
   input (base/charger detect?)" and "GPIO32 driven low at power-off" are stale (GPIO32 low is the
   panic hook).
6. TM1652 example `[0x18, 0x04]` is not a valid brightness from the stock tables (dimmest is
   `0x88`, brightest `0xFE`, `0x00` = off); use the tables in tm1652-display.md.
7. Minor: the stretch buttons comment lists OUT4 "vol", OUT5 "bright" etc. — matches
   hardware-details (OUT4/OUT7 volume pair, OUT5/OUT8 brightness pair, OUT6 nightlight); up/down
   direction still unproven.
8. `hatch-rest-minimal.yaml` shares the same expander lambda → items 1–3 apply to it too.
9. Note inconsistency in the notes: `flash-paths.md` says "App partition `factory`, hash-checked
   at boot"; the log line is only the validity check of the `factory` (subtype TEST) partition — the
   running app is in an OTA slot (`flash-layout-nvs.md` is right).

## D. What could still bite tomorrow (ranked) and what to confirm on hardware

Ranked risks:
1. **LED overdrive** if the RGBW light is run at 100 % duty (C.1) — set `max_power` before the first
   `light.turn_on`.
2. **AW9110B init differences** (C.2/C.3): floating OUT1/OUT9 and unverified GPMD polarity. Mirror
   the stock register sequence exactly; sniff I2C0 on the stock unit first if there is time.
3. **Colour order unproven** (A.3) — harmless, but expect to permute pins.
4. **GPIO36 / power button unhandled** (B.1) — the device will not "turn off/on" the way the stock
   one does; not dangerous, but do not be surprised that nothing wakes/sleeps. If you keep ESPHome
   always-on there is nothing to do.
5. **eFuse BLK3 may be burned on other units** (B.5c) — informational; do not touch eFuses.
6. **Stock restore**: restore the *full* 16 MB dump (bootloader + table + otadata + NVS), otherwise
   the rollback-enabled stock bootloader may invalidate a PENDING image (B.3).
7. **GPIO0 = I2C0 SDA**: for download mode hold IO0 low at power-up; at run time ESPHome's I2C will
   idle it high (stock even drives it high before reboot). Pull-ups are external (stock disables
   internal ones); ESPHome's default internal pull-ups are harmless.
8. `nvs_tool` may not find `PASS2/PASS3` under those exact names (A.7) — look for the slot-2/3
   password under the actual key names the dump shows.

Confirm on hardware (in this order):
1. `espefuse.py summary` → FLASH_CRYPT_CNT, ABS_DONE_0/1, BLK3 contents, coding scheme.
2. Read partition table @0x8000; confirm `factory` is type app / subtype 0x20 and the active OTA slot.
3. Colour order: drive GPIO5/18/19/4 one at a time at ≤25 % duty.
4. AW9110B: scope OUT1 (SD power) and OUT9 while the lambda runs; check reg 0x12/0x13 power-on
   values (read them back before writing anything).
5. GPIO33 idle level with OUT9 low and high (expect low with pull-down; high only when touched).
6. GPIO36 voltage at rest (expect ≈0.5–2.2 V mid band) and while the power/connect button is held
   (expect < 0.5 V) — this settles what "CONNECT" physically is.
7. I2S: scope WS vs first data bit (MSB format = data starts on the WS edge, no 1-BCLK delay).
8. Amp: OUT2 rises before audio, falls ~3 s after.

## Not (re-)verified in this audit
- The complete list of I2C job producers and the "dead PLL-lock counters" (audio-init §1) — accepted.
- OTA download/writer internals, NVS key→wrapper table, EAP blob encryption format.
- LS-LEDC indicator semantics (ls-ledc-group.md) beyond the init values (23/13/32, 171 Hz, 0x800).
- Which button logical numbers map to which physical switch, and up/down directions.
- Whether the state machine clears the expander enables before `state_shutdown`.

**Post-audit correction (notes/recovery-reset.md):** "no hardware factory-reset combo" was true for the APP only. Hatch's documented 10 s connect-button recovery reset lives in the custom BOOTLOADER (boots the `factory`/TEST partition; RTC magic SKIP/FIRE/EVAL). Not visible in the app-only OTA image; read it from the flash dump.

**review-2 note:** the ULP/GPIO36 deep-sleep path exists in the Rest-shaped (hw_type≠2) branch but is reachable only via a table-dispatched console wrapper or the Plus power task, so 'the only thing that wakes a sleeping Rest' overstates it: the Rest's touch-hold power-off is a soft off, not deep sleep (notes/recovery-reset.md).
