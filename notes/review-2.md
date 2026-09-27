# Independent review #2 — Hatch Rest 2nd gen, fw 7.1.641 (2026-09-27)

Reviewer: independent reviewer #2 (blind re-derivation, then comparison).
Inputs used in Phase 1: `analysis/riot.elf`, `analysis/segments.txt`, `analysis/strings.txt`,
`extracted/Debug-1.lines`, `firmware/riot_DFU_7_1_641.bin`. Tools: radare2 6.2 (`pd` only, no
`aaa`), own Python l32r/call8 indexer over the `.bin` using the `segments.txt` file offsets
(they are correct for the `.bin`: the DRAM `.data` structs, pin tables and UART cfg read at those
offsets all decode to sane values).

## 0. Process statement

**Phase 1 was done blind.** I derived every fact in §1 from the binary and the boot log before
opening anything under `notes/` or either `hatch-rest*.yaml`. Only after §1 was complete did I read
`notes/gpio-map.md`, `audio-init.md`, `hardware-details.md`, `flash-layout-nvs.md`,
`ls-ledc-group.md`, `audit.md`, `flash-paths.md`, `tm1652-display.md`, `manual-spec.md`,
`recovery-reset.md` and both YAMLs, and ran `esphome config` on both. Where §1 and the repo
differ, §3/§4 say so.

Notation: "fn" = function `entry`, "site" = instruction address. Stores in this image are
emitted three times (`s32i ×3`) — real bytes, not an r2 artefact.

## 1. Phase-1 fact sheet (derived blind, with evidence)

### 1.1 I2S (audio_driver_i2s.c `_install`, fn 0x40104ea8)
- `i2s_new_channel` = callx8 0x4019cedc @0x40104f35 (callee references "i2s_common"/"i2s_new_channel");
  `i2s_channel_init_std_mode` = 0x4019db08 @0x40104fc2 ("i2s_std"/"i2s_channel_init_std_mode");
  `i2s_channel_enable` = 0x4019d230 @0x40104fcf.
- `i2s_chan_config_t` @a1+64: **id = 1 (I2S_NUM_1)**, role 0 (master), dma_desc_num = 0x4800/(ch<<10)
  (18 mono / 9 stereo), dma_frame_num 0x200, auto_clear 1.
- `i2s_std_config_t` @a1+0: sample_rate ← global 0x3ffbe7cc (runtime 44100/32000, log
  "Sample Rate: 44100Hz -> 32000Hz"), clk_src 6 (PLL_F160M), mclk_multiple 256, bclk_div 8,
  **data_bit_width 16**, slot_bit_width 0 (auto), slot_mode ← 0x3ffbe7c8 (1 mono / 2 stereo),
  slot_mask **2 = RIGHT when mono** (`movi.n a5,2` @0x40104ee2), 3 = BOTH when stereo, ws_width 16,
  **ws_pol 0, bit_shift 0** (zeroed by the loop @0x40104f42), **msb_right 1** (`s8i a9,a1,38`),
  **mclk −1, bclk 26, ws 25, dout 21, din −1**. ⇒ `I2S_STD_MSB_SLOT_DEFAULT_CONFIG` (left-justified,
  NOT Philips) with slot_mask overridden to RIGHT for mono.

### 1.2 Amp enable (audio_amp.c)
- No I2C codec. `_set_enabled(en)` fn 0x40104ae4: `gpioe_get_device(0)` 0x401c5e70, then
  `gpioe_set_level(dev, pin=2, en+1)` 0x401c5d84 (`movi.n a11,2` @0x40104afc, `addi.n a4,a2,1`
  @0x40104aeb), read-back 0x401c5dbc, up to 3 retries. Log "audio_amp: ENABLED/DISABLED".
- Level enum: `gpioe_aw9110b_set_level` fn 0x401c63d0 rejects 0, **1 = clear bit (LOW), 2 = set bit
  (HIGH)** (`bnei a4,1` @0x401c642c). ⇒ **amp on = AW9110B OUT2 HIGH**.
- Off delay: `_mem_init` fn 0x40104ca8 creates "amp off timer" with period **0xbb8 = 3000 ticks**
  (1 ms tick ⇒ 3 s); callback fn 0x40104c70 → `_set_enabled(0)`.
