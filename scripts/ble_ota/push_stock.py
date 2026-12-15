#!/usr/bin/env python3
"""Push stock firmware onto the Hatch via ESPHome OTA.

This pushes the stock Hatch firmware through ESPHome's native OTA protocol.
The device will reboot into stock firmware.

ROLLBACK EXPECTATION (not guaranteed):
  ESP-IDF rollback is enabled. Stock firmware runs app_validity_check which
  looks for a "factory" partition. On ESPHome's partition table that partition
  doesn't exist, so stock should fail the check and never call
  esp_ota_mark_app_valid_cancel_rollback. If that holds, any reboot reverts
  to ESPHome. BUT this is based on string analysis of the binary, not
  decompiled code — if stock has an alternate path to mark_valid that doesn't
  check factory, the revert won't work and you need physical serial access.

Usage:
  python3 push_stock.py              # dry-run (validate everything, don't flash)
  python3 push_stock.py --go         # actually push the firmware
  python3 push_stock.py --revert     # power-cycle hint (stock reverts to ESPHome)
"""

import argparse
import hashlib
import struct
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
STOCK_FW = REPO / "firmware" / "riot_DFU_7_1_641.bin"
SECRETS = REPO / "secrets.yaml"
DEVICE_HOST = "nursery-hatch.local"
OTA_PORT = 3232


def validate_firmware(path):
    data = path.read_bytes()
    if len(data) < 32:
        return None, f"File too small: {len(data)} bytes"
    if data[0] != 0xE9:
        return None, f"Bad magic: 0x{data[0]:02x}"
    if data[23] == 1:
        img, sha = data[:-32], data[-32:]
        if hashlib.sha256(img).digest() != sha:
            return None, "SHA-256 mismatch"
    magic = struct.pack("<I", 0xABCD5432)
    idx = data.find(magic)
    info = {"size": len(data)}
    if idx >= 0:
        d = data[idx:]
        info["version"] = d[16:48].split(b"\0")[0].decode(errors="replace")
        info["project"] = d[48:80].split(b"\0")[0].decode(errors="replace")
    return info, None


def load_ota_password():
    try:
        import yaml
    except ImportError:
        print("ERROR: PyYAML not installed")
        sys.exit(1)
    if not SECRETS.exists():
        print(f"ERROR: {SECRETS} not found")
        sys.exit(1)
    with open(SECRETS) as f:
        secrets = yaml.safe_load(f) or {}
    pw = secrets.get("ota_password")
    if not pw:
        print("ERROR: ota_password not in secrets.yaml")
        sys.exit(1)
    return pw


def check_device_reachable(host):
    import socket
    try:
        addr = socket.getaddrinfo(host, OTA_PORT, socket.AF_INET)
        ip = addr[0][4][0]
        s = socket.create_connection((ip, OTA_PORT), timeout=5)
        s.close()
        return ip
    except (socket.error, OSError) as e:
        return None


async def do_push(host: str, firmware_path: str, ota_password: str):
    """Push firmware to the device via ESPHome OTA. Called by test scripts."""
    import asyncio
    info, err = validate_firmware(Path(firmware_path))
    if err:
        raise RuntimeError(f"Firmware validation failed: {err}")
    sys.path.insert(0, str(Path.home() / ".local/share/esphome-2026.7.4/lib/python3.12/site-packages"))
    from esphome.espota2 import run_ota

    ip = check_device_reachable(host)
    if not ip:
        raise RuntimeError(f"Cannot reach {host}:{OTA_PORT}")

    exit_code, error_msg = await asyncio.get_event_loop().run_in_executor(
        None,
        lambda: run_ota(
            remote_host=ip,
            remote_port=OTA_PORT,
            password=ota_password,
            filename=Path(firmware_path),
            ota_type=0,
        )
    )
    if exit_code != 0:
        raise RuntimeError(f"OTA push failed: exit={exit_code}, error={error_msg}")


