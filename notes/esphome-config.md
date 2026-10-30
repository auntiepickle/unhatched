# ESPHome config — rationale, open items, build/flash (`hatch-rest.yaml`)

> **Superseded in parts — see [docs/audio.md](../docs/audio.md), [docs/flashing.md](../docs/flashing.md), [docs/hardware.md](../docs/hardware.md) and `hatch-rest.yaml`.**
> This note describes the first draft, written before the config ran on hardware. No longer true:
> - speaker / media player at **44100** → the media player declares FLAC **48000**; 44.1 kHz plays at half speed;
> - `color_interlock: false` → it is `true`;
> - green `max_power: 75%` → the caps are R 50 %, G 37.5 %, B 25 %, W 25 %;
> - the expander bring-up (soft reset, CONFIG_P1 = 0x0A, CONFIG_P0 = 0x3F) → the config mirrors the stock init: no reset, OUT0-3 and OUT9 outputs, OUT4-8 inputs; OUT1 (SD power) is active-high;
> - "buttons, touch, TM1652, SD are commented stretch items" and "not compiled or run on hardware yet" → all are active and confirmed on hardware;
> - `buffer_duration: 500ms` → 1000 ms;
> - first flash with `esphome run hatch-rest.yaml` → the first flash was `hatch-rest-minimal.yaml`'s factory image written at 0x0 after an erase, then the full config by OTA.
>
> The sections "SD-card playback" and "Audio preparation that sounds right" at the end are current.

First-draft ESPHome configuration for the de-clouded Hatch Rest 2nd gen (RIoT Main V1.5,
HW v7.0.0). Target release: **ESPHome 2026.7.4** (installed from pacman). Every option was
checked against that release's component schemas in
`/usr/lib/python3.14/site-packages/esphome/components/` — the installed source, not memory —
plus the public docs where noted. Hardware facts come from `gpio-map.md`, `audio-init.md`,
`board-inventory.md`; the button/LED topology lives in `hardware-details.md` (in progress).

## What the first config includes

| Block | Content | Source note |
|---|---|---|
| `esp32` | `board: esp-wrover-kit`, `flash_size: 16MB`, `cpu_frequency: 240MHz`, `framework: esp-idf` | board-inventory.md |
| `psram` | `mode: quad`, `speed: 40MHz` | board-inventory.md (WROVER-E, 8 MB) |
| `wifi` + `ap` + `captive_portal`, `api` (encrypted), `ota` (esphome), `logger` | `!secret` for all credentials | — |
| `i2c` bus 0 | SDA GPIO0 / SCL GPIO22, 400 kHz, scan on | gpio-map.md |
| `on_boot` (prio 900) | AW9110B @0x58 bring-up: reset, GPIO mode, OUT0+OUT2 as outputs, everything else input, interrupts masked | gpio-map.md, audio-init.md |
| `output` ledc ×4 | R=GPIO5, G=GPIO18 (`max_power: 75%`), B=GPIO19, W=GPIO4, 19531 Hz | gpio-map.md |
| `output` template ×2 | AW9110B OUT0 (LED/boost enable), OUT2 (amp enable) via raw I2C write | gpio-map.md, audio-init.md |
| `switch` ×2 | `LED Power Enable` (ALWAYS_ON), `Amp Enable` (diagnostic) | — |
| `light` rgbw | one RGBW light, `color_interlock: false` | gpio-map.md |
| `i2s_audio` + `speaker` | BCLK 26, WS 25, DOUT 21, `stand_msb`, 16-bit, 44100, mono | audio-init.md |
| `media_player` speaker | single `announcement_pipeline` (FLAC 44100 mono), amp on/off automation with 3 s linger | audio-init.md §4 |
| commented stretch | buttons, touch, TM1652, SD, Rest+ I2C bus 1, mixer two-pipeline audio | gpio-map.md |

## Key decisions

### Framework / board / PSRAM

