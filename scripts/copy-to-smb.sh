#!/usr/bin/env bash
# Copy the latest SD-card image + its sha256 list to a private SMB share (off-device backup).
# The image contains the device's Wi-Fi credentials and cloud certificate: use a share only you can read.
# Usage: SMB_HOST=nas SMB_SHARE=private scripts/copy-to-smb.sh [smb-user]   (prompts for the SMB password)
set -euo pipefail
cd "$(dirname "$0")/.."
HOST="${SMB_HOST:?set SMB_HOST to the server name or IP}"
SHARE="${SMB_SHARE:?set SMB_SHARE to the share name}"
USER_="${1:-$USER}"
IMG=$(ls -t backups/hatch-sd-*.img | head -1)
echo "Waiting for $IMG to be hashed (backup finished)..."
until grep -q "$(basename "$IMG")" dumps/sha256sums.txt 2>/dev/null; do sleep 5; done
ls -l "$IMG"
smbclient "//$HOST/$SHARE" -U "$USER_" -c "mkdir hatch-backups; cd hatch-backups; put $IMG $(basename "$IMG"); put dumps/sha256sums.txt sha256sums.txt; ls"
echo "Verifying remote size..."
smbclient "//$HOST/$SHARE" -U "$USER_" -c "cd hatch-backups; ls"
