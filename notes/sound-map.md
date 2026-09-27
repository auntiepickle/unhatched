# Sound map — Hatch Rest 2nd gen ("RIoT") track set on the card

Source: `backups/hatch-sd-20260926.img`, parsed with `scripts/fat32_ls.py`. App-name ↔ file mapping per HA's `hatch_rest_api` (RIoTAudioTrack), confirmed present on the card by the HA session.

## Built-in tracks: `/Rest_Sounds/WAV/` (+ raw twins in `/Rest_Sounds/BIN/`)
All WAVs: RIFF, PCM (fmt tag 1), **mono, 16-bit**, chunk order `fmt`/`data` only (no JUNK/LIST). BIN twins are headerless, named `NNN_name___<rate>`, and exactly half the WAV data size → 8-bit mono raw at the stated rate (byte values 4–255, mean ~107–128 → unsigned).

| # | App sound | File | Rate | Duration | Size | BIN twin |
|---|---|---|---|---|---|---|
| 001 | Heartbeat | `001_heartbeat.wav` | 8000 Hz | 3.5 s | 55,894 B | `001_heartbeat___8000` (27,816 B) |
| 002 | **Water** (nursery bedtime default) | `002_waterstreamsmallclose16.wav` | 32000 Hz | 55.7 s | 3,566,838 B (data 3,566,576) | `002_waterstreamsmallclose16___32000` (1,783,288 B) |
| 003 | White Noise | `003_pinknoise16.wav` | 32000 Hz | 21.9 s | 1,402,358 B | `003_pinknoise16___32000` |
| 004 | Dryer | `004_dryerclothes16.wav` | 32000 Hz | 7.7 s | 492,886 B | `004_dryerclothes16___32000` |
| 005 | Ocean? | `005_oceanwaves16.wav` | 32000 Hz | 55.2 s | 3,533,398 B | `005_oceanwaves16___32000` |
| 006 | Wind | `006_wind16.wav` | 32000 Hz | 36.5 s | 2,338,966 B | `006_wind16___32000` |
| 007 | Rain? | `007_rain16.wav` | 32000 Hz | 40.2 s | 2,575,254 B | `007_rain16___32000` |
| 008 | — | `008_zero_len.wav` | 32000 Hz | 0 s | 44 B (header only) | none |
| 009 | Birds? | `009_birdschorus16.wav` | 16000 Hz | 77.2 s | 2,471,980 B | `009_birdschorus16___16000` |
| 010 | Crickets | `010_crickets16.wav` | 32000 Hz | 77.2 s | 4,938,854 B | `010_crickets16___32000` |
| 011 | Brahms | `011_brahms16.wav` | 32000 Hz | 54.0 s | 3,457,388 B | `011_brahms16___32000` |
| 012 | — | `012_zero_len.wav` | 32000 Hz | 0 s | 44 B | none |
| 013 | Twinkle | `013_twinkle16.wav` | 32000 Hz | 41.2 s | 2,636,742 B | `013_twinkle16___32000` |
| 014 | RockABye | `014_rockabye16.wav` | 32000 Hz | 77.7 s | 4,972,294 B | `014_rockabye16___32000` |
| 015 | — | `015_zero_len.wav` | 32000 Hz | 0 s | 44 B | none |
| 153 | (factory test) | `153_testcomplete16.wav` | 16000 Hz | 1.0 s | 33,190 B | `153_testcomplete16___16000` |
| 999 | — | `999_zero_len.wav` | 32000 Hz | 0 s | 44 B | none |

`_zero_len` placeholders occupy track IDs 008, 012, 015 and 999: valid 44-byte WAV headers (mono 16-bit 32 kHz) with an empty data chunk. IDs 005/007/009 exist as files but were not in HA's mapping list (may be unused/hidden or mapped under other names). Also in BIN/: `restPlus_DFU_9_9_9.bin` (16 MB, opaque).

## Named downloadable tracks (HA list) — all live in `/Sleep_Sounds/`, none in `/Downloaded/`, none missing
All: RIFF PCM, **stereo, 16-bit, 44100 Hz**, chunks `fmt`/`data`.

