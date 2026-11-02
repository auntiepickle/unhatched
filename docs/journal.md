# Project journal

Chronological lab log of the reverse-engineering and bring-up work, newest entries at the bottom; entries are kept verbatim and new ones are appended.
It is a historical record, not documentation: for the current state read the [README](../README.md) and the pages in [docs/](.) — where the journal and the docs disagree, the docs and the YAML win.

- 2026-09-26: Repo created on the laptop. Card reader (Realtek 0bda:0301, slots sda–sde) reported no media; backup not yet taken. Added `scripts/backup-sd.sh`.
- 2026-09-26 ~15:40: first attempts blocked: the bare microSD needed an adapter, then the Realtek USB reader kept dropping the USB link with the card inserted. Resolved by using the dock's microSD slot.
- 2026-09-26 15:48: Card read via the CalDigit TS4 dock's microSD slot (the Realtek USB reader kept dropping the USB link with the card inserted). 16 GB card, MBR, one FAT32 partition (label "NO NAME", 32 KiB clusters), ~7.7 GB used.
  ddrescue hit read errors ("Aborted Command / Incompatible medium installed") in the ~5.60–5.67 GB zone, which is exactly where the device's frequently rewritten files live (`RDL_data.ini`, `.tmpwav`, `Logs/`, `Downloaded/`). Possible worn card; watch for this.
  Contents (from the partial image, `scripts/fat32_ls.py`): `RestMini_Sounds/` (134 mp3), `Restore_Sounds/` (273 mp3, 4.6 GB), `Sleep_Sounds/`, `Rest_Sounds/`, `Alarm_Sounds/`, `Downloaded/{COLOR,FW}/`, `Logs/`, `RDL_data.ini`, `Release_date.txt`. Sounds are plain MP3 (ID3v2.3, MPEG-1 L3 128 kbps 44.1 kHz) named like `Amber_20201201.mp3`; a few `.wav` in `Downloaded/`.
- 2026-09-26 18:32: Backup complete. `backups/hatch-sd-20260926.img` sha256 `<sha256 kept locally>` (in `dumps/local/sha256sums.txt`). ddrescue map in `dumps/hatch-sd-20260926.ddrescue.map`: 15931 MB rescued, ~88 KB bad sectors + 196 KB unscraped (stopped by hand), all inside 5.60–5.67 GB: `RDL_data.ini` (12 KB, fully unreadable), free space / `.tmpwav` fragments, part of `Downloaded/RIOT_BrownNoise_CGV3_20240115.wav`. Those bytes are zeros in the image. All other files intact. Findings in `notes/sd-card-contents.md`.
  Plan: keep the original card untouched as fallback; write the image to a new (high-endurance, ≥16 GB) card with `scripts/write-new-card.sh` and run the Hatch from that.
