#!/usr/bin/env python3
"""Quick test: push stock, connect via BLE, try to unlock the debug lock.

This is the critical experiment. If the debug lock can be cleared via the
BLE backup channel (pair 2), the full wireless first-flash path is viable.

Usage:
  python3 test_unlock.py --proxy 10.99.1.140 --hatch-host 10.99.1.4

Add --skip-stock-push if the device is already running stock firmware.
"""

import argparse
import asyncio
import json
import logging
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

REPO = Path(__file__).resolve().parent.parent.parent
log = logging.getLogger("test_unlock")


def _read_secret(key: str) -> str:
    secrets = REPO / "secrets.yaml"
    for line in secrets.read_text().splitlines():
        line = line.strip()
        if line.startswith(key + ":"):
            return line.split(":", 1)[1].strip().strip("'\"")
    raise KeyError(f"Secret {key!r} not found")


async def push_stock_and_wait(hatch_host: str):
    """Push stock firmware and wait for BLE to come up."""
    log.info("Pushing stock firmware via WiFi OTA...")
    ota_password = _read_secret("ota_password")

    from push_stock import do_push
    stock_fw = str(REPO / "firmware" / "riot_DFU_7_1_641.bin")
    await do_push(hatch_host, stock_fw, ota_password)

    log.info("Stock pushed. Waiting 30s for it to boot and start BLE...")
    await asyncio.sleep(30)


async def scan_for_hatch(proxy_host, proxy_port, noise_psk, timeout=120):
    from ble_proxy import ProxyHatchDevice
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        dev = ProxyHatchDevice(proxy_host, proxy_port, noise_psk=noise_psk)
        try:
            results = await dev.scan(timeout=10)
            if results:
                return results[0]
        except Exception as e:
            log.debug("Scan error: %s", e)
        finally:
            try:
                await dev._disconnect_proxy()
            except Exception:
                pass
        log.info("Scanning... (%ds)", int(time.monotonic() - (end - timeout)))
    return None


