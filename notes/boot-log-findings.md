# What the Hatch wrote to the clone in one session (2026-09-26, ~18:47–18:51 PDT)

Read from the clone via a read-only udisks mount (no sudo). Raw copies of the new files are in `extracted/` (gitignored: the log contains the AWS thing name, client tokens and account routine IDs; Wi-Fi SSID/password are redacted by the firmware itself).

## Files touched
| File | Before | After |
|---|---|---|
| `RDL_data.ini` | zero-filled (lost on the original card) | **regenerated**, 11,396 B, binary |
| `RDL_data_dirty.txt` | `n` | `n` (rewritten) |
| `.tmpwav` | 7.3 MB fragment | truncated to 0 B |
| `Logs/Debug-1.log` | absent | 58 KB, 506 records, ESP-IDF log format, `*`-separated |
Nothing else changed (all sound folders identical). FAT timestamps are written 7 h behind local time (device writes 11:50 for an 18:50 PDT event).

## Boot sequence (from Debug-1.log)
- ESP-IDF app in partition `factory`, hash-checked. Flash partition `samples` @ 0x800000, 8 MiB = **audio cache**.
- SD power on → mounted at `/mnt`. Logs card CID (the new card: manufacturer 0x27, OEM "PH", mfg 11/2022, serial logged) → the firmware accepts any card.
- `sd_chksum: SD release date: 04-12-2021` — reads `Release_date.txt`.
- `restore_RDL_data: Restoring saved RDL from SD card…` → `handle_default_rdl: Loaded default RDL: SD_CARD`. With the zeroed file it fell back, then rebuilt the file after the cloud sync.
- Wi-Fi from NVS creds (`wifi_creds_*`), then TLS MQTT to AWS IoT `aacsjje0gbbcc-ats.iot.us-west-2.amazonaws.com:8883`; thing name `<BT-MAC>-riot`; topics `restPlus/<thing>/…` and `$aws/things/<thing>/shadow/…`. Publishes a `get/everything` request; the reply is the **RDL JSON** (`dataVersion`, `favorites` [4 routine IDs], `routines[]` with steps: color + `sound{id,url}` + volume). `RDL_JSON_parse` → written to `RDL_data.ini`.
- I2C touch controller, LED fade task, 7-seg display (`seg_generic_display_func`), buttons, Bluetooth init (BT MAC = Wi-Fi MAC + 2).

## RDL_data.ini format (binary, not INI)
Header: `u32 0x08`, `"7.1.641\0"` (fw string), `u32 4` (= number of records). Then 4 records of 0xB10 (2832) bytes, one per favorite routine, each containing the routine id as u32 LE (e.g. `0a 77 ce 03` = 63862538), color fields (0xFFFF red etc.), volume, and a NUL-terminated **sound URL**. This session's four favorites resolve to:
`003_pinknoise16.wav`, `Forest_Lake_20191220.wav`, `Calm_Sea_20191220.wav`, `Steady_Rain_20210412.wav`.

## How a sound gets played (the key finding)
1. Command arrives via shadow update: `{"current":{"sound":{"id":10146,"url":"https://images.hatchbaby.com/content/sounds/Thunderstorm_20210412.wav"}}}` (URLs are either `images.hatchbaby.com/content/sounds/<name>` or Contentful `assets|downloads.ctfassets.net/hlsdh3zwyrtx/<id>/<hash>/<name>`).
2. `_play_track: Playing '<basename>'` — the firmware uses **only the URL's basename**.
3. `audio_filepath_cache: Building cache… Done (849ms)` — scans the card once and maps basename → path, case-insensitively (`/mnt/Rest_Sounds/wav/003_pinknoise16.wav`).
4. `_play_track_sd: Playing '/mnt/Sleep_Sounds/Thunderstorm_20210412.wav'` → `sd_start: Opened … with size N`, `Looping: true`, `_volume_scale: Scale for '<name>' is (44%)` (per-track gain from the RDL/cloud metadata).
5. Two audio players (0/1) crossfade between tracks. Small tracks are "cacheable": `audio_player_use_cache: Successfully switched to cache` ≈ 15 s after start → the looping track is copied into the 8 MiB `samples` flash partition and played from there.
6. Hardcoded substitution exists: `'Brown_Noise_2_20210412.wav' is problematic - playing 'RIOT_BrownNoise_CGV3_20240115.wav' instead` (from `/mnt/Downloaded/`).
7. No download happened this session (all requested names were present). `Downloaded/` + `.tmpwav` are the download path for names not on the card.

## Consequences for custom sounds
- **File swap works in principle**: the firmware plays whatever file on the card carries the requested basename. Replace `Sleep_Sounds/<name>.wav` (or `Rest_Sounds/WAV/NNN_x.wav`) with same-name, same-format audio and select that sound in the app/HA.
- **Watch the flash cache**: the first ~15 s play from SD, then it may switch to the `samples` cache. Unknown whether the cache key includes size/checksum; if a swapped file "reverts" after 15 s, the cache is the reason (mitigations: keep the new file large so it is not cacheable, or match size). `sd_chksum` exists in the firmware; what it checksums beyond `Release_date.txt` is unknown.
- **Format to match**: Sleep_Sounds = PCM 16-bit stereo 44.1 kHz; Rest_Sounds/WAV = PCM 16-bit mono 32 kHz (see `sound-map.md`).
- Adding entirely *new* sounds needs a new URL basename to be requested, i.e. a cloud/app entry or a spoofed shadow update; that's the harder path (MQTT over TLS to AWS with device certs in NVS).
- HTTPS everywhere, so DNS spoofing of the CDN is not a route without the device's trust store.
- Debug log is verbose and lands on the card every boot → cheap telemetry for every experiment; no UART needed for the first tests.

## Next
1. Swap test A (no cache ambiguity): replace a **large** Sleep_Sounds track, e.g. `Forest_Lake_20191220.wav` (31 MB, favorite #2), with custom stereo 16-bit 44.1 kHz WAV of similar size; select Forest Lake; read `Logs/Debug-1.log` afterwards.
2. Swap test B: replace `003_pinknoise16.wav` (small, cacheable) and observe whether the cache switch changes what's heard.
3. Decode the rest of `RDL_data.ini` fields (color, volume, step timing) against the RDL JSON in the log.
