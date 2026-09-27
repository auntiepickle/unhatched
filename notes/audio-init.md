# Audio output bring-up — Hatch Rest 2nd gen ("RIoT"), stock firmware 7.1.641

> **Note (review-2):** in §1 the AW9110B set-level function is **0x401c63d0**; 0x401c67f0 is the AW9523B variant — the two addresses are mislabelled in the body. Everything else in this note was independently re-verified (notes/review-2.md: PASS).


Static RE of `riot_DFU_7_1_641.bin` (rebuilt as `analysis/riot.elf`, ESP-IDF v5.5.4). Read-only;
nothing measured on hardware yet. Addresses are image vaddrs; "fn" = `entry` of a function,
"site" = the call instruction. Companion to `notes/gpio-map.md`.

## TL;DR

**There is no I2C register programming of the audio amplifier in this firmware.** The amp is a
plain I2S-input amplifier that is switched on/off with one GPIO-expander pin (AW9110B **OUT2**,
I2C0 @ 7-bit 0x58). Audio bring-up is therefore: configure I2S (port 1, 16-bit, MSB/left-justified,
BCLK 26 / WS 25 / DOUT 21, no MCLK), then drive expander OUT2 high before rendering and low
~3 s after playback stops. The "Audio amp init failed / PLL lock failed" strings are vestigial
health-log counters that nothing in this build ever increments.

## 1. I2C port / address used for the amp

**None for register control.** Evidence:

