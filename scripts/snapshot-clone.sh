#!/usr/bin/env bash
# Read-only snapshot of the CLONE card (first 16 GB = the Hatch partition) so we can diff it against the golden image.
# Usage: sudo scripts/snapshot-clone.sh /dev/sdX
set -euo pipefail
cd "$(dirname "$0")/.."
DEV="${1:?usage: sudo scripts/snapshot-clone.sh /dev/sdX}"
GOLD=backups/hatch-sd-20260926.img
[[ -b "$DEV" ]] || { echo "$DEV is not a block device"; exit 1; }
[[ "$(lsblk -dno TRAN "$DEV")" == "usb" || "$DEV" == /dev/mmcblk* ]] || { echo "refusing: not a removable USB/mmc device"; exit 1; }
for p in $(lsblk -lnpo NAME,MOUNTPOINTS "$DEV" | awk '$2!=""{print $1}'); do umount "$p" && echo "unmounted $p"; done
blockdev --setro "$DEV"
OUT="backups/hatch-clone-$(date +%Y%m%d-%H%M).img"
SZ=$(stat -c %s "$GOLD")
echo "reading $SZ bytes from $DEV -> $OUT"
dd if="$DEV" of="$OUT" bs=4M count=$((SZ/4194304)) status=progress conv=fsync iflag=fullblock
chown "${SUDO_UID:-1000}:${SUDO_GID:-1000}" "$OUT"
sha256sum "$OUT" | tee -a dumps/sha256sums.txt
echo "diffing against golden image..."
python3 scripts/diff-images.py "$GOLD" "$OUT" | tee "dumps/diff-$(basename "$OUT" .img).txt"