async def test_unlock(proxy_host, proxy_port, noise_psk, address, address_type):
    from ble_proxy import ProxyHatchDevice

    dev = ProxyHatchDevice(proxy_host, proxy_port, noise_psk=noise_psk)
    try:
        log.info("Connecting to %s...", address)
        await dev.connect(address, address_type=address_type)

        # Test pair 1
        log.info("\n--- Testing pair 1 (command channel) ---")
        resp = await dev.command("get_mac_address", timeout=5)
        pair1_works = False
        if resp:
            first = resp[0]
            if isinstance(first, dict):
                if first.get("result") == "E01":
                    log.info("Pair 1: LOCKED (E01)")
                elif first.get("payload"):
                    log.info("Pair 1: WORKS - MAC=%s", first["payload"])
                    pair1_works = True
                else:
                    log.info("Pair 1: unexpected response: %s", first)
        else:
            raw = dev._raw_buf.decode("utf-8", errors="replace")
            if "E01" in raw:
                log.info("Pair 1: LOCKED (raw E01)")
            else:
                log.info("Pair 1: no response (raw: %s)", raw[:100])

        if pair1_works:
            log.info("\nPair 1 already works! No unlock needed.")
            # Try a few more commands
            for cmd in ["get_firmware_version", "get_system_status", "is_connected_to_wifi"]:
                r = await dev.command(cmd, timeout=5)
                log.info("  %s: %s", cmd, r[0] if r else "(no response)")
            return True

        # Try unlocking via pair 2
        log.info("\n--- Testing pair 2 (backup channel) ---")
        if not dev._tx2_handle:
            log.error("No pair 2 TX characteristic found! Cannot try backup unlock.")
            return False

        ok = await dev.enable_backup_channel()
        if not ok:
            log.error("Failed to enable backup channel notifications")
            return False

        await asyncio.sleep(0.5)

        # Try unlock delta
        unlock_delta = {"current": {"debug": {"DEBUG_LOCK": 0, "ACTION": "unlock"}}}
        log.info("Sending unlock delta on pair 2: %s", json.dumps(unlock_delta))
        resp2 = await dev.send_backup_delta(unlock_delta, timeout=10)
        log.info("Pair 2 response: %s", resp2)

        await asyncio.sleep(2)

        # Retest pair 1
        log.info("\n--- Retesting pair 1 after unlock attempt ---")
        dev._raw_buf.clear()
        resp = await dev.command("get_mac_address", timeout=5)
        if resp:
            first = resp[0]
            if isinstance(first, dict):
                if first.get("result") == "E01":
                    log.info("Pair 1: STILL LOCKED (E01)")
                    log.info("\nThe unlock via backup channel did NOT work.")

                    # Try without the header (raw JSON, no 4-byte framing)
                    log.info("\n--- Trying raw JSON (no length header) on pair 2 ---")
                    raw_json = json.dumps(unlock_delta, separators=(",", ":")).encode()
                    chunk_size = max(dev._mtu - 3, 20)
                    use_response = bool(dev._tx2_props & 0x08)
                    dev._backup_responses.clear()
                    for i in range(0, len(raw_json), chunk_size):
                        chunk = raw_json[i:i + chunk_size]
                        await dev._api.bluetooth_gatt_write(
                            dev._address, dev._tx2_handle, chunk, response=use_response
                        )
                    await asyncio.sleep(5)
                    log.info("Raw response: %s", dev._backup_responses)

                    # Retest
                    dev._raw_buf.clear()
                    resp = await dev.command("get_mac_address", timeout=5)
                    if resp and isinstance(resp[0], dict) and resp[0].get("payload"):
                        log.info("Pair 1: UNLOCKED after raw JSON! MAC=%s", resp[0]["payload"])
                        return True
                    else:
                        raw = dev._raw_buf.decode("utf-8", errors="replace")
                        log.info("Pair 1 after raw: resp=%s raw=%s", resp, raw[:100])

                    # Try alternative delta formats
                    alternatives = [
                        {"current": {"debug": {"ACTION": "unlock"}}},
                        {"debug": {"DEBUG_LOCK": 0, "ACTION": "unlock"}},
                        {"state": {"desired": {"debug": {"DEBUG_LOCK": 0, "ACTION": "unlock"}}}},
                    ]
                    for alt in alternatives:
                        log.info("\nTrying alternative: %s", json.dumps(alt))
                        r = await dev.send_backup_delta(alt, timeout=5)
                        log.info("Response: %s", r)
                        await asyncio.sleep(2)
                        dev._raw_buf.clear()
                        resp = await dev.command("get_mac_address", timeout=5)
                        if resp and isinstance(resp[0], dict) and resp[0].get("payload"):
                            log.info("UNLOCKED with: %s", json.dumps(alt))
                            return True

                    log.info("\nAll unlock attempts failed.")
                    return False

                elif first.get("payload"):
                    log.info("Pair 1: UNLOCKED! MAC=%s", first["payload"])
                    log.info("\n*** DEBUG UNLOCK VIA BACKUP CHANNEL WORKS! ***")
                    return True
        else:
            raw = dev._raw_buf.decode("utf-8", errors="replace")
            if "E01" in raw:
                log.info("Still locked (raw E01)")
            else:
                log.info("No response after unlock (raw: %s)", raw[:100])

        return False

    finally:
        try:
            await dev.disconnect()
        except Exception:
            pass


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--proxy", default="10.99.1.140")
    parser.add_argument("--proxy-port", type=int, default=6053)
    parser.add_argument("--hatch-host", default="10.99.1.4")
    parser.add_argument("--hatch-address", default="34:94:54:4F:22:2A")
    parser.add_argument("--address-type", type=int, default=0)
    parser.add_argument("--skip-stock-push", action="store_true")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )

    proxy_psk = ""
    # Hello Kitty lamp (BLE proxy) uses plaintext — no PSK needed

    if not args.skip_stock_push:
        await push_stock_and_wait(args.hatch_host)

    log.info("Scanning for Hatch BLE advertisement...")
    adv = await scan_for_hatch(args.proxy, args.proxy_port, proxy_psk)
    if not adv:
        log.error("No Hatch found on BLE")
        sys.exit(1)

    address = adv["address"]
    addr_type = adv.get("address_type", args.address_type)
    log.info("Found: %s (%s)", adv.get("name", "?"), address)

    result = await test_unlock(args.proxy, args.proxy_port, proxy_psk, address, addr_type)

    if result:
        log.info("\n========================================")
        log.info("TEST RESULT: UNLOCK WORKS")
        log.info("========================================")
        log.info("The BLE first-flash path is viable!")
    else:
        log.info("\n========================================")
        log.info("TEST RESULT: UNLOCK FAILED")
        log.info("========================================")
        log.info("Rollback will restore ESPHome in ~7 minutes.")


if __name__ == "__main__":
    asyncio.run(main())
