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


# Candidate unlock deltas, strongest first. The backup channel runs the delta
# through process_BLE_shadow_delta, which reaches the `debug` object handler
# only under the right wrapper. Stock rodata shows two real delta shapes:
#   {"state":{"owned":false}}            (set_owned_false manual delta)
#   {"state":{"desired":{"LWTP":true}}}  (desired-state form)
# The debug handler keys on ACTION:"unlock"; DEBUG_LOCK is the NVS key name, so
# we try with and without a DEBUG_LOCK field in case an extra token aborts parse.
# Round 1 used {"current":{...}} which matches no known wrapper -> never reached
# the handler. These candidates fix that.
UNLOCK_CANDIDATES = [
    {"state": {"debug": {"ACTION": "unlock"}}},
    {"state": {"desired": {"debug": {"ACTION": "unlock"}}}},
    {"desired": {"debug": {"ACTION": "unlock"}}},
    {"debug": {"ACTION": "unlock"}},
    {"state": {"debug": {"DEBUG_LOCK": 0, "ACTION": "unlock"}}},
    {"state": {"desired": {"debug": {"DEBUG_LOCK": 0, "ACTION": "unlock"}}}},
]


async def check_pair1(dev) -> str:
    """Probe the command channel. Returns 'works', 'locked', or 'unknown'."""
    dev._raw_buf.clear()
    resp = await dev.command("get_mac_address", timeout=5)
    if resp and isinstance(resp[0], dict):
        first = resp[0]
        if first.get("result") == "E01":
            return "locked"
        if first.get("payload"):
            log.info("  pair 1 MAC=%s", first["payload"])
            return "works"
    raw = dev._raw_buf.decode("utf-8", errors="replace")
    if "E01" in raw:
        return "locked"
    if raw.strip():
        log.info("  pair 1 raw: %s", raw[:120])
    return "unknown"


async def test_unlock(proxy_host, proxy_port, noise_psk, address, address_type):
    from ble_proxy import ProxyHatchDevice

    dev = ProxyHatchDevice(proxy_host, proxy_port, noise_psk=noise_psk)
    try:
        log.info("Connecting to %s...", address)
        await dev.connect(address, address_type=address_type)

        log.info("\n--- Pair 1 (command channel) baseline ---")
        state = await check_pair1(dev)
        log.info("Pair 1: %s", state.upper())

        if state == "works":
            log.info("Pair 1 already unlocked. No unlock needed.")
            for cmd in ["get_system_status", "is_connected_to_wifi"]:
                r = await dev.command(cmd, timeout=5)
                log.info("  %s: %s", cmd, r[0] if r else "(no response)")
            return True

        log.info("\n--- Pair 2 (backup channel) unlock ---")
        if not dev._tx2_handle:
            log.error("No pair 2 TX characteristic found; cannot try backup unlock.")
            return False
        if not await dev.enable_backup_channel():
            log.error("Failed to enable backup channel notifications.")
            return False
        await asyncio.sleep(0.5)

        for delta in UNLOCK_CANDIDATES:
            payload = json.dumps(delta)
            log.info("\nTrying delta: %s", payload)
            resp2 = await dev.send_backup_delta(delta, timeout=8)
            log.info("  pair 2 echo/response: %s", resp2)
            await asyncio.sleep(2)

            state = await check_pair1(dev)
            if state == "works":
                log.info("\n*** UNLOCKED immediately with: %s ***", payload)
                log.info("(pair-1 lock check reads live state, no reboot needed)")
                return True
            log.info("  pair 1 still %s after this delta", state.upper())

        log.info("\nNo candidate unlocked pair 1 in-session.")
        log.info("If the NVS write landed but the pair-1 check reads a boot-time")
        log.info("cache, the unlock would only take effect after a reboot. Next")
        log.info("round-trip (power cycle -> rollback -> push stock) will show")
        log.info("whether DEBUG_LOCK=0 persisted in NVS.")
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
