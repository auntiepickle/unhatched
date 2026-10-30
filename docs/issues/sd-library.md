# SD-card library for Playtime (ISSUES #22)

Goal (the maintainer, 2026-10-03): "Ideally we have everything on the SD card, but streaming works perfectly too."
The maintainer lifted the no-write rule for a dedicated folder. Content on the card means no Wi-Fi in the audio path.

## Constraints
- Write only under `/Playtime/` on the **clone** card. Never touch `Rest_Sounds/` (the night sounds, Water) or
  anything else, and never format.
- Write only while idle (no card or stream playback), to a temp name, then `fsync` and `rename`. A power cut
  mid-write leaves at most a stray `*.part` file. FAT itself can still be damaged by a power cut during a write,
  which is the residual risk the maintainer accepted.
- The card player (`hatch_sd.h`) decodes **WAV PCM only**. FLAC/MP3 decoding lives in the media pipeline, which
  only takes URLs. So the card holds **WAV** copies: 48 kHz (or the source rate, never 44.1k) mono 16-bit.
  Size is about 5.8 MB/min. All 21 songs (~45 min) plus ~370 speech pieces (~60 min) is about 600 MB, fine
  on 32 GB.

## Design
**Status: built, rc14 to rc20 (2026-10-03 to 10-07).** The plan below is kept as written; the implementation differs
in these points: the index is `card/index.txt` (`path\tbytes\tcrc32`), not `index.json`/sha256; verification is
size + CRC32 (`hatch_card.h`); since rc20 the sync keeps downloading while the card plays and pauses only for
streams; play-once reports through `SD Sound Playing` (there is no separate `Card Finished` event); the whole
library, stories included (24 kHz), is on the card: 547 files.

1. **Content side (build machine / HA)**:
   - `scripts/show/card_export.py` writes `card/` WAV copies of everything plus `card/index.json` (path, bytes,
     sha256, duration).
   - HA mirrors it like `show/` (`/local/hatch/card/...`).
2. **Firmware: downloader**:
   - A `Card Sync` button and `Card Sync Status` text sensor.
   - A FreeRTOS task (priority 2, below audio) fetches `index.json` with `esp_http_client`, compares it with
     `/Playtime/index.json` on the card, and downloads missing or changed files one at a time.
   - Each download pauses whenever audio starts and resumes when idle.
   - Verifies the size (and optionally a CRC32 from the index), then renames.
   - Deletes files no longer in the index (only under `/Playtime/`).
3. **Firmware: play once**:
   - The card player gets `play_once(path)` alongside the loop mode, with the same fades and level tap.
   - A `Card Play` text entity: write a path to play it once; `Card Playing` binary sensor plus a
     `Card Finished` event, so the show knows when an item ended.
   - Card playback must take the speaker cleanly from or to streams, like the loop mode does today.
4. **Show**: for each item, if the card index (read via the API or mirrored locally) has it, use `Card Play`;
   otherwise stream as today. Toot/resume and gestures work for both (resume = start the card file at an offset).

## Risks / tests
- SDMMC 1-bit write speed. Measure it; expected 1-3 MB/s. A first full sync of ~600 MB takes 5-10 min, while idle.
- CPU: downloads at low priority. Never sync while audio plays.
- Test with a scratch file first; check FAT integrity (read back, list) and that `Rest_Sounds` is untouched
  (sha256 of the night files before and after).