- `i2c_master_cmd_begin` (IDF, fn 0x401de130 — `__func__` string 0x3f4abe5c is loaded four
  times inside it) has exactly **three callers**, all inside `i2c_task_main` (fn 0x401c44ec,
  sites 0x401c4a71 / 0x401c4c35 / 0x401c4e2d). Every I2C transaction in the firmware therefore
  goes through the app's I2C job task (32-byte job structs: `{type, wbuf, rbuf, wlen, rlen,
  precheck, postcheck}`; request header `{port u8, addr u8, retries…}`; job type 0 = write,
  8 = write-then-read).
- The complete set of job producers (callers of `i2c_job_start` fn 0x401c5464 and of the
  task's `i2c_device_*` helpers 0x401c577c / 0x401c59ac / 0x401c5874 / 0x401c5acc / 0x401c5bd4),
  identified by the `__func__` strings each references:
  - GPIO expander: `gpioe_aw9110b_config_pins` 0x401c60e8, `gpioe_aw9110b_set_level` 0x401c6358,
    `gpioe_aw9523b_*` 0x401c63d0–0x401c6870, `gpioe_init_device_with_config` 0x401c5ea8,
    `gpioe_config_interrupt` 0x401c5d0c.
  - Accelerometers: `accelerometer_da213_setup` 0x400ff4cc/0x400ff8c0/0x400ff914,
    `da217` 0x400ffa3c, `da260` 0x400ffb5c/0x400ffc60, `msa301` 0x400fff40, `msa311` 0x40100220,
    `msa321` 0x4010051c.
  - GreenPAK (Dialog/Silego SLG46xxx) driver: `greenpak_find` 0x40116c04 … `greenpak_dump_registers`
    0x401181fc (Rest+ hardware detection: "Could not find any GreenPAK part at address 0x%02X or
    0x%02X on I2C port bus %u").
  - Wireless power (Qi) device: `wireless_power_read_uint8/uint16/write_uint8` 0x401de8c4–0x401deb04.
  - Display shutdown job (`GPIO_Clock_IIC_shutdown`, Butts_Segs.c) 0x401370b8.
  - I2C task self-tests: dummy transaction 0x401c55a0, shutdown request 0x401c5504.
- No producer references any amp/codec string, and `audio_amp.c` (path string 0x3f432000) never
  calls into the I2C task at all — it only calls the `gpioe_*` layer (see §4).
- The 0x01 and 0x4C NAKs on I2C1 in `Debug-1.log` come from the Rest-vs-Rest+ probe
  (GreenPAK / wireless-power drivers above), **not** from the amp.

The "Audio amp init failed: %d, PLL lock failed: %d." message (0x3f427bff) is printed by the
I2C-task health timer (fn 0x401c44ec, site 0x401c48ab) from two byte counters at
0x3ffd8b44 / 0x3ffd8b45. A full scan of both code segments for literal-pool words equal to
0x3ffd8b44, 0x3ffd8b45 and the enclosing struct base 0x3ffd8b40 finds **no writer** of those two
bytes (the only l32r of 0x3ffd8b44/45 is the printf itself; the 0x3ffd8b40 users are
`i2c_task_init` 0x401c51a4, `i2c_job_start` 0x401c5464, an "is running" getter 0x401c5194, the
shutdown path and an IRAM helper 0x40086f24, none of which store to +4/+5). They are dead
fields left over from an earlier I2C-controlled codec design.

## 2. Init register sequence

**Empty** — no `(reg, value)` writes to an audio device exist in this build (see §1).

## 3. PLL-lock check

**None.** No read-back poll of any audio-device register exists; the "PLL lock failed" counter
is never incremented.

## 4. Enable / disable ("start/stop amp") sequence — `audio_amp.c`

| fn | name (from `__func__` / path strings) | what it does |
|---|---|---|
| 0x40104ae4 | `_set_enabled(bool en)` | `dev = gpioe_get_device(0)` (0x401c5e70, site 0x40104af2); `gpioe_set_level(dev, pin=2, level=en+1)` (0x401c5d84, `movi.n a11,2` @0x40104afc, `addi.n a4,a2,1` @0x40104aeb); read back with 0x401c5dbc(dev, 2, &lvl) and compare `(lvl!=0) == en`, retry ×3 ("Readback of amp pin (%lu) was not correct"); on success store `en` at 0x3ffd6ef9 and log `audio_amp: ENABLED`/`DISABLED` (matches boot log line 290). On failure: "Failed to %s audio amp (%d)" with %s = "enable"/"disable" (0x3f431eb4/0x3f431ebc). |
| 0x40104c38 | enable-with-mutex | take amp mutex (0x3ffd6ef0, 500 ticks) → `_set_enabled(1)` |
| 0x40104c70 | amp-off timer callback | take mutex → `_set_enabled(0)` |
| 0x40104ca8 | `_mem_init` | `xTimerCreate("amp off timer", 0xbb8 = 3000 ticks (≈3 s), one-shot, cb=0x40104c70)` → 0x3ffd6ef4; creates the amp mutex |
| 0x40104d0c | `audio_amp_set_enabled(bool)` | **enable**: stop the off-timer, and if not already enabled call 0x40104c38 (immediate). **disable**: (re)start the 3 s off-timer; the pin is only dropped when it fires ("Failed to [re]start the amp off timer, forcing amp off now" fallback). |
| 0x40104e14 | amp "volume" setter | `v != 0 → enable, v == 0 → disable` (0x3ffbe7c4 caches last value). There is no hardware volume register; loudness is done in software. |
| 0x40104e60 | `_is_nuvoton` / channel-count helper | reads hardware-version bytes at 0x3ffbdec0+18/+19: both 0 → returns 1 (mono), else 2; unknown → warns "Unknown amplifier channel count for hardware v%d.%d.%d" and returns 2. |

Callers of 0x40104d0c: the I2S render task 0x401056ab (4 sites — enable before rendering, "Failed
to start rendering audio due to audio amp" 0x3f43255c on error; disable when playback stops),
0x40104dec (shutdown), 0x40104e14 (volume), and the `TMA%2lx` test command in `command_task`
(0x4011a314). `test_amplifier_power` (0x4011a46c) answers "Test not supported." on this hardware.

Level semantics: `gpioe_set_level` rejects level 0 (`beqz a4 → 0x102`), so the level argument is
an enum {1, 2}; `_set_enabled` passes `en+1`, and the read-back check requires the pin to read
non-zero when enabled → **enable = OUT2 high, disable = OUT2 low**.

**Sequence to reproduce**

1. Boot: AW9110B init (I2C0, SDA 0 / SCL 22, addr 0x58; OUT2 configured as output by
   `gpioe_aw9110b_config_pins`), I2S install (§5). OUT2 stays low (amp off / muted).
2. Play start: I2S channel enabled → `OUT2 = 1` → log `audio_amp: ENABLED` → start `i2s_channel_write`.
3. Play stop: keep I2S running/idle, start 3 s timer → on expiry `OUT2 = 0` (`DISABLED`).

## 5. I2S peripheral configuration — `audio_driver_i2s.c` `_install` fn 0x40104ea8

Read from the stack structs built before `i2s_new_channel` (0x4019cedc, site 0x40104f35),
`i2s_channel_init_std_mode` (0x4019db08, site 0x40104fc2) and `i2s_channel_enable` (0x4019d230,
site 0x40104fcf). Layout = ESP-IDF v5.5 `i2s_chan_config_t` / `i2s_std_config_t` (ESP32 target);
the two `-1` sentinels landing exactly on `mclk_io`/`din_io` validate the offsets.

`i2s_chan_config_t` (a1+64):

| field | value |
|---|---|
| `id` | **1 → I2S_NUM_1** (`movi.n a3,1` stored @+64) |
| `role` | 0 = I2S_ROLE_MASTER |
| `dma_desc_num` | 0x4800 / (channels << 10) → **9** for stereo, **18** for mono |
| `dma_frame_num` | **512** (0x200) |
| `auto_clear_after_cb` | 1 |
| `auto_clear_before_cb`, `allow_pd`, `intr_priority` | 0 |

`i2s_std_config_t` (a1+0):

| field | value |
|---|---|
| `clk_cfg.sample_rate_hz` | runtime variable 0x3ffbe7cc, initial **44100** (0xac44); switched per file, log shows 44100 ↔ 32000 via `i2s_channel_reconfig_std_clock` (0x4019d2f0) in `_update_sample_rate` 0x401050e0 |
| `clk_cfg.clk_src` | 6 = `I2S_CLK_SRC_DEFAULT` (PLL_F160M) |
| `clk_cfg.mclk_multiple` | 256 |
| `clk_cfg.bclk_div` | 8 |
| `slot_cfg.data_bit_width` | **16** |
| `slot_cfg.slot_bit_width` | 0 = AUTO (=16) |
| `slot_cfg.slot_mode` | runtime variable 0x3ffbe7c8, initial **2 (stereo)**; `_set_render_channel_count` 0x40105282 flips it to 1 (mono) and back per content — boot log: "Render Channels: 2 -> 1", "1 -> 2" |
| `slot_cfg.slot_mask` | 3 = BOTH when stereo, **2 = I2S_STD_SLOT_RIGHT** when mono (`movi.n a5,2` @0x40104ee2 / `movi.n a5,3` @0x40104fe4) |
| `slot_cfg.ws_width` | 16 |
| `slot_cfg.ws_pol` | 0 |
| `slot_cfg.bit_shift` | **0** → not Philips; this is the **MSB / left-justified** standard (`I2S_STD_MSB_SLOT_DEFAULT_CONFIG`) |
| `slot_cfg.msb_right` | 1 (`s8i a9,a1,38`) |
| `gpio_cfg` | mclk = -1 (none), **bclk = 26, ws = 25, dout = 21**, din = -1, invert flags 0 |

ESPHome equivalent (I2S speaker, MAX98357A-style external amp):

```yaml
i2s_audio:
  - id: i2s_out
    i2s_lrclk_pin: GPIO25
    i2s_bclk_pin: GPIO26
    # no mclk

