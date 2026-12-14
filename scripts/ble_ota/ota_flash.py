#!/usr/bin/env python3
"""Wireless OTA first-flash for Hatch Rest 2nd Gen.

Triggers the stock firmware's built-in OTA mechanism via BLE to install
custom firmware from an HTTPS URL the device can reach.

The stock firmware:
  - Accepts BLE commands without authentication (proximity = access)
  - Downloads OTA images over HTTPS using the full Mozilla CA bundle
  - Validates the image: ESP-IDF magic (0xE9), check byte, appended SHA-256

Requirements:
  - bleak (BLE library)
  - The target device within BLE range
  - The device connected to WiFi (or WiFi credentials to set)
  - Firmware served at an HTTPS URL with a publicly-trusted certificate
"""

import argparse
import asyncio
import json
import logging
import sys

from hatch_ble import HatchBLE, scan_devices

log = logging.getLogger(__name__)


async def wait_for_response(hatch: HatchBLE, rid: int, timeout: float = 30.0) -> list:
    """Wait for all response packets for a given request ID."""
    deadline = asyncio.get_event_loop().time() + timeout
    while asyncio.get_event_loop().time() < deadline:
        resps = hatch._responses.get(rid, [])
        if resps and not resps[-1].get("moreResponses", False):
            return resps
        await asyncio.sleep(0.2)
    return hatch._responses.get(rid, [])


async def ota_flash(address: str, firmware_url: str, *,
                    ssid: str = None, password: str = None,
                    skip_wifi: bool = False, skip_confirm: bool = False):
    """Full OTA flash workflow."""
    hatch = HatchBLE()

    try:
        print(f"Connecting to {address}...")
        await hatch.connect(address)

        # Get device info
        print("\nQuerying device status...")
        resp = await hatch.send_command("get_mac_address")
        if resp:
            print(f"  MAC: {json.dumps(resp[0].get('payload', resp[0]))}")

        resp = await hatch.send_command("get_system_status")
        if resp:
            print(f"  Status: {json.dumps(resp[0].get('payload', resp[0]))}")

        # Check WiFi
        if not skip_wifi:
            resp = await hatch.send_command("is_connected_to_wifi")
            wifi_ok = False
            if resp:
                payload = resp[0].get("payload", resp[0])
                print(f"  WiFi: {json.dumps(payload)}")
                result = payload.get("result", "")
                wifi_ok = result == "true" or result is True
            else:
                print("  WiFi: (no response)")

            if not wifi_ok:
                if ssid and password:
                    print(f"\nConfiguring WiFi: {ssid}")
                    await hatch.send_command("set_ssid", {"ssid": ssid})
                    await asyncio.sleep(0.5)
                    await hatch.send_command("set_wifi_password", {"password": password})
                    await asyncio.sleep(0.5)

                    print("Waiting for WiFi connection...")
                    for attempt in range(30):
                        await asyncio.sleep(2)
                        resp = await hatch.send_command("is_connected_to_wifi")
                        if resp:
                            payload = resp[0].get("payload", resp[0])
                            result = payload.get("result", "")
                            if result == "true" or result is True:
                                print("  WiFi connected!")
                                wifi_ok = True
                                break
                            print(f"  Attempt {attempt+1}: {result}")

                    if not wifi_ok:
                        print("ERROR: WiFi connection failed. Cannot proceed with OTA.")
                        return False
                else:
                    print("\nERROR: Device not on WiFi and no credentials provided.")
                    print("Use --ssid and --password to configure WiFi.")
                    return False

        # Confirm OTA
        print(f"\n{'='*60}")
        print(f"Ready to flash firmware from:")
        print(f"  {firmware_url}")
        print(f"\nThis will REPLACE the stock firmware with custom firmware.")
        print(f"The device will reboot and run the new firmware.")
        print(f"{'='*60}")

        if not skip_confirm:
            answer = input("\nProceed? [y/N] ")
            if answer.lower() != "y":
                print("Aborted.")
                return False

        # Trigger OTA
        print("\nSending OTA command...")
        resp = await hatch.send_command(
            "ota_update_primary_from_url",
            {"url": firmware_url},
            timeout=10.0,
        )

        if resp:
            for r in resp:
                payload = r.get("payload", r)
                print(f"  Device response: {json.dumps(payload)}")
        else:
            print("  (no immediate response — device may be downloading)")

        print("\nOTA triggered. The device will:")
        print("  1. Download the firmware from the URL")
        print("  2. Validate the image (magic byte + SHA-256)")
        print("  3. Write to the inactive OTA partition")
        print("  4. Reboot into the new firmware")
        print("\nThis typically takes 30-120 seconds.")
        print("The device LED may change during the update.")
        print("Do NOT unplug the device during this process.")

        # Stay connected briefly to catch any status updates
        print("\nMonitoring for 30 seconds...")
        for i in range(30):
            await asyncio.sleep(1)
            # Check for any new notifications
            if i % 10 == 9:
                print(f"  ... {i+1}s elapsed")

        return True

    finally:
        await hatch.disconnect()


def main():
    parser = argparse.ArgumentParser(
        description="Wireless OTA first-flash for Hatch Rest 2nd Gen",
    )
    sub = parser.add_subparsers(dest="action")

    # Scan
    scan_p = sub.add_parser("scan", help="Scan for Hatch devices")
    scan_p.add_argument("--timeout", type=float, default=10.0)

    # Probe
    probe_p = sub.add_parser("probe", help="Connect and query device status")
    probe_p.add_argument("address", help="BLE address of the device")

    # Flash
    flash_p = sub.add_parser("flash", help="Trigger OTA firmware update")
    flash_p.add_argument("address", help="BLE address of the device")
    flash_p.add_argument("url", help="HTTPS URL of the firmware .ota.bin")
    flash_p.add_argument("--ssid", help="WiFi SSID (if device not already connected)")
    flash_p.add_argument("--password", help="WiFi password")
    flash_p.add_argument("--skip-wifi", action="store_true",
                         help="Skip WiFi check (device already connected)")
    flash_p.add_argument("--skip-confirm", action="store_true",
                         help="Skip confirmation prompt")

    # Reset ownership
    reset_p = sub.add_parser("reset-owner", help="Reset device ownership to unowned")
    reset_p.add_argument("address", help="BLE address of the device")

    parser.add_argument("-v", "--verbose", action="store_true")

    args = parser.parse_args()

    level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(level=level, format="%(levelname)s: %(message)s")

    if args.action == "scan":
        asyncio.run(scan_devices(args.timeout))
    elif args.action == "probe":
        from hatch_ble import probe_device
        asyncio.run(probe_device(args.address))
    elif args.action == "flash":
        ok = asyncio.run(ota_flash(
            args.address, args.url,
            ssid=args.ssid, password=args.password,
            skip_wifi=args.skip_wifi,
            skip_confirm=args.skip_confirm,
        ))
        sys.exit(0 if ok else 1)
    elif args.action == "reset-owner":
        async def _reset(addr):
            hatch = HatchBLE()
            try:
                await hatch.connect(addr)
                print("Sending set_owned_false...")
                resp = await hatch.send_command("set_owned_false")
                if resp:
                    for r in resp:
                        print(f"  Response: {json.dumps(r.get('payload', r))}")
                else:
                    print("  (no response)")
            finally:
                await hatch.disconnect()
        asyncio.run(_reset(args.address))
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
