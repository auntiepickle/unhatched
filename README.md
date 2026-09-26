# Hatch Rest 2nd gen — reverse engineering notes

**Goal:** custom sounds on the nursery Hatch Rest (2nd gen), later possibly ESPHome.
**Device is irreplaceable (nursery sound machine). Everything here is READ-ONLY until decided otherwise.**

## Device facts
- FCC ID: 2AFYZ-HBREST2
- Home Assistant model string: `RestIot`
- Firmware: 7.1.641
- Wi-Fi MAC: 34:94:54:4f:22:28
- SoC/module: ESP32-WROVER-E (from FCC internal photos)
- Storage: microSD slot on main board
- LEDs: ring of 6 RGB + ~12 white
- Inputs: 3 buttons
- Clock display module: `SKT18411WAAW`, 16-pin driver
- 2x5 header to base board — likely factory programming/UART port (Q9/Q10 auto-program transistors next to the ESP32 module)

## Repo layout
- `notes/` findings, pinouts
- `backups/` raw images (**untracked**, see .gitignore — keep a second copy off-laptop)
- `dumps/` hashes, file listings, manifests (no secrets)
- `scripts/` helper scripts

## Rules
- Never write to the card or the device flash without an explicit decision.
- Never commit images, certs, keys, Wi-Fi creds. Never push images anywhere.

## Log
- 2026-09-26: Repo created on cutter. Card reader (Realtek 0bda:0301, slots sda–sde) reported no media; backup not yet taken. Added `scripts/backup-sd.sh`.
- 2026-09-26: backup blocked, no microSD reader/adapter on cutter (USB reader and built-in slot are full-size SD only); card returned to the Hatch for bedtime. Resume with `sudo scripts/backup-sd.sh` once a reader is available.