- 2026-09-26 18:50: Image written to a new 32 GB card (`scripts/write-new-card.sh`, log in logs/): dd 15931539456 B in 219 s, first 8.6 GB cmp-verified against the image (VERIFY OK). Clone has the same 14.8 GiB FAT32 partition; the rest of the 32 GB card is unpartitioned. `RDL_data.ini` is zero-filled on the clone. Original card = golden master, going back into the Hatch tonight; the clone is for the swap tests in `notes/sound-map.md`.
- 2026-09-26 ~19:00: the maintainer put the CLONE into the Hatch; it boots and plays normally. So the firmware tolerates (or regenerates) a zero-filled `RDL_data.ini`. Original card is now the shelf spare / golden master. Next time the clone is read on the laptop: check whether `RDL_data.ini` was rewritten, and what appeared in `Logs/`.
- 2026-09-26 19:40: Read the clone after its first session in the Hatch (ro udisks mount, no imaging needed). Firmware regenerated `RDL_data.ini` (binary: favorites + sound URLs), truncated `.tmpwav`, wrote `Logs/Debug-1.log` (58 KB ESP-IDF log). Log shows playback = URL basename → card-wide filename cache → `/mnt/<folder>/<name>`, per-track volume scale, 8 MiB flash `samples` cache for small tracks, AWS IoT MQTT shadow control. Details: `notes/boot-log-findings.md`. Raw files kept in `extracted/` (gitignored).
- 2026-10-01: Off-laptop copy of the SD image DONE: `hatch-backups/hatch-sd-20260926.img` (+ sha256sums.txt, ddrescue map) on the home server's private share. Verified by hashing the remote copy back over SMB: sha256 matches `<sha256 kept locally>`.
- 2026-10-01 (bench): 4 wires on the WROVER-E; first IO0 attempt landed on pin 20 (NC) because the early diagram wrongly drew a WROOM-style bottom row (fixed: 19 pads per side, IO0 = 6th from the bottom right). UART boot log captured (`dumps/uart-boot-stock-20261001.log`) → real partition table. Download mode entered (`boot:0x0`). `esptool chip-id`: ESP32-D0WD-V3 rev 3.0, 40 MHz, MAC 34:94:54:xx:xx:xx. **eFuse gate PASSED** (no flash encryption, no secure boot; `dumps/local/efuse-summary.txt`).
- 2026-10-01 (bench): **Full 16 MB flash backup taken** (`backups/stock-flash-16MB-20261001.bin`, 16,777,216 B, sha256 in dumps/local/sha256sums.txt; gitignored, SECRET). Validated offline: partition table matches the UART log; bootloader, factory, ota_0, ota_1 all pass checksum + embedded SHA-256; NVS holds NVSC/PEM/WFS. Device is now on **7.1.642** (ota_0, built Sep 17 2026); 7.1.641 is in ota_1. Bootloader: test-app boot (recovery) yes, factory-reset erase no. Script bug found+fixed: after a 460800-baud read the stub stays at 460800 → next esptool call can't sync; `scripts/stub-baud-reset.py` restores 115200.
- 2026-10-01 (bench): Flash backup **VERIFIED**: a second independent full read is byte-identical (`cmp` clean, sha256 `<sha256 kept locally>` both times).
- 2026-10-01 (bench): Flash backup copied off-laptop to the home server's private share (`hatch-backups/`) (stock-flash-16MB-20261001.bin, nvs-stock-20261001.bin, efuse-summary, partitions) and sha256-verified by read-back (`<sha256 kept locally>`). Backup now exists in two places.
- 2026-10-01 17:02 (bench): **FIRST WRITE.** With the maintainer's explicit go: `esptool erase-flash` (9.9 s) then `write-flash 0x0 .esphome/build/nursery-hatch/build/firmware.factory.bin` (ESPHome 2026.7.4 `hatch-rest-minimal.yaml`, 1,015,632 B, hash verified). ESPHome layout: otadata 0x9000, phy 0xb000, app0 0x10000, app1 0x7d0000, nvs 0xf90000. Stock firmware now exists only in the backups (laptop + the server). Rollback: `esptool write-flash 0 backups/stock-flash-16MB-20261001.bin`.
- 2026-10-01 17:05 (bench): **ESPHome boots on the Hatch.** First boot of `hatch-rest-minimal.yaml`: ESP-IDF v5.5.5 bootloader, app from 0x10000; I2C0 (GPIO0/22) scan finds **0x58 (AW9110B)** and **0x27 (DA213 accelerometer)**; `aw9110b: expander configured`; PSRAM 8 MB available; LEDC outputs on GPIO5/18/19/4; Wi-Fi joined, **IP <hatch-ip>**, hostname `nursery-hatch`; API (noise encryption) on 6053 and OTA on 3232 reachable; ARP shows MAC 34:94:54:xx:xx:xx. IO0 must be unclipped from GND after flashing (it is the I2C SDA line).
- 2026-10-01 17:07 (bench): **Light test passed.** Over the native API (`scripts/hatch-api.py`): red, green, blue, warm-white each lit the expected LEDs → colour order R=GPIO5 / G=GPIO18 / B=GPIO19 / W=GPIO4 confirmed; LED power enable (expander OUT0) confirmed. UART adapter disconnected; the unit runs standalone on Wi-Fi.
- 2026-10-01 17:13-17:18 (bench): OTA'd the full config (first OTA over Wi-Fi: 8 s). **Clock works** (TM1652 driven directly from a lambda; `----` then the correct time). **All 6 buttons confirmed**: brightness = OUT5/OUT8, volume = OUT4/OUT7, nightlight = OUT6, connect = GPIO36. Touch ring + speaker not yet tested (their cable to the top of the unit is still disconnected). Note: the state-watch helper misses fast events; use `esphome logs hatch-rest.yaml --device <hatch-ip>` as ground truth.
- 2026-10-01 17:23 (bench): **AUDIO WORKS under ESPHome.** With the speaker/touch cable reconnected: FLAC clip of the stock Water track played through `media_player.speaker` → I2S (BCLK 26 / WS 25 / DOUT 21, `stand_msb`) → NS4188, amp enable on expander OUT2 switched automatically. **Touch ring works** (GPIO33 + OUT9 enable). First attempt with a .wav failed only because the build compiled the FLAC decoder alone (`ESP_ERR_NOT_SUPPORTED`); fixed by adding `audio: codecs: {flac, mp3, wav}`. Every subsystem is now confirmed on hardware: light, clock, 6 buttons, touch, speaker.
- 2026-10-01 17:31-17:44 (bench, the maintainer away): OTA'd on-device controls (volume/brightness up-down confirmed OUT4/OUT7 and OUT5/OUT8, nightlight toggle, touch = light toggle). Then **SD-CARD PLAYBACK WORKS**: `hatch_sd.h` (ESPHome include) mounts the card with ESP-IDF's SDMMC host (slot 1, 1-bit, CLK 14 / CMD 15 / D0 2; card power = expander OUT1) and loops the stock WAVs from `/Rest_Sounds/WAV/` straight into the I2S speaker — lossless, gapless, no Wi-Fi. New entity `select` "Sound" (Off, Water, White Noise, Ocean, Rain, Wind, Crickets, Heartbeat, Dryer, Birds, Brahms, Twinkle, Rock-a-bye). Gotchas solved: ESPHome excludes the `fatfs` IDF component by default (`include_builtin_idf_components: [fatfs, wear_levelling]`) and forces `CONFIG_FATFS_LFN_NONE` (must set it to `n` plus `LFN_HEAP: y`, otherwise long file names can't be opened). Verified: play through the loop point, Off (amp off after 3 s), second track, and hand-over to/from the streaming media player. Git tags: `known-good-controls`, `known-good-sd`.
- 2026-10-01 18:00-18:22 (bench, the maintainer away): **First SD soak was invalid, bug found and fixed.** After any media_player stream had played once, ESPHome's speaker pipeline (`audio_pipeline.cpp`) kept a stale `is_finishing_` flag and reported PLAYING whenever the speaker ran, so starting an SD loop looked like an announcement → `on_announcement` set the select Off ~100 ms later. Fix: local copy of the `speaker` component in `components/` (search "HATCH PATCH") loaded via `external_components`; plus stream→card hand-over (select stops a running stream, waits for idle, then starts the card), a truthful select (falls back to Off if the card/file is missing) and `binary_sensor` "SD Sound Playing". Verified by log: stream→stop→card, card→stream, stream→card all correct. **Real soak: Water looped 18:07:13-18:22:28 (15 min, ~16 loop points) with zero errors/stops; state read back at the end: SD Sound Playing = true, amp on, media player idle.** Not listened to by a human. Git tag `known-good-sd2`. When upgrading ESPHome, re-copy `speaker` and re-apply the patch (or drop it if upstream fixed it).
- 2026-10-01 18:27: Clone card swapped into the unit and verified: Water and White Noise played from it, confirmed by ear (the maintainer). Original card back out (it auto-mounted rw on the laptop for ~1 min before being unmounted; nothing written by us).
- 2026-10-01 18:45: Unit reassembled (serial wires removed, clone card inside), back online. Card sound + red/green/blue/white light tested and confirmed by the maintainer; HA's own select test passed (18:45:31). Firmware frozen at `known-good-sd2`.
- 2026-10-01 18:51-18:58: A one-off 44.1 kHz MP3 test (played over HTTP with `play`) revealed a bug: **44.1 kHz audio plays at exactly half speed** (15 s clip: 30.0 s at 44100 WAV and MP3; 15.0 s at 32000 and 48000; `logs/ratetest2.log`). 32 kHz and 48 kHz are correct. All card tracks in the select and HA's fallback MP3s are 32 kHz, so bedtime is unaffected, but HA-proxied media/TTS (declared format FLAC 44100) would be slow. TODO: try `use_apll: true` on the speaker and/or declare 48000 in the media player format, then re-time. HA's media_extractor can't do YouTube (no JS runtime in the container).
- 2026-10-01 19:01: OTA: media player format now FLAC **48000** (HA's proxy always converts to the declared format, so the old 44100 made every HA stream half speed), `use_apll: true` added. Re-timed: 32k 15.0 s, 48k 15.0 s, 44.1k still 30 s (APLL did not fix it; open).
- 2026-10-01 19:05: `use_apll: true` made audio scratchy (the maintainer: 'like someone ripping something') at any volume → reverted by OTA at 19:05:56; same file at 80 % then 'perfect'. Device = commit tagged `known-good-48k`: media format FLAC 48000, no APLL. Direct 44.1k still half speed (open).
- 2026-10-01 19:12: OTA: new switch `Clock Display` (off = blank display, state restored across reboots). Turned off for the night; HA to switch it off in bedtime automations and on at 06:00.
- 2026-10-01 19:14-19:17: Audio quality sorted. Song re-prepared from the original source (mono, HPF 150 Hz, ~-5 dB peak, 48 kHz 16-bit FLAC; `scripts/prep-audio.sh`) → the maintainer: "perfect" at 80 %. Details: notes/esphome-config.md "Audio preparation that sounds right". HA added Clock Display off to Nap/Lullaby and on at 06:00.
- 2026-10-01 19:20-19:35: **v0.1.0-alpha.1.** Three independent code reviews (C++, YAML, release readiness) + a docs rewrite. Fixed and verified on the unit: amp was cut 3 s after any volume change/pause during an SD loop (on_idle fires on every state publish); `api: reboot_timeout` now 0s; SD read error sets the select Off; reselecting the playing track is a no-op; card takeover is a restart-mode script; WAV parser hardening; stale hard-stop in the pipeline; eFuse gate fails closed. Known: 'Parent bus is busy' 1 s error flag when a card sound starts right after a stream (stock ESPHome race, harmless); Heartbeat (8 kHz) and Birds (16 kHz) tracks never timed/listened; no button debounce; licence not chosen. README log moved here (docs/journal.md).
- 2026-10-01 19:50: OTA: **Audio Reactive** light effect (brightness follows the audio level; tap in hatch_sd.h + a sink tap in the vendored pipeline; ~1 s delay line to match the speaker buffer). Untuned first cut. Lesson from the Goldilocks hand-over: a timed volume fade cut the story's last words — fades must happen at the real end of the audio (baked into the file / on-device), never by clock.
- 2026-10-01 19:52: OTA: Audio Reactive effect is themed per card sound (Water blue, Ocean teal, Rain blue-grey, Wind pale cyan, Crickets green, Birds yellow-green, Heartbeat amber, Brahms lavender, Twinkle gold, Rock-a-bye pink, White Noise/Dryer warm white); streams keep the current colour.
- 2026-10-01 19:58: OTA: Audio Reactive was 'too jumpy' (the maintainer) → slower envelope, shallower dip, and two live tuning numbers: Reactive Smoothing (default 80) and Reactive Depth (default 35 %).
- 2026-10-01 20:05: Audio Reactive tuning confirmed by eye: blue Water theme at 30 % brightness 'looks good' (50 % too bright, 15 % invisible — blue is the most tightly capped channel), Smoothing 80, Depth 35 %. TODO next build: let brightness changes through while the effect runs; fade at the real end of a stream.
- 2026-10-01 20:05: OTA (the maintainer: 'apply all fixes'): on-device fades in the card player (1.5 s ramp in on every start; Off and track switches ramp out, drain the speaker buffer, then stop/start), a stream still takes the speaker at once; the Audio Reactive effect now follows brightness changes made while it runs. Verified after flashing: Water playing, amp on, light effect on at 30 %. NOT yet exercised on the unit: fade-out to Off and track-to-track switching (child asleep) — test in daylight.
- 2026-10-01 20:16-20:20: Two OTAs chasing an Audio Reactive bug: the 20:04 build read the light's brightness back each tick, which fed the effect's own dips back in → brightness crept down to ~2 % and "Static" then looked like the light had switched off. Now the set level lives in a global, updated only by real (published) light commands; measured on the unit: effect off → returns to the set level, brightness change during the effect sticks (0.4 → 0.4). Remaining flaw: a single command that stops the effect AND sets a new brightness gets the old level back (seen once after a reboot that restored the effect with a stale 14 % level). Planned clean fix: have the effect scale the LEDC outputs directly and never touch the light's state.
- 2026-10-01 20:16: Stock LED mapping reverse-engineered (notes/stock-led-mapping.md): stock applies a power curve of 2.0 to intensity only, has per-channel floors, and the "caps" are linear scale factors (max 2047/1535/1023/1023 of 4096). Ours (gamma 2.8, no floor) is far darker at low levels: blue at 15 % = 5 duty counts vs 29 stock. Recommended: gamma_correct 2.0, min_power ~0.13-0.15 %, max_power 49.9/37.4/24.9/24.9 %, zero_means_zero. NOT applied yet (changes the whole brightness scale; needs eyes, child asleep).
- 2026-10-01 20:28: **LED drive fixed properly (v0.1.0-alpha.2).** New local light driver `components/hatch_led` implements the stock mapping (curve 2.0 on intensity only, linear colour, per-channel floors; outputs scaled to the stock maxima 2047/1535/1023/1023). The Audio Reactive effect now only scales the driver's output (`set_modulation`), never the light state. Verified on the unit: effect off keeps the set level (0.17), brightness set during the effect sticks (0.25), 'effect off + brightness' in one command works (0.12). The maintainer: 'Lights perfect now'. Water theme = (0, 0.06, 1.0) at 17 % reproduces the look approved earlier at '30 %'. Note: the firmware reported as alpha.2 in the device log only after the next flash (the project version string was bumped after this OTA). Stock audio analysis landed too (notes/stock-audio-analysis.md): stock applies per-file gain (mono 50 %, overrides for pink noise/dryer/heartbeat) so we play the built-ins 6-12 dB hotter than stock; Heartbeat is 8 kHz and Birds 16 kHz (untested rates); not acted on yet.
- 2026-10-01 20:36: OTA: Audio Reactive smoothness. Two causes fixed: (1) at low brightness one 12-bit duty step is a visible 3-5 % jump → the `hatch_led` driver now dithers between neighbouring duty steps (sigma-delta in a high-frequency loop) whenever a channel is below 400 counts; (2) the level detector used the peak per 20 ms (spiky on noise) → now mean |sample|, two cascaded low-pass stages with a Smoothing-controlled time constant (0.05-3 s). The maintainer: "Light is so much smoother".
- 2026-10-01 20:40: Stock playback gain implemented in `hatch_sd.h` (mono 50 %, stereo 64 %, overrides: pink noise x0.5, dryer x0.7, heartbeat x0.55, Thunderstorm x0.7) — COMPILED, NOT FLASHED. It makes card sounds 6-12 dB quieter at the same volume setting; our volume is dB-linear (-49 dB at 0 to 0 dB at 1), so equal loudness needs +0.12 on the volume for normal mono tracks (0.36 → 0.48) and HA's volumes must be re-mapped at the same time.
- 2026-10-01 20:54: 0.1.0-alpha.3 prepared, NOT flashed (a plan document, since removed): stock per-track gain on card sounds, half-scale stream trim in the pipeline tap, prep recipe +6 dB. Research: stock volume is a square law with no limiter/filter/cap (notes/stock-volume-law.md); amp/power/safety notes in notes/audio-gain-research.md. Tonight's bedtime 0.36 = stock app 23 %.
- 2026-10-01 21:05: Bluetooth kicked off (desk part): health sensors (Heap Free, Heap Max Block, Loop Time, WiFi Signal) added to the alpha.3 build (rc2, not flashed); `hatch-rest-ble.yaml` written and compiled in a scratch copy: 1,677,968 B vs 1,266,992 B; docs/issues/bluetooth.md updated. LibriVox collection finished: 254 sections (Grimm/Hunt 210, 30.3 h, 40 readers; Jacobs 44, 5.6 h, solo), 32 kHz mono FLAC at about -19 LUFS, manifest in extracted/sounds/stories/.
- 2026-10-01 21:20: HA mirrored the story collection (254 files, all sha256 OK, 3.5 GB in its www/hatch/stories/) and built the pickers: full Grimm set in book order (nothing excluded, per the maintainer), Jacobs 43 tales (preface kept out of the sequence only). Laptop copies remain under extracted/sounds/stories (gitignored).
- 2026-10-02 07:15-08:05: Morning run. (1) Henny Penny played silently: the stream Off-path amp timer only checked the SD player, so the amp dropped 3 s into a stream — fixed (amp_off_delayed now also requires the media player idle), flashed, verified on the unit (amp stays on through a stream, drops 3 s after stop). (2) "Soft" story = that amp-off, not the file; Goldilocks re-levelled to -19 LUFS to match the set. (3) Play reset volume = HA forcing 0.4 on Play → HA removed it; manual Play keeps the set level. (4) Audio kept restarting through Stop = HA's Bedtime-Stories loop reading Stop's idle as "next tale" → HA's hatch_stop now cancels the sequence; Stop stays stopped (daytime = silence, night = leaves/returns Water).
- 2026-10-02 ~10:00: Noted the amp-fix flash had also carried the staged alpha.3 audio-gain changes live (stock per-track card gain + half-scale stream trim). HA re-mapped routine volumes up ~0.12 (Nap 0.48, Lullaby 0.47, Water-restore 0.48); night sound is Water so no extra. Device running version string 0.1.0-alpha.3, commit ad1787f, NOT yet tagged. Remaining before tagging v0.1.0-alpha.3: by-ear SPL calibration at the pillow, and unit tests of Off/track-switch fades, full-scale distortion, 8 k/16 k tracks.
- 2026-10-02 10:14: Check-in (durable routine in HANDOFF): the device was healthy. Bedtime last night worked (Goldilocks → resume guard → Water all night). HA's Wake routine is **manual** (a dashboard chip), not 06:00. The 17 % blue light was a leftover from last night's tests.
- 2026-10-02 13:05-14:30: **Desk test of alpha.3** (the Hatch was on the maintainer's desk). Passed:
  - power-cycle restore and clock
  - all 6 buttons and the touch ring
  - Water level at 0.48
  - Water→Ocean switch and fade to Off (2.7 s fade, amp off 3 s later)
  - rapid switching, and Off during a fade-in
  - card↔stream hand-overs
  - HA Wake (Ocean within 3 s, no stream fallback)
  - HA `script.hatch_stop` fade
  - full-scale song clean
  - Heartbeat and Birds at the right speed
  - Audio Reactive timing in sync (Heartbeat test)

  Findings:
  - Heartbeat is nearly inaudible at night volumes (bass only, and the stock gain is ×0.275).
  - Audio Reactive looked weak on Water (auto-gain tuned for alpha.2 levels).
  - Selecting Sound=Off does not stop a stream.
- 2026-10-02 14:28-15:35: **Session with the family**, firmware → 0.1.0-alpha.4 (3 OTAs with the maintainer's OK; details in the CHANGELOG):
  - Firmware: Beat effect, Display modes (Bunny, Ticker, Text, Talk, Custom AI art, 14 clock-art animations), touch gestures + Gesture event, toot button, OTA progress on the clock.
  - Content in extracted/sounds (gitignored), served from the laptop :8099:
    - themes/: 13 songs, levelled to -17 LUFS with scripts/loudnorm.py. Snow White was -33 and Zoboomafoo -30.
    - jokes/ and learn/: built by scripts/show (Kokoro voices via HA's render webhook).
    - tts/silly_*: Kokoro, with sound effects and a long beat before the punchline.
    - sfx/toot_*: synthesized.
    - dubs/zoboomafoo_poo_*.
  - scripts/hatch-show.py: random songs with jokes/phonics between, per-song colours, gestures.
  - scripts/show/content/kid_words.json + scripts/kidify.py: kid-version word table ("No fart. Only toot."). HA applies it too.
  - HA: Theme Songs picker with repeat, Toot button, gesture automation, render webhook, Kokoro TTS on the server.

  The maintainer's rules:
  - No red at night; pink preferred.
  - Classic (pre-2000) Disney versions only.
  - The punchline needs a real beat before it.
  - Dialogues use two voices.
  - The Piper giggle was "awkward".

  Lessons:
  - prep-audio.sh takes local files only (the download path was removed on 2026-10-10).
  - Never rewrite a file the Hatch is streaming.
  - ffmpeg FLAC fails straight after loudnorm: write WAV first.
- 2026-10-03 07:50-08:45: **Song stutter, root cause.** Several causes overlapped.
  - (1) 07:50-07:59: TTS model downloads on the laptop saturated the network. The router logs show it, and the maintainer was right.
  - (2) After that, controlled A/B at volume 0.05 with a per-second rate-logging server (`scratchpad/rate_server.py`). The Hatch fills its 1 MB read-ahead at 240-390 KB/s, then streams at playback rate, so the network keeps up.
  - (3) The same stream underran twice in 100 s with the dim Beat light and the Dance animation, and never with the light off. The media pipeline's read/decode tasks run at priority 1, the same as the main loop. The LED dither loop (dim light) and the display work starve them.
  - Fix: pipeline task priority 5 (HATCH PATCH). The same test was then clean.
  - Also: songs moved to 128k MP3 streamed from HA; HA plays prepared files with bypass_proxy; 3 s speaker buffer.
  - Lessons: measure with a controlled A/B instead of reasoning from anecdotes, and take the parent's read of the cause seriously.
- 2026-10-03 09:10-09:25: **Stutter, real root cause** (per-task CPU accounting: `uxTaskGetSystemState` logged every 10 s).
  - With a dim light and an effect running, `hatch_led` used `HighFrequencyLoopRequester`, so the main loop spun flat out to dither the LEDs.
  - Together with the Beat effect, an animation and API/lwIP traffic, loopTask took a whole core at an inherited priority of 18-23. Idle CPU was about 12 %, and the decoder (priority 5) starved, so the 3 s buffer occasionally drained.
  - Fix (rc9): dithering moved to a 1 kHz `esp_timer` (about 5 % CPU). loopTask 49 % -> 4 %, idle about 63 %, the failing case was clean.
  - Also kept: pipeline tasks at priority 5 (rc7), the 3 s speaker buffer (rc5), and 128k MP3 songs served by HA with bypass_proxy.

- 2026-10-04: Task scenes (Clean Up, Get Dressed), Hatch Studio v2 with editing, Room Theme v3 and the light conductor
  (beat maps for 23 songs) went live. Firmware rc15 adds the night guard for reactive effects.
- 2026-10-05: Stories streamed over the bedroom's weak Wi-Fi stuttered. Decision: everything on the card, nothing served
  from a workstation. Content now reaches Home Assistant over a file share; the `:8099` server is off for good.
- 2026-10-06: Chatterbox voices for the storyteller and the kid (Kokoro stays for phonics). rc16-rc18 fix an OOM after
  Card Sync, a bus-busy race on card start and a watchdog from UART logging (serial logging now off).
- 2026-10-07: rc19/rc20: stories exported at 24 kHz to fit the card; Card Sync continues during card playback.
  Library complete: 547/547 files on the card (02:59).
- 2026-10-09: The Playtime show moves off the laptop into a container next to Home Assistant (`runtime/`). A desktop
  crash on the laptop had silently killed the Playtime buttons for 20 minutes; nothing runs on a workstation now.
  Evening: a bedtime routine streamed Water over the card copy because Home Assistant's view of the device was seconds
  late; the stream start stopped the card loop, and the weak link could not carry the stream.
- 2026-10-10: Card-only everywhere in Home Assistant (notify instead of streaming at night; stream fallback by day
  only on fresh state); the toot is card-only and resumes the item it interrupted; the show checks freshness with a
  `device_info()` round trip. Hatch Studio 2.2.2 (big play = on the Hatch, small = phone preview). rc21 built (a
  backstop for a stream stuck PLAYING after a reader error), not flashed. Repository clean-up for publication:
  GPL-3.0-or-later, no device identifiers, HA configuration exported to `homeassistant/`, HACS plan.
- 2026-10-10 14:47: rc22 flashed (rc21's #38 backstop + Home Assistant URLs from the `ha_url` secret). OTA in 9 s, clean
  reboot, idle. The two Moana tags re-rendered with original lines. Hatch Studio 2.3.0 queued for deploy at the next quiet moment.
- 2026-10-11: Design review decisions D1-D4 accepted. rc23 flashed 20:48 (device-owned playback state: `Now Playing`,
  `Card Ack` with request tags, `Echo`); Water restored after. The show follows `Card Ack`. Playtime control endpoints
  moved to loopback; `.gitignore` inline-comment bug found (the conductor config had been tracked) and fixed.
- 2026-10-12: Spotify on the Hatch, built and deployed the same evening: librespot "Nursery Hatch" + bridge
  (`runtime/spotify/`), HA webhook automation, "Spotify at night" switch. Three fixes in the first hour: the receiver
  advertised a Docker address, the event hook was not executable, and the default log volume curve was ~-24 dB.
  Album end = story over; a pause never stops the Hatch (household decision); the app's slider drives the Hatch volume.
- 2026-10-13: Direct mode (the bridge drives the Hatch without HA). HA's Spotify integration re-authenticated: HA starts
  albums on the Hatch without a phone; two-way volume sync with the Hatch as the source of truth at session start;
  "Hatch…" playlists as bedtime-story collections; Hatch Studio 2.4.0 (Spotify category) live.
- 2026-10-15: A Wi-Fi stall exposed a blocking call under the bridge's lock: the whole bridge froze ~25 s, twice, and
  ended a story. Fixed (non-blocking drop, 60 s slack, `lag_s` in `/status`), deployed on direct approval; HA added a
  stream watchdog and a tail wait so a story's last seconds aren't cut.
- 2026-10-16: Playlist changes (Peppa Pig) refresh the story picker within 3 minutes, deferred while a story runs;
  stories start by track id, not position. Shuffle switch for stories (random picks, last 10 avoided).
- 2026-10-17: "Playtime stopped but the song kept playing": the show returned on STOP without stopping the card item it
  had started. Fixed, with `/status` now reporting the current item for the whole run. Hatch Studio 2.4.1 (now-playing
  from the device's `Now Playing`; 2.4.0 didn't strip the rc23 `#tag`). HA audited the Nursery dashboard: Stop ends
  everything, Playtime off has a card-STOP backstop, tiles relabelled. Shuffle: first ruled "stays random even after a pick", reversed the next day (#39).
- 2026-10-18: Handoff. Monitor and status helpers moved into `scripts/`; the monitor runs as a user service. Evening: the
  show files and Hatch Studio 2.4.1 deployed on the HA host with the maintainer's approval; nine live dashboard-hook
  tests at low volume all passed (Playtime on/off, Prev/Next, Toot during the show, Stop, theme song, card story,
  Spotify story). Shuffle decision reversed: Play always starts with the picked story, Shuffle only picks what follows
  (#39, live after tonight's run). Open work listed in HANDOFF.md. A pre-push identifier
  scan found the server name, the share name and LAN addresses in older journal and issue entries; replaced.
- 2026-10-30: Release planning. The device has run nightly without changes since 10-18; the household is happy with
  it. Road to the first public release written into HANDOFF.md (device kinks, repository clean-up, publishing).
  The maintainer's name was replaced in the tracked files. Two first readings were wrong and corrected the same day
  from HA's records: the "29 power-on resets" were API reconnects (uptime continuous since 10-17; the monitor
  reprinted the old reset reason on reconnect, now fixed), and the 10-25/10-26 "#38 hangs" were Wi-Fi stalls after
  which the Hatch kept reading the stream, with the silences caused by HA script bugs (fixed). #38 back to watching.
- 2026-10-30 (evening): Name chosen: Unhatched. Private GitHub repository created from the clean snapshot. Release
  test plan written (docs/release-test-plan.md). Root headers moved into the header-only `components/hatch_rest/`
  component (design review D5); the build is unchanged (same image size, same 91 functions). Scripts accept a list
  of addresses for off-site use through a VPN.
- 2026-10-30 (late): Unhatched integration skeleton with 9 passing tests; CI workflow; the config split into the
  `unhatched.yaml` device package and the per-unit `hatch-rest.yaml` (resolved config unchanged). Port to ESPHome
  2026.10.1 on branch `esphome-2026.10`: every speaker patch applied cleanly, the build is 46 KB smaller with all of
  our functions; not flashed.
- 2026-10-30 (night): Release pre-flight, the rows that need no device
  ([test-runs/preflight-2026-10-30.md](test-runs/preflight-2026-10-30.md)): configs, a fresh-clone build, CI steps,
  identifier scan, file inventory and links all pass. Fixed on the way: README known issues, the test plan's
  reboot expectation (`Sound` boots Off by design), one dead link. The component source is now the
  `components_source` substitution, so a release can point it at its tag.
- 2026-11-02: Release test started on the device (C1, C2, D10 pass on rc23); found and fixed #42 (a superseded
  `Card Ack` lost to the API's 100 ms state batch); 0.1.0-rc.1 built, not flashed (the flash and the GitHub push are
  the maintainer's own steps now). An outsider review of the public tree led to a day of fixes: flash order in
  flashing.md, the time zone as a substitution, project name `auntiepickle.unhatched`, scrub leftovers and a host
  name out of the Home Assistant export, the handoff file and design review kept out of the published snapshot
  (`scripts/publish-snapshot.sh`). Added: the 0.1.0 changelog and release notes, a release procedure, issue forms,
  and the announcement plan. Home Assistant 2026.11 (11-04) turns HACS into the Marketplace; custom repositories are
  added with "Add from link".
- 2026-11-02 (afternoon): The maintainer authorised device work with a rollback image at hand: rc.1 flashed, rolled
  back and forward (BI3/BI4), C1/C2/#42, every stock sound and display mode checked from the laptop. Then two
  requests, "non-HA users need a way to do things" and "updates baked in", became firmware: the device's own web
  page (web_server v3, REST by entity name), an on-device schedule (Schedule, Bedtime, Wake Time, Bedtime Sound; fires
  as set), the Firmware update entity reading the GitHub release manifest, `dashboard_import`, and
  `unhatched.factory.yaml` as the credential-free release image; `release.yml` drafts a release with the images and
  manifest, `pages.yml` mirrors them onto GitHub Pages for the ESP Web Tools installer (release downloads have no
  CORS headers). Improv Serial waits for the 2026.10 port. The private GitHub repository got its first snapshot push
  and CI: hassfest, integration tests and config checks green; the HACS check only runs on public repositories.

