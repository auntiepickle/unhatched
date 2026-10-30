#!/usr/bin/env bash
# Write the rescued image to a NEW microSD card, with guards against writing to the original card.
# Usage: sudo scripts/write-new-card.sh /dev/sdX
set -euo pipefail
cd "$(dirname "$0")/.."
DEV="${1:?usage: sudo scripts/write-new-card.sh /dev/sdX}"
IMG=$(ls -t backups/hatch-sd-*.img | head -1)
[[ -b "$DEV" ]] || { echo "$DEV is not a block device"; exit 1; }
lsblk -o NAME,SIZE,RM,MODEL,TRAN,FSTYPE,LABEL,MOUNTPOINTS "$DEV"
TRAN=$(lsblk -dno TRAN "$DEV"); RM=$(lsblk -dno RM "$DEV")
[[ "$TRAN" == "usb" || "$DEV" == /dev/mmcblk* ]] || { echo "refusing: $DEV is not a USB/mmc removable device"; exit 1; }
[[ "$RM" == "1" || "$DEV" == /dev/mmcblk* ]] || { echo "refusing: $DEV is not marked removable"; exit 1; }
IMGSZ=$(stat -c %s "$IMG"); DEVSZ=$(blockdev --getsize64 "$DEV")
echo "image: $IMG ($IMGSZ bytes)  target: $DEV ($DEVSZ bytes)"
(( DEVSZ >= IMGSZ )) || { echo "refusing: target card is smaller than the image"; exit 1; }
# Guard: is this the ORIGINAL card? Compare the FAT32 boot sector (LBA 8192) and the first FAT sector.
if cmp -s -n 512 <(dd if="$DEV" bs=512 skip=8192 count=1 2>/dev/null) <(dd if="$IMG" bs=512 skip=8192 count=1 2>/dev/null) \
   && cmp -s -n 4096 <(dd if="$DEV" bs=512 skip=8790 count=8 2>/dev/null) <(dd if="$IMG" bs=512 skip=8790 count=8 2>/dev/null); then
  echo "REFUSING: $DEV already contains this filesystem. This looks like the ORIGINAL Hatch card. Insert the new card."; exit 1
fi
for p in $(lsblk -lnpo NAME,MOUNTPOINTS "$DEV" | awk '$2!=""{print $1}'); do umount "$p" && echo "unmounted $p"; done
echo; echo "About to ERASE $DEV and write $IMG onto it. Type WRITE to continue:"; read -r ans; [[ "$ans" == "WRITE" ]] || { echo aborted; exit 1; }
blockdev --setrw "$DEV"
dd if="$IMG" of="$DEV" bs=4M status=progress conv=fsync
sync; blockdev --rereadpt "$DEV" || true
echo "Verifying the used region (first 8.6 GB) against the image..."
if cmp -n 8600000000 "$IMG" "$DEV"; then echo "VERIFY OK"; else echo "VERIFY FAILED"; exit 1; fi
lsblk -o NAME,SIZE,FSTYPE,LABEL "$DEV"