def main():
    p = argparse.ArgumentParser(description="Push stock firmware via ESPHome OTA")
    p.add_argument("--go", action="store_true", help="Actually push (default is dry-run)")
    p.add_argument("--revert", action="store_true", help="Show revert instructions")
    p.add_argument("--host", default=DEVICE_HOST, help="Device hostname")
    args = p.parse_args()

    if args.revert:
        print("To attempt revert from stock to ESPHome:")
        print("  1. Unplug the Hatch for 5 seconds, plug back in")
        print("  2. IF stock didn't mark valid: bootloader reverts to ESPHome")
        print("  3. ESPHome comes up on WiFi within ~30s")
        print(f"  4. Check: ping {args.host}")
        print()
        print("  WARNING: If stock marked itself valid, power-cycle won't revert.")
        print("  WARNING: If you flashed ESPHome back via BLE OTA (step 3 of the")
        print("  test), the other OTA slot now has ESPHome, not the original backup.")
        return

    print("=" * 60)
    print("Stock firmware push via ESPHome OTA")
    print("=" * 60)

    # Validate firmware
    print(f"\nFirmware: {STOCK_FW}")
    if not STOCK_FW.exists():
        print("ERROR: Stock firmware not found")
        sys.exit(1)
    info, err = validate_firmware(STOCK_FW)
    if err:
        print(f"ERROR: {err}")
        sys.exit(1)
    print(f"  Size: {info['size']:,} bytes")
    print(f"  Project: {info.get('project', '?')}")
    print(f"  Version: {info.get('version', '?')}")
    print(f"  Valid ESP-IDF image: YES")

    # Check device
    print(f"\nDevice: {args.host}:{OTA_PORT}")
    ip = check_device_reachable(args.host)
    if ip:
        print(f"  Reachable: YES ({ip})")
    else:
        print(f"  Reachable: NO")
        if not args.go:
            print("  (device offline or OTA port closed — expected in dry-run)")
        else:
            print("ERROR: Cannot reach device")
            sys.exit(1)

    # Load password
    pw = load_ota_password()
    print(f"  OTA password: loaded")

    # Safety summary
    print(f"\n{'='*60}")
    print("SAFETY:")
    print("  - Rollback: ENABLED (CONFIG_APP_ROLLBACK_ENABLE=y)")
    print("  - EXPECTED: stock fails factory partition check -> never marks valid")
    print("  - If that holds: any reboot/power-cycle reverts to ESPHome")
    print("  - NOT GUARANTEED: based on string analysis, not decompiled code")
    print("  - If stock marks valid through another path: serial flash required")
    print("  - ESPHome stays in the other OTA slot (not erased)")
    print(f"{'='*60}")

    if not args.go:
        if ip:
            print("\nDRY RUN — firmware valid, device reachable, password loaded.")
        else:
            print("\nDRY RUN — firmware valid, password loaded. Device NOT reachable.")
        print("Run with --go to actually push the firmware.")
        return

    # Confirm
    print("\nThis will reboot the Hatch into stock firmware.")
    print("The night sound will stop. ESPHome will not be running.")
    confirm = input("Push stock firmware? [yes/NO] ").strip()
    if confirm.lower() != "yes":
        print("Aborted.")
        return

    # Push!
    print("\nPushing stock firmware...")
    try:
        sys.path.insert(0, str(Path.home() / ".local/share/esphome-2026.7.4/lib/python3.12/site-packages"))
        from esphome.espota2 import run_ota
        exit_code, error_msg = run_ota(
            remote_host=ip or args.host,
            remote_port=OTA_PORT,
            password=pw,
            filename=STOCK_FW,
            ota_type=0,
        )
        if exit_code == 0:
            print("\nOTA push complete! Device is rebooting into stock firmware.")
            print("\nNext steps:")
            print("  1. Wait 30s for stock firmware to boot")
            print("  2. Run: python3 ble_proxy.py scan --proxy <proxy_ip>")
            print("  3. If Hatch appears in BLE scan: test the BLE OTA path")
            print("  4. To revert: power-cycle (IF stock didn't mark valid)")
        else:
            print(f"\nOTA returned exit={exit_code}")
            print("WARNING: The device may have rebooted into stock even on a")
            print("non-zero exit. The OTA protocol writes firmware before acking.")
            print("Check if the device is reachable on ESPHome. If not, it may")
            print("be running stock.")
            sys.exit(1)
    except Exception as e:
        print(f"\nOTA error: {e}")
        print("WARNING: If the upload completed before the error, the device")
        print("may have rebooted into stock. Check ESPHome reachability.")
        sys.exit(1)


if __name__ == "__main__":
    main()
