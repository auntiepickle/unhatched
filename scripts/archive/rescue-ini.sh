#!/usr/bin/env bash
# Targeted follow-up after backup-sd.sh's first pass: scrape only the areas that matter, time-box the rest,
# then hash the image so copy-to-smb.sh can proceed.  Run: sudo scripts/rescue-ini.sh /dev/sdX
set -uo pipefail
cd "$(dirname "$0")/.."
DEV="${1:-/dev/sdb}"
OUT=$(ls -t backups/hatch-sd-*.img | head -1); MAP="$OUT.map"
blockdev --setro "$DEV" 2>/dev/null || true
echo "== 1/3 RDL_data.ini region (12 KiB @0x14E28B000): full scrape, 3 retries"
ddrescue -r3 -b 512 -i 0x14E28B000 -s 0x3000 "$DEV" "$OUT" "$MAP"
echo "== 2/3 free-space/tmp region (@0x150BC8000, 160 KiB): scrape, stop after 90 s without a good read"
ddrescue -r1 -b 512 -T 90 -i 0x150BC8000 -s 0x28000 "$DEV" "$OUT" "$MAP"
echo "== 3/3 RIOT_BrownNoise region (@0x151A5D000, 668 KiB): scrape, stop after 90 s without a good read"
ddrescue -r1 -b 512 -T 90 -i 0x151A5D000 -s 0xA3000 "$DEV" "$OUT" "$MAP"
echo "== map summary"; ddrescuelog -t "$MAP"
chown "${SUDO_UID:-1000}:${SUDO_GID:-1000}" "$OUT" "$MAP" 2>/dev/null || true
echo "== sha256"; sha256sum "$OUT" | tee -a dumps/sha256sums.txt
ls -l "$OUT"
