#!/usr/bin/env bash
# Tomorrow's safe backup flow for the Hatch WROVER over UART. READ-ONLY except it WRITES backup files.
# It does NOT flash anything. Order: comms -> MAC -> eFuse HARD GATE -> full 16MB backup -> sha256.
# Usage: scripts/backup-and-gate.sh [/dev/ttyUSB0]
# Needs esptool 5.x + serial access (uucp group, or run with sudo). Enter download mode first: IO0 low at power-up.
set -uo pipefail
cd "$(dirname "$0")/.."
PORT="${1:-/dev/ttyUSB0}"
mkdir -p backups dumps
say(){ printf '\n=== %s ===\n' "$*"; }

say "1. Comms (chip-id / flash-id)"
esptool --port "$PORT" chip-id || { echo "!! no comms — check TX/RX swap, 3.3V, IO0 low at reset, common GND"; exit 1; }
esptool --port "$PORT" flash-id

say "2. Base/STA MAC (expect 34:94:54:4F:22:28)"
esptool --port "$PORT" read-mac | tee dumps/read-mac.txt

say "3. eFuse summary -> dumps/efuse-summary.txt (HARD GATE)"
espefuse --port "$PORT" summary 2>&1 | tee dumps/efuse-summary.txt
GATE=0
# Flash encryption: FLASH_CRYPT_CNT > 0 means enabled.
if grep -Ei 'FLASH_CRYPT_CNT' dumps/efuse-summary.txt | grep -Eqv '= 0\b|= 0 R|Disable'; then
  if grep -Ei 'FLASH_CRYPT_CNT.*= [1-9]' dumps/efuse-summary.txt >/dev/null; then echo "!! FLASH ENCRYPTION APPEARS ENABLED"; GATE=1; fi
fi
# Secure boot v1/v2: ABS_DONE_0 / ABS_DONE_1 True, or SECURE_BOOT_EN True.
if grep -Ei 'ABS_DONE_0|ABS_DONE_1|SECURE_BOOT_EN' dumps/efuse-summary.txt | grep -Eiq 'True|= 1\b'; then
  echo "!! SECURE BOOT APPEARS ENABLED"; GATE=1
fi
if [ "$GATE" -ne 0 ]; then
  echo; echo "############################################################"
  echo "STOP. flash-encryption or secure-boot looks ENABLED."
  echo "Do NOT flash ESPHome. Review dumps/efuse-summary.txt and report."
  echo "############################################################"
  exit 2
fi
echo "Gate OK: no flash-encryption / secure-boot detected. (Eyeball dumps/efuse-summary.txt to be sure.)"

say "4. FULL 16 MB backup (SECRET — holds Wi-Fi creds + AWS cert/key; gitignored, never push)"
OUT="backups/stock-flash-16MB-$(date +%Y%m%d).bin"
[ -e "$OUT" ] && { echo "$OUT exists, refusing to overwrite"; exit 1; }
esptool --port "$PORT" --baud 460800 read-flash 0 0x1000000 "$OUT" || { echo "!! read-flash failed"; exit 1; }
sha256sum "$OUT" | tee -a dumps/sha256sums.txt
ls -l "$OUT"
# Also grab NVS alone (creds) for convenience — same secrecy.
esptool --port "$PORT" read-flash 0x9000 0x6000 "backups/nvs-stock-$(date +%Y%m%d).bin" 2>/dev/null && echo "(NVS dumped too)"
echo
echo "NEXT: copy $OUT off-laptop, THEN flash ESPHome:  esphome run hatch-rest.yaml"
echo "Rollback if needed:  esptool --port $PORT write-flash 0 $OUT"