- The "Audio amp init failed / PLL lock failed" line is a health-stats printf in i2c_task_main
  (fn 0x401c44ec @0x401c48ab) of counters 0x3ffd8b44/45; no writer in app code (the only other
  literal hit, in 0x4019fe44, is sdmmc code).

### 1.3 LEDC (LED_task_main fn 0x40139efc; `.data` structs read from the .bin)
- Timer @0x3ffbf6e8 = {speed 0 (HIGH_SPEED), **12-bit**, timer 0, **19500 Hz**, clk auto}.
- Channels: @0x3ffbf658 {**GPIO5**, ch0}, @0x3ffbf67c {**GPIO18**, ch1}, @0x3ffbf6a0 {**GPIO19**, ch2},
  @0x3ffbf6c4 {**GPIO4**, ch3}; all HIGH_SPEED/timer0; `ledc_channel_config` 0x401a461c @0x40139f25/2b/31/37;
  `ledc_fade_func_install(0)` @0x40139f3c.
- Duty ceilings — fade helper fn 0x401392fc(fade, v0, v1, v2, v3) → `ledc_set_fade_time_and_start`
  0x401a4cf0: **ch0 (GPIO5) = v0>>5 (max 2047/4095 = 50 %)** @0x40139321; **ch1 (GPIO18) = v1*3>>7
  (max 1535 = 37.5 %)** @0x40139329/2e; **ch2 (GPIO19) = v2>>6 (25 %)** @0x4013933a; **ch3 (GPIO4) =
  v3>>6 (25 %)** @0x4013934f. Raw (unscaled) path only when byte [0x3ffbdec0+17] == 5 (`.data`
  default 3; this unit is HW 7.0.0). LED_task_main's own "case 2" path @0x4013a098..0x4013a0d9 uses
  >>5 on all four channels (test/raw path, all ≤ 50 %).
- Colour order (medium-high confidence): colour engine fn 0x40139748(r,g,b,w,i,flags) builds the fade
  message {@0=v0, @2=v1, @4/@6=v2/v3}; in the r≠0 branch (0x401398d9..0x40139915) the per-colour
  gamma helper 0x40138d28 is applied in the order value=a10(r-derived) k=203 → v0, a3(g) k=238 → v1,
  a9 k=0x195 → v2, a5(w) k=0x163 → v3. Fade task fn 0x40139464 reads @0/@2/@4/@6 and calls 0x401392fc.
  ⇒ **R = GPIO5 (50 %), G = GPIO18 (37.5 %), B = GPIO19 (25 %), W = GPIO4 (25 %)**. 0x40138d28's output
  is normalised to 0..65535 (mul by 65535.0f) so the gamma curves add no extra ceiling.
- Second LEDC group in hal_check (fn 0x401382f8, only when hw_type==1): LOW_SPEED timer
  {12-bit, timer0, **171 Hz**}, channels {GPIO32 ch2}, {GPIO13 ch1}, {GPIO23 ch0}, duty 0x800 (50 %).

### 1.4 UARTs
- UART0 console fn 0x40115218: `uart_param_config(0, cfg@0x3f481dd4)` = {**115200**, 8 data, no parity,
  1 stop, no flow, APB}; `uart_set_pin(0,-1,-1,-1,-1)` ⇒ default GPIO1 TX / GPIO3 RX.
- UART1 (hal_check fn 0x401382f8): `uart_config_t` @a1+196 = {75<<8 = **19200**, data_bits 3 (8),
  **parity 3 (ODD)**, stop 1, flow 0, APB}; `uart_param_config(1)` @0x40138557; `uart_set_pin(1, **TX 27**,
  −1, −1, −1)` @0x40138564; `uart_driver_install(1, 256, 256, 0, 0, 0)` @0x40138575; then writes
  `08 00 00 00 00 00` and `18 00` ⇒ TM1652 display (data cmd 0x08, control cmd 0x18).

