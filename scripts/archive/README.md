# Archived scripts

One-off tools from the bring-up (September/October 2026). They did their job once and are kept for reference,
not maintained. Several carry values from the original unit (device paths, bad-sector offsets of one card).

| Script | What it was for |
|---|---|
| `swap-test.sh` | Stock-firmware experiment: replace one sound on a cloned card by file name |
| `snapshot-clone.sh`, `diff-images.py` | Snapshot the clone card after a session in the device and diff two images |
| `rescue-ini.sh` | Recover `RDL_data.ini` around the original card's bad sectors (offsets hard-coded) |
| `analyze-audio.py` | Loudness, spectrum and loop-seam analysis of the stock sounds (`notes/stock-audio-analysis.md`) |
| `r2-pinmap.sh` | radare2 helper over the stock firmware ELF for the GPIO map (`notes/gpio-map.md`) |
