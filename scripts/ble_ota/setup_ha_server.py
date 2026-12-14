#!/usr/bin/env python3
"""Set up Home Assistant to serve firmware for OTA flashing.

Copies the firmware .ota.bin to HA's /config/www/ directory so it's
accessible at http://<ha-ip>:8123/local/unhatched/firmware.ota.bin

This script uses the same secrets.yaml as the other Hatch tools.
"""

import argparse
import hashlib
import os
import re
import shutil
import struct
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def get_ha_url():
    """Read HA URL from secrets.yaml."""
    secrets_path = os.path.join(REPO, "secrets.yaml")
    with open(secrets_path) as f:
        text = f.read()
    m = re.search(r'^ha_url:\s*"?([^"\n]+)"?', text, re.M)
    if not m:
        raise RuntimeError("ha_url not found in secrets.yaml")
    return m.group(1).rstrip("/")


def get_ha_token():
    """Read HA long-lived access token from secrets.yaml."""
    secrets_path = os.path.join(REPO, "secrets.yaml")
    with open(secrets_path) as f:
        text = f.read()
    m = re.search(r'^ha_token:\s*"?([^"\n]+)"?', text, re.M)
    if not m:
        return None
    return m.group(1)


def validate_firmware(path):
    """Quick firmware image validation."""
    with open(path, "rb") as f:
        data = f.read()
    if data[0] != 0xE9:
        return None, f"Bad magic: 0x{data[0]:02x}"
    if data[23] == 1:
        if hashlib.sha256(data[:-32]).digest() != data[-32:]:
            return None, "SHA-256 mismatch"
    magic = struct.pack("<I", 0xABCD5432)
    idx = data.find(magic)
    info = {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()[:16]}
    if idx >= 0:
        d = data[idx:]
        info["version"] = d[16:48].split(b"\0")[0].decode(errors="replace")
        info["project"] = d[48:80].split(b"\0")[0].decode(errors="replace")
    return info, None


def upload_via_api(ha_url, token, firmware_path, dest_name):
    """Upload firmware to HA's www directory via the API."""
    import requests

    # Create the directory first
    api = f"{ha_url}/api"
    headers = {"Authorization": f"Bearer {token}"}

    # Check if www/unhatched directory exists by trying to list it
    # HA doesn't have a direct file upload API for www/, but we can use
    # the supervisor API if running HAOS, or fall back to instructions.
    print(f"HA URL: {ha_url}")
    print(f"Testing HA connectivity...")

    r = requests.get(f"{api}/", headers=headers, verify=False, timeout=10)
    if r.status_code != 200:
        print(f"ERROR: HA API returned {r.status_code}")
        return False

    print(f"HA is reachable.")

    # Try supervisor API (HAOS only)
    # POST /api/hassio/ingress/... won't work, but we can try the
    # file editor or Samba approach
    print(f"\nTo serve firmware from HA:")
    print(f"  1. Copy the firmware to HA's config/www/unhatched/ directory")
    print(f"  2. The URL will be: {ha_url}/local/unhatched/{dest_name}")
    print(f"\nIf using SMB/Samba add-on:")
    print(f"  mkdir -p //<ha-host>/config/www/unhatched/")
    print(f"  cp {firmware_path} //<ha-host>/config/www/unhatched/{dest_name}")
    return True


def main():
    parser = argparse.ArgumentParser(description="Set up HA firmware serving")
    parser.add_argument("firmware", help="Path to .ota.bin file")
    parser.add_argument("--name", default="firmware.ota.bin",
                        help="Filename on the server")
    parser.add_argument("--check", action="store_true",
                        help="Just check if the file is accessible")
    args = parser.parse_args()

    if not os.path.exists(args.firmware):
        print(f"ERROR: {args.firmware} not found")
        sys.exit(1)

    info, err = validate_firmware(args.firmware)
    if err:
        print(f"ERROR: Invalid firmware: {err}")
        sys.exit(1)

    print(f"Firmware: {args.firmware}")
    print(f"  Size: {info['size']:,} bytes")
    print(f"  SHA256: {info['sha256']}...")
    if "version" in info:
        print(f"  Version: {info['version']}")
        print(f"  Project: {info['project']}")

    ha_url = get_ha_url()
    target_url = f"{ha_url}/local/unhatched/{args.name}"
    print(f"\nTarget URL: {target_url}")

    if args.check:
        import requests
        try:
            r = requests.head(target_url, verify=False, timeout=10)
            if r.status_code == 200:
                print(f"  ACCESSIBLE (status {r.status_code})")
            else:
                print(f"  NOT FOUND (status {r.status_code})")
        except Exception as e:
            print(f"  ERROR: {e}")
        return

    # Try to find HA's www directory via known mount points
    www_paths = [
        "/mnt/precious/root/homeassistant/www",
        "/mnt/precious/root/ha/www",
        "/mnt/precious/root/config/www",
    ]

    # Also check if we can reach it via the HA config path in secrets
    for base in www_paths:
        if os.path.isdir(base):
            dest_dir = os.path.join(base, "unhatched")
            os.makedirs(dest_dir, exist_ok=True)
            dest = os.path.join(dest_dir, args.name)
            print(f"\nCopying to: {dest}")
            shutil.copy2(args.firmware, dest)
            print(f"Done! Firmware served at: {target_url}")
            return

    # Try HA API upload
    token = get_ha_token()
    if token:
        upload_via_api(ha_url, token, args.firmware, args.name)
    else:
        print(f"\nCouldn't find HA www directory or token.")
        print(f"Manual steps:")
        print(f"  1. Create directory: config/www/unhatched/")
        print(f"  2. Copy {args.firmware} to config/www/unhatched/{args.name}")
        print(f"  3. Firmware will be at: {target_url}")


if __name__ == "__main__":
    main()