| App/HA name | File | Duration | Size |
|---|---|---|---|
| Brown Noise 2 | `Sleep_Sounds/Brown_Noise_2_20210412.wav` | 10.0 s | 1,764,044 B |
| Crashing Ocean Waves | `Sleep_Sounds/Crashing_Ocean_Waves_20210412.wav` | 45.0 s | 7,938,044 B |
| Thunderstorm | `Sleep_Sounds/Thunderstorm_20210412.wav` | 28.7 s | 5,057,812 B |
| Steady Rain | `Sleep_Sounds/Steady_Rain_20210412.wav` | 41.7 s | 7,351,756 B |
| Industrial Vacuum Cleaner | `Sleep_Sounds/Industrial_Vacuum_Cleaner_20191220.wav` | 31.6 s | 5,571,268 B |
| Fan Noise | `Sleep_Sounds/FanNoise_20191122.wav` | 8.8 s | 1,554,346 B |
| Forest Lake | `Sleep_Sounds/Forest_Lake_20191220.wav` | 178.2 s | 31,432,706 B |
| Calm Sea | `Sleep_Sounds/Calm_Sea_20191220.wav` | 30.2 s | 5,323,934 B |
| Campfire Lake 2 | `Sleep_Sounds/Campfire_Lake_2_20210412.wav` | 33.9 s | 5,981,104 B |
| Morning Birds | `Sleep_Sounds/Morning_Birds_20210412.wav` | 36.5 s | 6,434,172 B |

Note: `.tmpwav` in the root is 7,351,756 B — identical size to `Steady_Rain_20210412.wav`, so it's most likely an in-progress (re)download of that track. `/Downloaded/` holds `Forest_Lake_20220214.wav` (newer 2022 version of Forest Lake, same 44.1 k stereo format) and `RIOT_BrownNoise_CGV3_20240115.wav`, i.e. the app's download staging area.

## Proposed first swap test (on the NEW cloned card only; original = golden master)
**Update 2026-09-26 evening:** the debug log confirms playback is by URL basename from a card-wide filename cache (see `boot-log-findings.md`), so the swap should work. Caveat: small tracks like 002/003 get copied into an 8 MiB flash cache ~15 s after start; prefer a large Sleep_Sounds track for the first test.

1. Make custom audio **mono, 16-bit PCM, 32000 Hz**, WAV with plain `fmt`+`data` chunks (e.g. `ffmpeg -i in.wav -ac 1 -ar 32000 -sample_fmt s16 -map_metadata -1 -fflags +bitexact out.wav`), roughly the same length (~56 s) to be safe.
2. Replace `Rest_Sounds/WAV/002_waterstreamsmallclose16.wav` with it (same name). Optionally also replace the BIN twin with an 8-bit unsigned raw version (`ffmpeg -i out.wav -f u8 -ac 1 -ar 32000 002_waterstreamsmallclose16___32000`) in case the firmware plays the BIN, not the WAV.
3. Boot the Hatch from the clone, select Water, observe: plays custom? reverts/re-downloads? Check whether `RDL_data.ini` (zero-filled on the clone; consider deleting it first) is regenerated, and what appears in `Logs/`.
4. Parallel: UART on the 2×5 header for boot/enumeration logs.

## Cloud sound IDs seen in the 2026-09-26 debug log (id → URL basename)
| id | file | URL host |
|---|---|---|
| 10056 | `Calm_Sea_20191220.wav` | assets.ctfassets.net |
| 10082 | `Forest_Lake_20191220.wav` | downloads.ctfassets.net |
| 10146 | `Thunderstorm_20210412.wav` | images.hatchbaby.com/content/sounds/ |
| 10192 | `011_brahms16.wav` (Brahms) | — |
| 10193 | `013_twinkle16.wav` (Twinkle) | — |
| 10200 | `Brown_Noise_2_20210412.wav` → firmware substitutes `RIOT_BrownNoise_CGV3_20240115.wav` | assets.ctfassets.net |
Routine (favorite) IDs are separate 8-digit numbers (e.g. 63862538 = the WhiteNoise routine playing `003_pinknoise16.wav`).
Correction to an earlier guess: the firmware plays the **WAV** files from SD (and caches small ones into the 8 MiB flash `samples` partition); the `Rest_Sounds/BIN/` raw twins were not touched.
