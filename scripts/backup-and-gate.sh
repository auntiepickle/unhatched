#!/usr/bin/env bash
# Safe backup flow for the Hatch WROVER over UART. READ-ONLY except it WRITES backup files.
# It does NOT flash anything. Order: comms -> MAC -> eFuse HARD GATE -> full 16MB backup -> sha256.
# Usage: scripts/backup-and-gate.sh [/dev/ttyUSB0]
# Needs esptool 5.x + serial access (uucp group, or run with sudo). Enter download mode first: IO0 low at power-up.
set -uo pipefail
cd "$(dirname "$0")/.."
PORT="${1:-/dev/ttyUSB0}"
mkdir -p backups dumps/local   # dumps/local/local is git-ignored: it holds YOUR unit's MAC, eFuses and hashes
say(){ printf '\n=== %s ===\n' "$*"; }

say "1. Comms (chip-id / flash-id)"
esptool --port "$PORT" chip-id || { echo "!! no comms — check TX/RX swap, 3.3V, IO0 low at reset, common GND"; exit 1; }
esptool --port "$PORT" flash-id

say "2. Base/STA MAC${HATCH_EXPECTED_MAC:+ (expect $HATCH_EXPECTED_MAC)}"   # Hatch units start 34:94:54
esptool --port "$PORT" read-mac | tee dumps/local/read-mac.txt

say "3. eFuse summary -> dumps/local/efuse-summary.txt (HARD GATE)"
set +e
espefuse --port "$PORT" summary 2>&1 | tee dumps/local/efuse-summary.txt
EFUSE_RC=${PIPESTATUS[0]}
set -e
GATE=0
# The gate FAILS CLOSED: every "safe" value must be positively present in the summary.
if [ "$EFUSE_RC" -ne 0 ]; then echo "!! espefuse failed (exit $EFUSE_RC)"; GATE=1; fi
grep -Eq 'FLASH_CRYPT_CNT .*= 0 ' dumps/local/efuse-summary.txt || { echo "!! FLASH_CRYPT_CNT is not provably 0 (flash encryption?)"; GATE=1; }
grep -Eq 'ABS_DONE_0 .*= False ' dumps/local/efuse-summary.txt || { echo "!! ABS_DONE_0 is not provably False (secure boot v1?)"; GATE=1; }
grep -Eq 'ABS_DONE_1 .*= False ' dumps/local/efuse-summary.txt || { echo "!! ABS_DONE_1 is not provably False (secure boot v2?)"; GATE=1; }
if [ "$GATE" -ne 0 ]; then
  echo; echo "############################################################"
  echo "STOP. flash-encryption / secure-boot is enabled or could not be ruled out."
  echo "Do NOT flash ESPHome. Review dumps/local/efuse-summary.txt and report."
  echo "############################################################"
  exit 2
fi
echo "Gate OK: no flash-encryption / secure-boot detected. (Eyeball dumps/local/efuse-summary.txt to be sure.)"

say "4. FULL 16 MB backup (SECRET — holds Wi-Fi creds + AWS cert/key; gitignored, never push)"
OUT="backups/stock-flash-16MB-$(date +%Y%m%d).bin"
[ -e "$OUT" ] && { echo "$OUT exists, refusing to overwrite"; exit 1; }
esptool --port "$PORT" --after no-reset --baud 460800 read-flash 0 0x1000000 "$OUT" || { echo "!! read-flash failed"; exit 1; }
python3 scripts/stub-baud-reset.py "$PORT" 460800   # the stub stays at 460800 otherwise and the next esptool call cannot sync
sha256sum "$OUT" | tee -a dumps/local/sha256sums.txt
ls -l "$OUT"
if [ "${VERIFY:-0}" = "1" ]; then
  say "4b. VERIFY: second full read + cmp"
  if esptool --port "$PORT" --after no-reset --baud 460800 read-flash 0 0x1000000 "$OUT.verify"; then
    python3 scripts/stub-baud-reset.py "$PORT" 460800
    if cmp "$OUT" "$OUT.verify"; then echo "VERIFY OK — two independent reads identical"; rm -f "$OUT.verify"
    else echo "!! VERIFY MISMATCH — the two reads differ; do not trust this backup"; exit 3; fi
  else echo "!! second read FAILED to run (comms), backup itself is unverified — fix comms and re-run the verify"; exit 4; fi
fi
# Partition table + NVS: carved from the image just read (no extra serial traffic).
python3 - "$OUT" <<'PY' | tee dumps/local/partitions.txt
import struct, sys, time
d=open(sys.argv[1],'rb').read()
print(f"{'label':<11} type sub   offset     size")
for i in range(0x8000,0x8c00,32):
    e=d[i:i+32]
    if e[:2]!=b'\xaa\x50': break
    lab=e[12:28].split(b'\0')[0].decode(errors='replace'); t,st=e[2],e[3]; off,sz=struct.unpack_from('<II',e,4)
    print(f"{lab:<11} {t:02x}   {st:02x}   {off:#08x}   {sz:#08x}")
    if t==1 and st==2:
        open(f"backups/nvs-stock-{time.strftime('%Y%m%d')}.bin",'wb').write(d[off:off+sz]); print(f"# NVS carved from {off:#x}+{sz:#x} (SECRET)")
open('dumps/local/bootloader.bin','wb').write(d[0x1000:0x8000])
PY
echo
echo "NEXT: copy $OUT off-laptop, THEN follow docs/flashing.md (minimal factory image first, then OTA the full config)."
echo "Rollback if needed:  esptool --port $PORT write-flash 0 $OUT"
