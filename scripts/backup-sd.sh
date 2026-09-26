#!/usr/bin/env bash
# Image the Hatch microSD card READ-ONLY into backups/ and record its sha256 in dumps/.
# Run as:  sudo scripts/backup-sd.sh            (auto-detects the single non-empty removable USB disk)
#          sudo scripts/backup-sd.sh /dev/sdX   (explicit device)
set -euo pipefail
cd "$(dirname "$0")/.."
DEV="${1:-}"
if [[ -z "$DEV" ]]; then
  # Candidates: non-empty removable USB disks, or the laptop's built-in SD slot (mmcblkN)
  mapfile -t CANDS < <(lsblk -dnpo NAME,SIZE,RM,TRAN | awk '(($3==1 && $4=="usb") || $1 ~ /mmcblk/) && $2!="0B"{print $1}')
  if [[ ${#CANDS[@]} -ne 1 ]]; then
    echo "Expected exactly one non-empty removable USB disk, found: ${CANDS[*]:-none}" >&2; exit 1
  fi
  DEV="${CANDS[0]}"
fi
echo "Device: $DEV"; lsblk -o NAME,SIZE,RM,MODEL,FSTYPE,LABEL,MOUNTPOINTS "$DEV"
# Unmount anything auto-mounted from it (never write to it).
for p in $(lsblk -lnpo NAME,MOUNTPOINTS "$DEV" | awk '$2!=""{print $1}'); do umount "$p" && echo "unmounted $p"; done
blockdev --setro "$DEV" || true
OUT="backups/hatch-sd-$(date +%Y%m%d).img"
[[ -e "$OUT" ]] && { echo "$OUT already exists, refusing to overwrite" >&2; exit 1; }
dd if="$DEV" of="$OUT" bs=4M status=progress conv=fsync
chown "${SUDO_UID:-1000}:${SUDO_GID:-1000}" "$OUT"
sha256sum "$OUT" | tee -a dumps/sha256sums.txt
ls -l "$OUT"