### 1.5 SD (hatch_sd_init / `_mount_sd` fn 0x4010e1e8)
- `gpio_set_pull_mode(14, PULLUP_ONLY)`, `(15, PULLUP_ONLY)`, `(2, PULLUP_ONLY)` @0x4010e224/22b/232.
- `sdmmc_host_t` template @0x3f4818c8 = {flags 0x37, **slot 1**, 20000 kHz, …} then flags ← **0x21
  (1BIT|DEINIT_ARG)**, max_freq_khz ← **0x9c40 (40 MHz)**; slot cfg template @0x3f48192c (matrix-layout
  {6,11,7,8,9,10,16,17,5,18,cd −1,wp −1,width 0,flags 0}, width byte @+48 forced to 1);
  mount cfg @0x3f481ae0 = {format 0, max_files 5, alloc 32768}; `esp_vfs_fat_sdmmc_mount("/mnt")`
  = 0x401c98ec @0x4010e2d0. ESP32 slot 1 IOMUX ⇒ **CLK 14 / CMD 15 / D0 2, 1-bit**.
- Power: SD `_set_enabled` fn 0x4010de70 → `gpioe_set_level(dev, **pin 1**, off → 1 (LOW) @0x4010debb,
  on → 2 (HIGH) @0x4010df10)`; 1 s stabilisation delay (log). ⇒ **OUT1 = SD power, HIGH = on.**

### 1.6 I2C (i2c_task_init fn 0x401c51a4)
- Port 0: `i2c_config_t` {master, **SDA 0, SCL 22**, pull-ups 0, **400 kHz** (0x61a80)} → `i2c_param_config`
  0x401ddb2c @0x401c51db, `i2c_driver_install(0,…)` @0x401c522f.
- Port 1 only if hw_type == 2 (`beqi a10,2` @0x401c525a): {SDA 13, SCL 23, 400 kHz} @0x401c5287.
- Device addresses: expander **0xB0 (8-bit) = 0x58 7-bit** on port 0 (`movi a8,-80` @0x401c6080;
  log "GPIO expander initialized at address 0xB0 on port 0"); accelerometer probe NAK at 0x4C
  (MSA301 8-bit) then "Found accelerometer model DA213" (0x4E 8-bit); 0x01 = dummy-transaction probe.
  No audio device address anywhere.

### 1.7 GPIO expander = AW9110B, type 0 (probe fn 0x401c602c: `gpioe_init_device(0)` from hal_check @0x40138494)
- Pin table @0x3f4a800c (u32×10): **[1,1,1,1,0,0,0,0,0,1]** → OUT0-3 output-low, OUT4-8 input, OUT9 output-low.
- `gpioe_aw9110b_config_pins` fn 0x401c60e8 sequence (read = 0x401c5874, write = 0x401c577c):
  1. read 2 B @0x04 → CONFIG_P0 bit(i−4) = 1 for OUT4-8, 0 for OUT9; CONFIG_P1 bits 0-3 = 0 → write 2 B @0x04
     ⇒ **0x04 = (rd & ~0x3F)|0x1F, 0x05 = rd & ~0x0F**. (Direction bit **1 = input, 0 = output**.)
  2. read 2 B @0x02 → set bit only for entry==2 (none) ⇒ **0x02 = rd & ~0x3F, 0x03 = rd & ~0x0F** (all low).
  3. read 2 B @0x06 → clear bit for every input ⇒ **0x06 &= ~0x1F** (INT enabled on OUT4-8, 0 = enabled); 0x07 untouched.
  4. read 1 B @0x11 → **|= 0x10** (GPMD: OUT4-9 push-pull) → write ("Failed to set AW9110B OUT4-OUT9 output mode").
  No 0x7F soft reset and no 0x12/0x13 writes anywhere in the driver region (grep for movi 0x7f: none).
- Bit map @0x3f4a80d8 (u16×10): OUT0-3 = 0x100/0x200/0x400/0x800 (= P1 = regs 0x01/0x03/0x05 bits 0-3),
  OUT4-9 = 0x01..0x20 (= P0 = regs 0x00/0x02/0x04 bits 0-5).
- Pin roles (all `gpioe_set_level(dev, pin, enable+1)` ⇒ HIGH = on):
  **OUT0 = LED enable** (`hal_enable_leds` fn 0x401388ac, `movi.n a11,0; addi.n a12,a2,1` @0x40138964/66),
  **OUT1 = SD power** (§1.5), **OUT2 = amp** (§1.2), **OUT3 = ID_OUT** (`hal_enable_id_out` fn 0x40137ff3,
  `movi.n a11,3; addi.n a12,a2,1` @0x40138101/03), **OUT4-8 = inputs** (INT-enabled, buttons),
  **OUT9 = touch-controller enable** (fn 0x40138a44, `movi a11,9; addi.n a12,a6,1` @0x40138ada/dc).
