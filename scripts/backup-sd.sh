#!/usr/bin/env bash
# Image the Hatch microSD card READ-ONLY into backups/ and record its sha256 in dumps/.
# Run as:  sudo scripts/backup-sd.sh            (auto-detects the single non-empty removable USB disk / mmcblk)
#          sudo scripts/backup-sd.sh /dev/sdX   (explicit device)
# Uses ddrescue when installed (survives USB disconnects: re-run and it resumes from the .map), else dd.
set -euo pipefail
cd "$(dirname "$0")/.."
DEV="${1:-}"
if [[ -z "$DEV" ]]; then
  mapfile -t CANDS < <(lsblk -dnpo NAME,SIZE,RM,TRAN | awk '(($3==1 && $4=="usb") || $1 ~ /mmcblk/) && $2!="0B"{print $1}')
  if [[ ${#CANDS[@]} -ne 1 ]]; then
    echo "Expected exactly one non-empty removable disk, found: ${CANDS[*]:-none}" >&2; exit 1
  fi
  DEV="${CANDS[0]}"
fi
OUT="backups/hatch-sd-$(date +%Y%m%d).img"
MAP="$OUT.map"
wait_dev() { until [[ -b "$DEV" ]] && [[ "$(blockdev --getsize64 "$DEV" 2>/dev/null || echo 0)" -gt 0 ]]; do printf '.'; sleep 1; done; echo; }
prep_dev() {
  for p in $(lsblk -lnpo NAME,MOUNTPOINTS "$DEV" 2>/dev/null | awk '$2!=""{print $1}'); do umount "$p" && echo "unmounted $p"; done
  blockdev --setro "$DEV" 2>/dev/null || true
}
wait_dev; lsblk -o NAME,SIZE,RM,MODEL,FSTYPE,LABEL,MOUNTPOINTS "$DEV"; prep_dev
if command -v ddrescue >/dev/null; then
  # Loop: each USB drop makes ddrescue exit; re-run resumes from the map until no untried/bad areas remain.
  for attempt in $(seq 1 200); do
    wait_dev; prep_dev
    if ddrescue -n -b 512 -c 2048 "$DEV" "$OUT" "$MAP"; then
      wait_dev; prep_dev; ddrescue -r3 -b 512 "$DEV" "$OUT" "$MAP" && break
    fi
    echo "attempt $attempt ended (device dropped?), retrying in 3s"; sleep 3
  done
  ddrescuelog -t "$MAP" 2>/dev/null || true
else
  [[ -e "$OUT" ]] && { echo "$OUT already exists, refusing to overwrite (install gnu-ddrescue for resumable imaging)" >&2; exit 1; }
  dd if="$DEV" of="$OUT" bs=4M status=progress conv=fsync
fi
chown "${SUDO_UID:-1000}:${SUDO_GID:-1000}" "$OUT" "$MAP" 2>/dev/null || true
sha256sum "$OUT" | tee -a dumps/sha256sums.txt
ls -l "$OUT"
