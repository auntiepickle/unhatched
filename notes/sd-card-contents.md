# microSD card contents (Hatch Rest 2nd gen, fw 7.1.641)

Imaged 2026-09-26 with ddrescue from the dock's microSD slot. Image: `backups/hatch-sd-20260926.img` (untracked). Full listing: `dumps/listing.txt` (size, byte offset in image, contiguous?, path), produced by `scripts/fat32_ls.py` straight from the image (no mount needed).

## Layout
- 16 GB card (31116288 × 512 B sectors), MBR, disk id 0x00000000.
- Partition 1: type 0x0c (W95 FAT32 LBA), start LBA 8192, 14.8 GiB.
- FAT32, label `NO NAME`, 32 KiB clusters (64 sectors), 598 reserved sectors, 2 FATs.
- ~7.7 GB in use; data ends ~8.5 GB into the disk; the rest is empty.
- `System Volume Information/` present → the card has been in a Windows machine at some point (factory or the maintainer's PC today).

## Tree
| Path | Count | Size | Notes |
|---|---|---|---|
| `Restore_Sounds/` | 340 mp3 | 5.7 GB | Stories, meditations, music, white noise. MP3 128 kbps 44.1 kHz, some with ID3v2.3 tags. Names like `Calm_Sleep_20200229.mp3` (name + date). |
| `RestMini_Sounds/` | 134 mp3 | 0.94 GB | Same format; 9 filenames also appear in Restore_Sounds. |
| `Sleep_Sounds/` | 128 wav | 0.86 GB | PCM WAV, 16-bit stereo 44.1 kHz. Non-standard chunk order (`JUNK`, `fmt `, sometimes `fact`/`bext`, then `data`). E.g. `Brown_Noise_20191220.wav`, `Beach_Ambience_20191223.wav`, `Heartbeat_75_20191220.wav`, `AlarmBeep_20191122.wav`. |
| `Rest_Sounds/WAV/` | 17 wav | 32 MB | PCM 16-bit mono 32 kHz (also 8 kHz, 16 kHz). Numbered `001_heartbeat.wav` … `014_rockabye16.wav`, `153_testcomplete16.wav`, several 44-byte `*_zero_len.wav` placeholders. Looks like the 1st-gen Rest / Rest+ sound set. |
| `Rest_Sounds/BIN/` | 14 files | 32 MB | Headerless raw PCM, same clips as WAV/, named `NNN_name___<samplerate>` (e.g. `002_waterstreamsmallclose16___32000`), exactly half the WAV size → 8-bit mono. Plus `restPlus_DFU_9_9_9.bin` (16 MB, structured container, contents look compressed/encrypted; "restPlus" = Hatch Rest+, nRF-based 1st gen). Probably factory-test / legacy leftovers. |
| `Alarm_Sounds/` | 0 | | empty |
| `Downloaded/` | 3 wav | 33 MB | `Forest_Lake_20220214.wav` (31 MB, PCM 16-bit stereo 44.1 kHz), `RIOT_BrownNoise_CGV3_20240115.wav` (1 MB, fragmented), `noSound.wav` (0 B). Sub-dirs `COLOR/` and `FW/` are empty. This is where the app-pushed downloads land. |
| `Logs/` | 0 | | empty |
| `RDL_data.ini` | 11 KB | | Config/index file. **Sits in the card's bad zone; not recovered on the first passes.** |
| `RDL_data_dirty.txt` | 1 B | | contains `n` |
| `.tmpwav` | 7.3 MB | | fragmented temp file (in-progress download?) |
| `Release_date.txt` | 10 B | | `04-12-2021` |

No certificates, keys, Wi-Fi or cloud credential files on the card. Device identity/creds presumably live in ESP32 NVS flash.

## Card health
ddrescue read errors (SCSI "Aborted Command / Incompatible medium installed") only in 5.60–5.67 GB: the region holding `RDL_data.ini`, `.tmpwav`, `Logs/`, `Downloaded/` — i.e. the blocks the device rewrites most. Bad areas after pass 1: ~512 B + 478 KB at `RDL_data.ini`, 256 KB at 5.65 GB (free space or `.tmpwav` fragment), 668 KB inside `RIOT_BrownNoise_CGV3_20240115.wav`. Suggests the card is wearing out there. Consider cloning to a fresh card before any experiments.

## Implications for custom sounds
- Sounds are ordinary MP3/WAV files with human-readable names; nothing is encrypted or renamed.
- Open question: does the firmware enumerate the folders, or does it use `RDL_data.ini` (and/or the cloud) as the index? `RDL_data.ini` needs to be recovered (retry pass) or read from the ESP32 side to answer that. The `Downloaded/` folder is the obvious place the app drops new content, so mimicking that path is the most likely route.