- INT: `gpioe_config_interrupt` fn 0x401c5de0 → helper 0x401c41a0(**34**, intr 2 NEGEDGE, pull 3 = none,
  isr, arg) → `gpio_config` + `gpio_isr_handler_add` @0x401c4233 (the only ISR registration).

### 1.8 Other GPIOs (helper 0x401c4118(pin, pull): 0 = pull-up, **1 = pull-down** (`s32i a3,a1,16` = pull_down_en @0x401c4194), 2 = both, 3 = none; it calls `gpio_reset_pin` then `gpio_config` INPUT)
- **GPIO33 TOUCH: (33, 1) ⇒ INPUT + PULL-DOWN** @0x401384b6..ba ("Failed to configure TOUCH GPIO input").
- **GPIO36 CONNECT: (36, 3) ⇒ INPUT, floating** @0x401384de..e2 ("Failed to configure CONNECT GPIO input").
- GPIO35 = ADC1_CH7 (atten 3, 12-bit) hw-ID read while OUT3 toggles (0x40138602..0x40138659).
- GPIO0/32/13/23 probed as inputs with pull-down by `hal_riot_check_i2c_pins` fn 0x4013819c (gpio_config masks 1<<0, 1<<32 …).
- GPIO0: also `gpio_set_direction(0, OUTPUT)` + `gpio_set_level(0, 1)` in fn 0x40133238 (reset path).
- Deep sleep (state_shutdown fn 0x40134948): `bnei a10,2` @0x40134961 — **hw_type ≠ 2 (Rest) path**: " OFF"
  on display, 'PIKS' (=“SKIP”) → RTC_SLOW_MEM 0x50001ffc, `ulp_load_binary` (0x401d583c), **`adc1_config_channel_atten(0 = GPIO36, 3)`**,
  `adc1_config_width(12)`, `adc1_ulp_enable`, RTC_SLOW_MEM[0x8c] = **666**, [0x90] = **117 + 0xb00 = 2933**
  (`movi a9,117; addmi a9,a9,0xb00` @0x40134a1a/1d), `rtc_gpio_isolate(0,2,12,15,36)`, `ulp_run`,
  `esp_sleep_enable_ulp_wakeup()` (ESP_ERROR_CHECK string @0x40134a75), `esp_deep_sleep_start` via 0x400835d0
  @0x40134a8d. hw_type == 2 (Plus) path writes the RTC magic and returns without sleeping.
  Callers of 0x40134948: fn 0x40119c30 (12-byte wrapper, referenced only from a rodata table entry
  {0x40119c30, 0x3054} @0x3f4824c0 — table dispatch, not traced further) and fn 0x401d4920
  (`power_task_service`, GreenPAK/battery = Plus).
  666 raw @ 11 dB ≈ 0.5–0.55 V; 2933 ≈ 2.3 V.

### 1.9 NVS / partitions / OTA
- Hatch wrappers: `_nvs_read_blob` 0x400d9ba4, `nvs_read_u8/u16/u32` 0x400da1b0/118/080, `nvs_read_str`
  0x400da248, store blob 0x400da674, store str 0x400da5c8, store u8 0x400da51c, remove 0x400da308.
- Namespace **"NVSC"**: blobs **PUB, PRV, PEM** (fn 0x40135b50 dereg path overwrites them with
  "123456789012345678901234567890"; JSON handler fn 0x4010417c "Got certificate / Got Public Key / Got Private Key"
  stores them); str keys **WFS** (Wi-Fi SSID) and **WFP** (Wi-Fi password) — bytes @0x3f416d4e..0x3f416d55
  = `WFP\0WFS\0` (3-char strings are missing from strings.txt), plus SSID2/SSID3, IS_ENT1-3, CERT_V1-3,
  IDENT1-3, USER1-3, E_PASS1-3, E_PIN1-3, CONN1-3, NLR/NLG/NLB/NLW/NLI (u16), STR_BRIGHT, DISP_FLAG,
  TZO/TZP, AUTH_KEY, SESSION_ID(_VER), LOG_BITS, SD_LOG_PTR, WIFI_RST(_CNTR), BO/TIME, OWN, OTA, CERT_VALID, NUL.
  Other namespaces: "crashdumpcrc"/crashdump_crc32, "ACTION"/DEBUG_LOCK. `_derive_key` fn 0x401d517c
  (HKDF, "hatch-encryptor-v1", "Hatch-WRS-8087-encryptor-salt-v1", BT-MAC + eFuse-BLK3 salt) is the
  at-rest encryptor for the enterprise-credential blobs.
