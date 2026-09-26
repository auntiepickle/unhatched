#!/usr/bin/env bash
# Copy the latest SD image + sha256 list to the chrisPrivate share on precious (prompts for the SMB password).
# Usage: scripts/copy-to-smb.sh [smb-user]   (default: piekel)
set -euo pipefail
cd "$(dirname "$0")/.."
USER_="${1:-piekel}"
IMG=$(ls -t backups/hatch-sd-*.img | head -1)
echo "Waiting for $IMG to be hashed (backup finished)..."
until grep -q "$(basename "$IMG")" dumps/sha256sums.txt 2>/dev/null; do sleep 5; done
ls -l "$IMG"
smbclient "//192.168.1.41/chrisPrivate" -U "$USER_" -c "mkdir hatch-backups; cd hatch-backups; put $IMG $(basename "$IMG"); put dumps/sha256sums.txt sha256sums.txt; ls"
echo "Verifying remote size..."
smbclient "//192.168.1.41/chrisPrivate" -U "$USER_" -c "cd hatch-backups; ls" 