- **`framework: type: esp-idf`** is mandatory: the `i2s_audio` speaker and the `speaker`
  media_player only exist for ESP-IDF (docs: https://esphome.io/components/media_player/speaker.html,
  "only works on ESP32-based chips using the ESP-IDF framework").
- **`board: esp-wrover-kit`** is Espressif's WROVER board entry (variant `esp32`) in
  `esp32/boards.py`. With the ESP-IDF toolchain the board string is informational only
  (`_detect_variant` in `esp32/__init__.py`: "ESP-IDF toolchain only uses CONF_BOARD as the
  informational ESPHOME_BOARD string"). `esp32dev` would work identically. What matters is
  **`flash_size: 16MB`**, an `esp32:` option that drives the partition table and
  `CONFIG_ESPTOOLPY_FLASHSIZE_16MB`. Do not put `board_upload.flash_size` in platformio
  options — ESPHome rejects it. Docs: https://esphome.io/components/esp32.html.
- **`psram: mode: quad, speed: 40MHz`**: the ESP32 classic supports quad only; 40/80/120 MHz
  are accepted (`psram/__init__.py`). 40 MHz is the default and the conservative choice;
  80 MHz is fine on a WROVER-E if you want it. The speaker media_player's 1 MB default
  `buffer_size` relies on PSRAM being present. Docs: https://esphome.io/components/psram.html.
- `cpu_frequency: 240MHz` is a valid `esp32:` option for the classic ESP32 (80/160/240).
- `flash_mode` is left at the default; esptool detects the GigaDevice part. If the first
  serial flash fails to boot with a flash-mode error, try `flash_mode: dio` explicitly.

### I2S format gotcha (`stand_msb`)

The stock firmware builds `i2s_std_config_t` with `bit_shift = 0` → **MSB / left-justified**
framing, not Philips (audio-init.md §5). In ESPHome 2026.7 the speaker option is
`i2s_comm_fmt` and the accepted values are `stand_i2s`, `stand_msb`, `stand_pcm_short`,
`stand_pcm_long`, `i2s_msb`, `i2s_lsb`, `pcm`, `pcm_short`, `pcm_long` (a bare `msb` is
**rejected** by the schema). `stand_msb` maps to `I2SCommFmt::MSB` →
`I2S_STD_MSB_SLOT_DEFAULT_CONFIG` in `i2s_audio_speaker_standard.cpp`, exactly the IDF macro the
stock firmware's struct corresponds to. The default `stand_i2s` (Philips) is the wrong framing
for this board. Docs: https://esphome.io/components/speaker/i2s_audio.html.

Other speaker settings: `channel: mono` sets IDF slot mode MONO with slot mask BOTH (the same
sample in the L and R slot), so it works regardless of which slot the NS4188 is strapped to;
stock used mono/RIGHT for this hardware (medium confidence). `sample_rate: 44100` matches
the stock initial rate; HA transcodes 32 kHz content. `buffer_duration: 500ms` is the default.
If the amp pops between tracks, `timeout: never` keeps BCLK/WS running like stock does.

### Media player: `speaker` platform, not `i2s_audio`

The task brief assumed `media_player: platform: i2s_audio`. **That platform has been removed**
in 2026.7.4 — its schema is `cv.invalid("The I2S audio media player has been removed. Use the
speaker media player component instead.")` (`i2s_audio/media_player/__init__.py`). The config
therefore uses `speaker: platform: i2s_audio` + `media_player: platform: speaker`.

The speaker media_player refuses the same speaker for both `announcement_pipeline` and
`media_pipeline` ("Use the `mixer` speaker component to create two source speakers"). For a
guaranteed-to-boot first flash the config defines **only `announcement_pipeline`**; the C++
(`single_pipeline_()` in `speaker_media_player.cpp`) then routes all playback — HA media and
TTS — through it. Consequences: no pause (announcements can only stop), and the player reports
`announcing` rather than `playing`, which is why both `on_play` and `on_announcement` are
wired. The two-pipeline mixer layout from the docs is in the commented stretch section.

`format: FLAC` means HA's ffmpeg proxy converts any media to FLAC 44.1 kHz mono before
streaming, so the ESP32 only decodes FLAC. `MP3`, `WAV`, `OPUS`, `NONE` are the other values.

### Amp enable (AW9110B OUT2) and the 3 s linger

audio-init.md §4: enable = OUT2 **high** before rendering, disable = OUT2 low, with a 3 s
one-shot off-timer that is cancelled if playback resumes. The config mirrors this with a
`script` (`mode: restart`, `delay: 3s`, turn amp off) started from `on_idle`/`on_pause` and
stopped from `on_play`/`on_announcement`, which also turn the amp on. The amp state is exposed
as the `Amp Enable` switch (diagnostic) so it can be forced from HA during bring-up.

Latency note: `on_play` fires when the pipeline starts, so the first few ms of audio may be
sent before the amp's enable settles. If the start of sounds is clipped, add a small `delay`
in the media_player automation or pre-enable the amp from HA before playing.

### Expander: no `aw9523` (or any AW9xxx) component in ESPHome — raw I2C via lambda

Checked two ways: the components directory of the installed 2026.7.4 has no `aw9523`
(`ls components | grep -i aw9` is empty) and https://esphome.io/components/aw9523.html
returns 404. So there is nothing to adapt for the AW9110B, and the AW9110B is not a drop-in
sibling of the AW9523B anyway: 10 channels split as P0 = OUT4-9 (6 bits), P1 = OUT0-3
(4 bits), different register numbering. The config drives the chip with `I2CBus::write()`
from lambdas (`id(i2c_bus0)->write(0x58, buf, 2)`, verified in `i2c/i2c_bus.h`).

Register map used (Awinic AW9110B, cross-checked against the Linux driver
**(audit correction: that Linux driver reference does not exist; the register usage below is taken from the stock firmware's own gpioe_aw9110b driver as re-verified in notes/audit.md)** — the LCSC
datasheet PDF could not be fetched from this machine, so the datasheet itself is
**unverified**; the driver is the source):

| Reg | Name | Notes |
|---|---|---|
| 0x00 / 0x01 | INPUT_P0 / INPUT_P1 | P0 bits0-5 = OUT4-9, P1 bits0-3 = OUT0-3 |
| 0x02 / 0x03 | OUTPUT_P0 / OUTPUT_P1 | same bit mapping |
| 0x04 / 0x05 | CONFIG_P0 / CONFIG_P1 | 1 = input, 0 = output |
| 0x06 / 0x07 | INT_P0 / INT_P1 | 1 = interrupt masked |
| 0x11 | CTL | bit4 GPOMD: 1 → OUT4-9 push-pull (else open-drain); low bits ISEL |
| 0x12 / 0x13 | GPMD_P0 / GPMD_P1 | 1 = GPIO mode, 0 = LED/breath mode |
| 0x7F | SW_RSTN | write 0x00 = soft reset (assumed same as AW9523; flag if boot log shows the first writes failing) |

Bring-up policy (on_boot, priority 900 = after `i2c` at BUS/1000, before outputs at
HARDWARE/800): reset → GPIO mode → interrupts masked → OUTPUT_P1 = 0 → **CONFIG_P1 = 0x0A**
(only OUT0 and OUT2 outputs) → **CONFIG_P0 = 0x3F** (OUT4-9 all inputs). Unknown button lines
therefore stay high-Z and can never be driven against a pull-up. OUT1 (SD power, polarity
unknown) and OUT9 (touch enable) are also left high-Z until those features are enabled. A
`globals` byte shadows OUTPUT_P1 so the two template outputs can flip their bit without
read-modify-write over I2C.

### LEDs: one RGBW light

Four LEDC channels (R=5, G=18, B=19, W=4) at **19531 Hz**, which ESPHome's ledc doc maps to
12-bit resolution — the stock timer is 12-bit at 19500 Hz. Treated as a single `rgbw` light
(8× RGB D1-D8 driven together, 12× warm-white W1-W12 together) — there is no addressable chain.
`color_interlock: false` because stock mixes RGB and white. Colour→pin order is
medium-confidence (gpio-map.md); swap pins if colours are wrong.

Stock scales green by ×0.75 (`value*3>>7` vs `>>5` for red). ESPHome has no per-channel
gain in `rgbw`, so the draft approximates it with `max_power: 75%` on the green ledc output.
Because gamma correction (2.8) is applied before `max_power`, this is not identical to the
stock linear scaling — tune or drop it after looking at a white mix.

LED/boost enable (AW9110B OUT0, medium confidence) is a `switch` with `restore_mode:
ALWAYS_ON`, plus `light.on_turn_on → switch.turn_on` as a safety net. Stock toggles it via
`hal_enable_leds`; whether it is switched with the light (power saving) can be refined once
`hardware-details.md` confirms the pin.

### GPIO0 caveat

GPIO0 is I2C0 SDA **and** the boot-strap pin. As SDA it idles high (external pull-ups plus
ESPHome's default internal pull-up), so normal boots are fine. Holding it low at power-up
enters the serial bootloader — which is exactly how the flash procedure works. ESPHome prints
"strapping pin" warnings for GPIO0 and for GPIO5 (red LED PWM; also a strapping pin) at
config time; both are expected — the stock firmware uses the same pins the same way, and an
LED driver transistor on GPIO5 does not fight the boot latch.

## What is stubbed (commented) and why

- **Buttons S1-S5** — read through AW9110B inputs, INT on GPIO34. The exact pin→button map and
  polarity are **TODO from `notes/hardware-details.md`**; a template-binary-sensor + GPIO34
  falling-edge read pattern is sketched. Unmask INT bits once known.
- **Touch (SGL8022K on GPIO33, enable OUT9)** — needs OUT9 driven high and the output polarity
  (TODO hardware-details.md).
- **TM1652 display (UART1 TX GPIO27, 19200 8O1)** — ESPHome 2026.7 has `tm1637/tm1638/tm1651`
  but **no `tm1652`**. A `uart:` block with `parity: ODD` and `uart.write` of `0x08 d1..d4` /
  `0x18 brightness` is enough for a first test; a proper display component is a stretch.
- **SD card (SDMMC 1-bit CLK 14 / CMD 15 / D0 2)** — no core component; the community
  `sd_mmc_card` external component supports ESP-IDF SDMMC 1-bit. Power is OUT1 (polarity TBD).
- **Rest+ battery bus (I2C1 SDA 13 / SCL 23)** — absent on this Rest; commented for the Plus.
- **Two-pipeline audio (mixer)** — documented layout, adds CPU load; enable after the single
  pipeline is proven.

## Open items / things not verified

1. AW9110B **datasheet** not fetched (LCSC/alldatasheet blocked); register map is from the
   Linux driver. Specifically unverified: SW_RSTN semantics and whether OUT0-3 are always
   push-pull. If the boot log shows the 0x7F write failing (NAK), delete that line.
2. **OUT0 = LED enable** and **OUT9 = touch enable** are medium-confidence; OUT2 = amp
   enable is high-confidence. Confirm with `hardware-details.md` / a scope.
3. Whether the stock switches the LED enable with the light (power) — not needed for function.
4. Amp slot: `channel: mono` (both slots) should work in all cases; if the amp is L-strapped
   and you want to match stock exactly, `right`/`left` are also valid values.
5. Not compiled or run on hardware yet. `esphome config hatch-rest.yaml` (2026.7.4, with
   dummy secrets) reports "Configuration is valid!", so the schema is right; a full
   `esphome compile` still has to download the ESP-IDF toolchain and may surface C++ issues
   in the lambdas.
6. `max_power: 75%` on green is an approximation of the stock ×0.75.
7. `reboot_timeout` on `api` defaults to 15 min without HA — set `0s` when bench testing.

## Build and flash

Prerequisites and safety order are in **`notes/flashing-procedure.md`**: confirm comms →
`espefuse summary` gate (no flash encryption / secure boot) → **full 16 MB backup** →
only then write. Never flash ESPHome before `backups/stock-flash-16MB.bin` exists and its
sha256 is recorded; the backup is the only way back to the Hatch cloud identity.

```sh
cd ~/projects/hatch-rest-hack
# 1. secrets (never commit)
cat > secrets.yaml <<'EOF'
wifi_ssid: "..."
wifi_password: "..."
ap_password: "..."                 # >= 8 chars
api_encryption_key: "..."          # openssl rand -base64 32
ota_password: "..."
EOF

# 2. validate + compile (first compile downloads the ESP-IDF toolchain, takes a while)
esphome config hatch-rest.yaml
esphome compile hatch-rest.yaml

# 3. first flash over serial: IO0 low, power-cycle, release; then
esphome run hatch-rest.yaml            # pick /dev/ttyUSB0 when asked
#    (alternative: esphome compile + esptool write-flash of the merged bin in
#     .esphome/build/hatch-rest/.pioenvs/hatch-rest/firmware.factory.bin)

# 4. watch the boot log (same UART, 115200)
esphome logs hatch-rest.yaml           # or pick the serial port
```

What to look for on the first boot: I2C scan lists `0x58` (and the DA213), `aw9110b:
expander configured` with no write failures, Wi-Fi joins, the `Light` entity lights the LEDs
(LED Power Enable on), `Speaker` plays a TTS/notification from HA with `Amp Enable` flipping
on and going off 3 s after the sound ends.

Afterwards, updates go over the air: `esphome run hatch-rest.yaml` and choose the OTA target.

Rollback to stock: `esptool --port /dev/ttyUSB0 write-flash 0 backups/stock-flash-16MB.bin`
(flashing-procedure.md).

## Verification trail (ESPHome 2026.7.4 source)

- `esp32/__init__.py` — `flash_size`, `cpu_frequency`, `_detect_variant`; `esp32/boards.py` — `esp-wrover-kit`.
- `psram/__init__.py` — modes/speeds per variant.
- `i2s_audio/__init__.py` — `i2s_lrclk_pin`, `i2s_bclk_pin`, `i2s_mclk_pin`, channel → slot mode/mask.
- `i2s_audio/speaker/__init__.py` — `dac_type`, `i2s_dout_pin`, `i2s_comm_fmt` values and mapping to `I2SCommFmt::MSB`; `i2s_audio_speaker_standard.cpp` — `I2S_STD_MSB_SLOT_DEFAULT_CONFIG`.
- `i2s_audio/media_player/__init__.py` — platform removed (`cv.invalid`).
- `speaker/media_player/__init__.py` + `speaker_media_player.cpp` — pipelines, same-speaker rule, `single_pipeline_()`.
- `media_player/__init__.py` — `on_play`, `on_pause`, `on_idle`, `on_announcement`.
- `i2c/i2c_bus.h`, `i2c/i2c_bus_esp_idf.h` — `write(address, buf, len)`, setup priority BUS.
- `template/output/__init__.py` — binary template output with `write_action`.
- `ledc/output.py`, `rgbw/`, `output/switch`, `uart/__init__.py` (parity `ODD`).
- Docs: https://esphome.io/components/esp32.html, https://esphome.io/components/psram.html,
  https://esphome.io/components/speaker/i2s_audio.html,
  https://esphome.io/components/media_player/speaker.html,
  https://esphome.io/components/output/ledc.html, https://esphome.io/components/light/rgbw.html.

## Build check (2026-09-26, build laptop, ESPHome 2026.7.4, esp-idf)
Both configs compile clean, no source changes needed:
- `hatch-rest-minimal.yaml` — RAM 25.9 % (46,736 B), flash 11.7 % (949,883 B of the 8 MB app slot).
- `hatch-rest.yaml` (full, with I2S speaker/media_player + AW9110B lambdas) — RAM 27.3 % (49,328 B), flash 14.0 % (1,138,115 B).
So risk "validated ≠ compiled" is retired; tomorrow's first flash is a known-good build. Build dir `.esphome/` and `logs/` are gitignored.

## Build check after the audit fixes (2026-09-27)
Both configs recompile clean with the stock-mirroring AW9110B bring-up (adds an I2C read for the CTL RMW) and the LED duty caps:
- minimal: RAM 25.9 %, flash 949,983 B.
- full: RAM: [=== ] 27.3% (used 49328 bytes from 180736 bytes) Flash: [= ] 14.0% (used 1138207 bytes from 8126464 bytes)

## SD-card playback (added 2026-10-01)
- `hatch_sd.h` is pulled in with `esphome: includes:`. `hatch_sd::mount()` uses ESP-IDF directly (`esp_vfs_fat_sdmmc_mount`, SDMMC host slot 1, width 1, internal pull-ups, 20 MHz, `format_if_mount_failed = false`). `hatch_sd::player` parses the RIFF chunks, sets the speaker stream info (rate/channels from the file) and is pumped from a 10 ms `interval:`; at end of data it seeks back to the data start → seamless loop.
- Card power: expander OUT1 high (template output `aw_out1_sd_power`), then 1 s settle (as stock), then mount — an `on_boot` step at priority 200.
- Required build options: `esp32: framework: advanced: include_builtin_idf_components: [fatfs, wear_levelling]` and `sdkconfig_options: CONFIG_FATFS_LFN_NONE: n, CONFIG_FATFS_LFN_HEAP: y, CONFIG_FATFS_MAX_LFN: "255"`.
- `select` "Sound" starts/stops the loop and drives the amp enable; the streaming `media_player` sets it back to Off when it starts. Volume is the shared speaker volume (media player volume / the volume buttons).
- Only the 16-bit mono `Rest_Sounds/WAV` set is exposed so far. `Sleep_Sounds/*.wav` are 44.1 kHz stereo (the parser accepts them; the mono speaker config hasn't been tested with stereo input).
- The card is only read. Nothing in this firmware writes to it.
- **Patched speaker component (2026-10-01):** `components/speaker` is ESPHome 2026.7.4's `speaker` with one fix in `media_player/audio_pipeline.cpp` ("HATCH PATCH"). Without it, SD playback is killed after the first stream has ever played (stale `is_finishing_` → media player goes ANNOUNCING whenever the shared speaker runs). Re-apply on ESPHome upgrades. The media player stays IDLE during SD playback; use `binary_sensor` "SD Sound Playing" / the select state.

## Audio preparation that sounds right (confirmed by ear 2026-10-01)
The maintainer's verdict on Hop Little Bunnies prepared this way, at 50 % and 80 % volume: "perfect". Recipe = `scripts/prep-audio.sh`:
- **One conversion from the best source** (the original encode, not a re-encode), not MP3 → MP3. The first attempt (128k MP3 → 32k MP3, peaks at 0 dB) sounded scratchy/buzzy.
- **Mono, high-pass 150 Hz** (the small speaker turns bass into buzz), **−3 dB + limiter at 0.7** (peak ≈ −5 dB; full-scale music distorts).
- **48 kHz, 16-bit FLAC.** 32 kHz is also correct. **44.1 kHz plays at exactly half speed** (open bug) and 24-bit FLAC is rejected by the decoder.
- **Do not use `use_apll: true`** — it made everything scratchy.
- HA streams are converted by HA's proxy to the declared format (FLAC 48000 mono) — timed correct (55.7 s clip in 57 s).
- Stock card tracks (32 kHz noise loops) sound fine even at 100 %.