- Partition labels looked up: **"samples"** (@0x3f401d80, 6 refs; log: @0x800000, 8 MiB, also crashdump),
  **"factory"** (@0x3f4103a9, fn 0x4010a878 → validity check; log "Checking validity of partition factory"),
  **"phy_init"** (IDF). No "coredump"/"nvs_key"/"storage" labels.
- OTA: `esp_ota_get_next_update_partition` 0x40181750 (callers 0x40109ab8 OTA task, 0x401330cc revert),
  `esp_ota_set_boot_partition` error string @0x3f40feec, "Passive OTA partition not found"; ⇒ standard
  two-slot OTA via otadata. **Rollback marking present**: fn 0x4010a5e8 → 0x4018197c =
  `esp_ota_mark_app_valid_cancel_rollback` (12-byte wrapper calling `esp_ota_current_ota_is_workable(1)`
  0x40181894, which holds "Rollback is not possible…"/"Rollback to previously worked partition") → log
  "Marked primary CPU image (v7.1.641) as valid; rollback cancelled"; fn 0x4010a5a8 can call
  `esp_ota_mark_app_invalid_rollback_and_reboot` 0x40181988.

### 1.10 Security posture
- **eFuse write exists**: `_efuse_salt_component` in fn 0x401d517c: `esp_efuse_get_coding_scheme(3)`
  0x400d4710 must be 0 (NONE) else "not NONE-coded; skipping"; `esp_efuse_read_block(3, buf, 0, 128)`
  0x400d412c @0x401d5306; if all 16 bytes zero → `esp_fill_random(buf,16)` 0x4013ecac @0x401d5355 →
  **`esp_efuse_write_block(3, buf, 0, 128)` 0x400d417c @0x401d5362** → re-read + memcmp verify →
  "eFuse BLK3 salt component provisioned". 0x400d417c has exactly one caller (this one); 0x400d40c8
  (write_field_blob) has exactly one caller (0x400d417c). No other eFuse writers.
- Flash encryption: only a read + warning "This device's flash is encrypted. This is highly unusual"
  in `global_inits` fn 0x400da858 (log-only).
- No `esp_secure_boot*`, `secure_version`, anti-rollback strings/logic; `ESP_ERR_OTA_SMALL_SEC_VER` is only
  the esp_err_to_name table. App desc secure_version not re-read here (image-level claim accepted).

### 1.11 Boot-log cross-check (extracted/Debug-1.lines)
Consistent with all of the above: dummy I2C on ports 0 and 1 (NAK 0x01), "RIoT Hardware found",
"GPIO expander initialized at address 0xB0 on port 0", two expected "input-only pad has no internal PU"
errors (= `gpio_reset_pin` on GPIO34 and GPIO36, the two input-only pads used), ID_OUT toggles →
"HW v7.0.0", NAK 0x4C then "Found accelerometer model DA213", "SD Card enabled" → 1 s delay → mounted
"/mnt", "Turning touch controller on", "audio_amp: ENABLED" right before playback, "Sample Rate:
44100Hz -> 32000Hz", NVS misses for (NVSC, NLR/NLG/NLB/NLW, IS_ENT1, CERT_V1..3), partition
"samples" @800000 8388608 bytes, "Checking validity of partition factory".

## 2. `esphome config` (ESPHome 2026.7.4)
- `esphome config hatch-rest-minimal.yaml` → exit 0, "Configuration is valid!" (only strapping-pin warnings for GPIO0/GPIO5).
- `esphome config hatch-rest.yaml` → exit 0, "Configuration is valid!" (same warnings). Rendered values:
  max_power 0.5/0.375/0.25/0.25, lrclk 25, bclk 26, dout 21, `i2s_comm_fmt: stand_msb`, 16 bit, 44100, mono.
- Installed source confirms `stand_msb` → `I2S_STD_MSB_SLOT_DEFAULT_CONFIG` (i2s_audio_speaker_standard.cpp:454).