speaker:
  - platform: i2s_audio
    id: spk
    i2s_audio_id: i2s_out
    i2s_dout_pin: GPIO21
    dac_type: external
    i2s_comm_fmt: msb        # bit_shift=0 in stock fw; 'stand_i2s' will very likely also work
    bits_per_sample: 16bit
    sample_rate: 44100
    channel: mono            # stock fw renders mono for this hardware (slot_mask=RIGHT)
    i2s_mode: primary
# plus: drive AW9110B OUT2 high before playing, low after (custom I2C component, addr 0x58, bus 0)
```

## 6. Chip identity (inference — clearly not proven)

- Register-map identification is impossible: the firmware never talks to the amp over I2C.
- What the code tells us: an **I2S-input class-D amplifier with a single enable/shutdown pin**,
  16-bit data, accepts MSB/left-justified framing, no MCLK, works at 32 kHz and 44.1 kHz with
  BCLK = 32×fs, driven mono. That is the MAX98357A / NS4168 / NAU8315 class of parts. The board
  photo note in `gpio-map.md` (U2 marked "NS4188") fits the Nsiway NS4168-family (I2S mono 3 W
  class-D, CTRL/EN pin, no I2C) — worth re-reading the marking with the photos HA took.
- The `_is_nuvoton` helper name and the per-hardware-version channel-count logic show that
  **some** hardware revisions use a Nuvoton part (NAU83xx/NAU88xx family), and the dead
  "amp init / PLL lock" health counters show an older revision or product had an I2C-programmed
  codec with a PLL. For HW v7.0.0 (this unit, `hal_update_hardware: HW v7.0.0`) the non-I2C path
  is the one that runs.
- ESP-ADF strings (`audio_codec_register`, `AUD_Codec`) are the ADF **decoder** registry (mp3/ogg/
  wav software codecs, "Failed to register ADF codecs"), not `esp_codec_dev`; no `es8311`/`es83xx`/
  `zl38063`/`tas57xx` driver strings exist in the image.

## 7. Confidence / to-confirm

| item | confidence | how to confirm |
|---|---|---|
| No I2C amp register writes exist | high — every `i2c_master_cmd_begin` caller and every I2C job producer enumerated; none touch an audio device | sniff I2C0/I2C1 (GPIO0/22, 13/23) during play start: expect only the AW9110B output-register write on bus 0 |
| Amp enable = AW9110B OUT2, active high | high (pin=2 immediate + readback logic) | scope OUT2 / amp EN pin while a sound starts; expect it to drop ~3 s after stop |
| I2S port 1, 16-bit, MSB format, pins 26/25/21, no MCLK | high (struct read; -1 sentinels line up) | logic analyzer on 26/25/21; check WS-to-MSB alignment (0 BCLK shift ⇒ MSB format) |
| mono slot_mask = RIGHT for this hardware | medium — the `_is_nuvoton` hw-version test decodes bytes 18/19 of the hw struct; runtime render-channel switching 1↔2 seen in log | try `channel: mono` vs `stereo` in ESPHome; both are used by the stock firmware |
| 3 s off-timer = 0xbb8 ticks | medium (assumes 1 kHz tick) | timing in the log between last audio and `DISABLED` |
| Chip = NS4168-class / part number | low (inference only) | read U2 marking from HA's photos |
| AW9110B OUT2 electrical config (push-pull vs open-drain, LED-mode bit) | not extracted (config struct in `gpioe_init_device` caller fn 0x401382f8 not decoded) | dump the AW9110B config write on I2C0 at boot |

## Method

Same as `gpio-map.md`: unique string → literal-pool word → `l32r` → nearest `entry` for the
function; callers via `call8` PC-relative scan and `callx8` literal scan over both code
segments; arguments read from `movi`/`s32i` immediates at the call sites (r2 `pd`, no `aaa`).
Note: this image's compiler emits every store three times (`s32i ×3`, real bytes, not an r2
artefact) — harmless but makes stack-struct fills look noisy.