## 3. Verdicts a–h

| # | Item | Verdict | Phase-1 evidence vs repo |
|---|---|---|---|
| a | YAML i2s_audio/speaker pins + `i2s_comm_fmt` | **PASS** | Binary: I2S1, BCLK 26 / WS 25 / DOUT 21, no MCLK/DIN, 16-bit, bit_shift 0, ws_pol 0, msb_right 1 = MSB slot config (§1.1). YAML: lrclk 25, bclk 26, dout 21, `stand_msb`, 16bit, mono — matches; `stand_msb` verified to select the MSB slot macro in ESPHome 2026.7.4. Stock mono uses slot RIGHT; ESPHome `mono` sends to both slots — safe. |
| b | LEDC pins/frequency + four `max_power` | **PASS** | Binary: GPIO5 ch0 (v>>5 → 50 %), GPIO18 ch1 (v*3>>7 → 37.5 %), GPIO19 ch2 (v>>6 → 25 %), GPIO4 ch3 (v>>6 → 25 %), 19500 Hz 12-bit (§1.3). YAML: 5/18/19/4 @ 19531 Hz, max_power 50/37.5/25/25 % (R/G/B/W) — matches. Colour→pin order R5/G18/B19/W4 independently supported by the gamma-helper call order in fn 0x40139748 (medium-high). |
| c | YAML AW9110B on_boot sequence vs stock driver | **PASS** (with one deliberate deviation, safe) | Stock (§1.7): RMW 0x04/0x05 → 0x1F/0x00 (1 = input), RMW 0x02/0x03 → 0x00/0x00, RMW 0x06 → clear bits 0-4 (INT enabled), RMW 0x11 → |= 0x10; no 0x7F, no 0x12/0x13. YAML: RMW 0x11 |= 0x10 ✓, 0x03 = 0x00 ✓, 0x02 = 0x00 ✓, 0x05 = 0x00 ✓, 0x04 = 0x1F ✓, no 0x7F/0x12/0x13 ✓; register/bit map (P1 bits 0-3 = OUT0-3 via 0x01/0x03/0x05, P0 bits 0-5 = OUT4-9 via 0x00/0x02/0x04) ✓; dir-bit polarity 1 = input ✓. Deviation: YAML writes 0x06 = 0x3F / 0x07 = 0x0F (interrupts **masked**) where stock enables INT on OUT4-8 — intentional (buttons unused, GPIO34 not configured) and harmless. OUT2 = amp (0x03 bit 2) ✓, OUT0 = LED enable (0x03 bit 0) ✓. Order differs from stock (stock: dir → out → int → ctl; YAML: ctl → int → out → dir) — no functional consequence since outputs are written low before being made outputs. |
| d | GPIO33 touch pull direction | **PASS** | Binary: helper arg 1 = pull_down_en → INPUT + PULL-DOWN (§1.8). YAML stretch section: `pulldown: true`, active-high, no inversion — matches. |
| e | GPIO36 = power/connect button + ULP/ADC wake ≈0.5 V | **PASS** (mechanics) / **UNVERIFIABLE** (reachability on the Rest) | Binary: GPIO36 configured floating input "CONNECT"; state_shutdown's hw_type≠2 path programs the ULP with ADC1_CH0 = GPIO36, thresholds 666 (≈0.5 V) and 2933, `esp_sleep_enable_ulp_wakeup`, deep sleep (§1.8) — audit's numbers confirmed (117+0xb00 = 2933). What I could not settle statically: whether the Rest's user power-off ever calls state_shutdown (its two callers are a table-dispatched wrapper 0x40119c30 and the Plus power task). audit.md says it is the Rest path; recovery-reset.md says the Rest never deep-sleeps — see §4. Not first-flash relevant. |
| f | eFuse BLK3 burn; no secure-boot / anti-rollback enforcement | **PASS** | Binary: `esp_efuse_write_block(3, random16, 0, 128)` @0x401d5362 inside the WPA-Enterprise key-derivation path, gated on BLK3 NONE-coded and all-zero (§1.10) — claim verified. Flash-encryption check is log-only; no secure-boot/secure_version logic; rollback marking (`esp_ota_mark_app_valid_cancel_rollback`) is present but is IDF's normal OTA rollback, not anti-rollback enforcement. Repo statements match. |
| g | NVS identity/creds keys; OTA slot/otadata/rollback marking | **PASS** | Binary: NVSC/PEM, PRV, PUB blobs (fn 0x40135b50, 0x4010417c); NVSC/WFS, WFP strings (bytes @0x3f416d4e); OTA via `esp_ota_get_next_update_partition` + `esp_ota_set_boot_partition`; `factory` (subtype 0x20) only validated at boot; rollback cancelled once cloud-connected (§1.9). Matches flash-layout-nvs.md and audit.md. Minor: PASS2/PASS3 not found as literals (flash-layout-nvs lists them; audit already flags this). |
| h | Contradictions / missing | see §4 | Nothing found that contradicts the first-flash (Wi-Fi + light) or audio configuration. Items below are documentation-level. |

## 4. Contradictions found and items missing

Contradictions (none affect the first flash or the audio config):
1. **gpio-map.md §Pin table (GPIO33)** and **hardware-details.md §4/§5** still state "input with pull-up"
   in their body text; the binary says INPUT + PULL-DOWN (helper arg 1 → `pull_down_en`). Both files carry an
   "Audit corrections" footer that fixes it, but the body is stale. The YAML already uses `pulldown: true`.
2. **audit.md B.1 vs recovery-reset.md §2.2** disagree on whether the Rest ever deep-sleeps. Binary facts:
   the deep-sleep/ULP code is in the **hw_type ≠ 2** branch of state_shutdown (i.e. it is the Rest-shaped
   branch, the Plus branch returns early), but its only callers are a table-dispatched wrapper (0x40119c30,
   referenced from rodata @0x3f4824c0) and the Plus power task. So "it is the Rest path" (audit) and "the Rest's
   user power-off never reaches it" (recovery-reset) can both be true; audit.md's "the only thing that can turn a
   sleeping Rest back on" overstates what was shown. Unresolved; bench-observable.
3. **audio-init.md §1** lists `gpioe_aw9110b_set_level` as fn 0x401c6358 and `gpioe_aw9523b_*` as
   0x401c63d0–0x401c6870. The binary: 0x401c63d0 is the AW9110B set-level (pin ≤ 9, mask table 0x3f4a80d8,
   `__func__` "gpioe_aw9110b_set_level"), 0x401c67f0/0x401c6870 are the AW9523B set/get. hardware-details.md
   and audit.md have the right address; the pin/level conclusions are unaffected.
4. **gpio-map.md** body still says the amp is I2C-configured ("The amp is configured over I2C by the stock i2c
   task") and that GPIO13/23 are I2C1 on this unit; both are corrected in later sections/notes. Not YAML-relevant.
5. **hardware-details.md §7** says `analysis/segments.txt` has stale offsets. For the `.bin` the offsets are
   correct (all my table reads used them and decode cleanly); audit.md already notes this.

Missing from the repo (informational; nothing blocking):
- The unit's real hardware-variant byte at 0x3ffbdec0+17 at runtime (the fade helper uses the unscaled
  path when it is 5). `.data` default is 3; HW 7.0.0 presumably keeps the scaled path. If someone later
  raises `max_power`, this is the value to check on the bench.
- The AW9110B interrupt registers: YAML masks INT (0x06 = 0x3F, 0x07 = 0x0F) although stock leaves 0x07
  untouched and enables INT on OUT4-8; documented as intentional in the YAML comment, but the stretch
  "buttons" section tells the reader to `wr(0x06, 0x00)` — correct.
- The LED_task_main "case 2" raw path (all channels >>5) is not described anywhere; it is a test path
  and does not change the ceilings (≤ 50 %).
- i2c_task_init ignores its pin arguments (SDA/SCL are hard-coded 0/22 and 13/23); the notes describe
  hal_check passing pin bytes into it — harmless but imprecise.

## 5. Overall verdict

**CLEAN** — no FAIL; the only unresolved item (whether the Rest's user power-off reaches the ULP deep-sleep
path) does not affect the first flash (Wi-Fi + light) or the audio configuration. Both YAMLs validate with
ESPHome 2026.7.4; their I2S pins/format, LEDC pins/frequency/ceilings, AW9110B register sequence and bit map,
touch pull direction, and amp-enable polarity/off-delay all match my blind derivation.
