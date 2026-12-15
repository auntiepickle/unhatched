#!/usr/bin/env python3
"""Wireless de-cloud, end to end: unlock a CONNECTED stock unit, then OTA our firmware.

The real path (connected unit — set up and online with its Hatch account, so its
cloud shadow is live):

  3. Connect via BLE, clear the debug lock with an unlock delta on the backup
     channel (pair 2). This only works against a LIVE shadow — offline it returns
     SHADOW_DISCONNECTED and does nothing.
  4. (WiFi is already up on a connected unit — provision only if it isn't.)
  5. Trigger ota_update_primary_from_url with OUR firmware URL → the unit downloads
     our image into the inactive OTA slot and reboots into it.

Steps 1-2 (push stock first) are only for the controlled round-trip test and
require --... see --skip-stock-push to run just steps 3-5 against a unit already
on stock. To stand a de-clouded unit back up as connected stock first, use the
NVS writer (nvs-restore.yaml) then push_stock.py.

Usage (connected-unit de-cloud; the normal case):
  python3 e2e_first_flash.py --skip-stock-push --proxy 10.99.1.140 \\
    --hatch-address 34:94:54:4F:22:2A --hatch-host 10.99.1.4 \\
    --fw-url https://auntiepickle.github.io/unhatched/firmware.ota.bin

  --wifi-ssid/--wifi-password are only needed if the unit isn't already on WiFi.
  Add --dry-run to walk the flow without sending the unlock/OTA.
"""

import argparse
import asyncio
import json
import logging
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent

log = logging.getLogger("e2e")


async def wait_for_esphome(host: str, timeout: float = 300) -> bool:
    """Wait for ESPHome API to come online."""
    from aioesphomeapi import APIClient
    end = time.monotonic() + timeout
    attempt = 0
    while time.monotonic() < end:
        attempt += 1
        try:
            noise_psk = _read_secret("api_encryption_key")
            api = APIClient(host, 6053, "", noise_psk=noise_psk)
            await asyncio.wait_for(api.connect(login=True), timeout=15)
            info = await api.device_info()
            log.info("ESPHome is up: %s v%s", info.name, info.esphome_version)
            await api.disconnect()
            return True
        except Exception as e:
            if attempt % 5 == 1:
                log.info("Waiting for ESPHome (%d s)... %s", int(time.monotonic() - (end - timeout)), type(e).__name__)
            await asyncio.sleep(5)
    return False


def _read_secret(key: str) -> str:
    secrets = REPO / "secrets.yaml"
    for line in secrets.read_text().splitlines():
        line = line.strip()
        if line.startswith(key + ":"):
            return line.split(":", 1)[1].strip().strip("'\"")
    raise KeyError(f"Secret {key!r} not found in {secrets}")


async def push_stock(hatch_host: str, dry_run: bool = False):
    """Push stock firmware to the Hatch via WiFi OTA."""
    log.info("=== Step 1: Push stock firmware via WiFi OTA ===")

    stock_fw = REPO / "firmware" / "riot_DFU_7_1_641.bin"
    if not stock_fw.exists():
        raise FileNotFoundError(f"Stock firmware not found: {stock_fw}")
    log.info("Stock firmware: %s (%d bytes)", stock_fw.name, stock_fw.stat().st_size)

    if dry_run:
        log.info("[DRY RUN] Would push stock firmware to %s", hatch_host)
        return

    ota_password = _read_secret("ota_password")
    from push_stock import do_push
    await do_push(hatch_host, str(stock_fw), ota_password)
    log.info("Stock firmware pushed. Device will reboot into stock.")


async def wait_for_ble_advert(proxy_host: str, proxy_port: int, noise_psk: str,
                               timeout: float = 300) -> dict | None:
    """Wait for the Hatch to appear as a BLE advertisement (stock firmware)."""
    log.info("=== Step 2: Waiting for stock BLE advertisement ===")
    from ble_proxy import ProxyHatchDevice

    end = time.monotonic() + timeout
    while time.monotonic() < end:
        dev = ProxyHatchDevice(proxy_host, proxy_port, noise_psk=noise_psk)
        try:
            results = await dev.scan(timeout=10)
            if results:
                d = results[0]
                log.info("Found: %s (%s) rssi=%s", d.get("name", "?"), d["address"], d.get("rssi"))
                return d
        except Exception as e:
            log.debug("Scan failed: %s", e)
        finally:
            try:
                await dev._disconnect_proxy()
            except Exception:
                pass
        elapsed = time.monotonic() - (end - timeout)
        log.info("No Hatch BLE yet (%d s)...", int(elapsed))
        await asyncio.sleep(5)
    return None


# Unlock deltas, strongest wrapper first. On a CONNECTED unit (live cloud shadow)
# these are applied and clear the debug lock; offline they return
# SHADOW_DISCONNECTED and do nothing. Mirrors test_unlock.py.
UNLOCK_CANDIDATES = [
    {"state": {"debug": {"ACTION": "unlock"}}},
    {"state": {"desired": {"debug": {"ACTION": "unlock"}}}},
    {"desired": {"debug": {"ACTION": "unlock"}}},
    {"debug": {"ACTION": "unlock"}},
    {"state": {"debug": {"DEBUG_LOCK": 0, "ACTION": "unlock"}}},
    {"state": {"desired": {"debug": {"DEBUG_LOCK": 0, "ACTION": "unlock"}}}},
]


async def _probe_pair1(dev) -> str:
    """Probe the command channel. Returns 'works', 'locked', or 'unknown'."""
    dev._raw_buf.clear()
    resp = await dev.command("get_mac_address", timeout=5)
    if resp and isinstance(resp[0], dict):
        if resp[0].get("result") == "E01":
            return "locked"
        if resp[0].get("payload"):
            return "works"
    raw = dev._raw_buf.decode("utf-8", errors="replace") if dev._raw_buf else ""
    if "E01" in raw:
        return "locked"
    return "unknown"


async def ble_unlock_and_flash(proxy_host: str, proxy_port: int, noise_psk: str,
                                hatch_address: str, address_type: int,
                                wifi_ssid: str, wifi_password: str,
                                fw_url: str, dry_run: bool = False) -> bool:
    """Connected-unit de-cloud: unlock via the live shadow (pair 2), then OTA our firmware."""
    from ble_proxy import ProxyHatchDevice

    dev = ProxyHatchDevice(proxy_host, proxy_port, noise_psk=noise_psk)
    try:
        log.info("=== BLE connect to %s ===", hatch_address)
        await dev.connect(hatch_address, address_type=address_type)

        state = await _probe_pair1(dev)
        log.info("Pair 1 (command channel): %s", state.upper())

        # --- Unlock via the backup channel if locked ---
        if state == "locked":
            log.info("=== Unlock via backup channel (requires a LIVE cloud shadow) ===")
            if not dev._tx2_handle:
                log.error("No backup TX characteristic (pair 2) found.")
                return False
            await dev.enable_backup_channel()
            await asyncio.sleep(0.5)

            unlocked = False
            saw_disconnected = False
            for delta in UNLOCK_CANDIDATES:
                log.info("Unlock delta: %s", json.dumps(delta))
                if dry_run:
                    log.info("[DRY RUN] would send")
                    continue
                r = await dev.send_backup_delta(delta, timeout=8)
                log.info("  backup response: %s", str(r)[:120])
                if r and "SHADOW_DISCONNECTED" in r:
                    saw_disconnected = True
                await asyncio.sleep(2)
                if await _probe_pair1(dev) == "works":
                    log.info("  *** UNLOCKED ***")
                    unlocked = True
                    break

            if not unlocked and not dry_run:
                log.error("Unlock FAILED — pair 1 still locked after every candidate.")
                if saw_disconnected:
                    log.error("Saw SHADOW_DISCONNECTED: the unit's cloud shadow is not live.")
                    log.error("It must be set up and online (cloud-connected) — restore NVS + push")
                    log.error("stock so it joins WiFi and its shadow comes up, then retry.")
                return False
        elif state == "unknown":
            log.warning("Pair 1 gave no clear response; proceeding cautiously.")

        # --- WiFi: a connected unit is already online; only provision if it isn't ---
        if not dry_run:
            r = await dev.command("is_connected_to_wifi", timeout=5)
            already = bool(r and isinstance(r[0], dict)
                           and isinstance(r[0].get("payload"), dict)
                           and r[0]["payload"].get("is_connected"))
            if already:
                log.info("Unit is already on WiFi — skipping provisioning.")
            elif wifi_ssid:
                log.info("=== Provisioning WiFi: %s ===", wifi_ssid)
                await dev.command("set_ssid", {"ssid": wifi_ssid}, timeout=5)
                await dev.command("set_wifi_password", {"password": wifi_password or ""}, timeout=5)
                connected = False
                for i in range(30):
                    await asyncio.sleep(2)
                    r = await dev.command("is_connected_to_wifi", timeout=5)
                    if (r and isinstance(r[0], dict)
                            and isinstance(r[0].get("payload"), dict)
                            and r[0]["payload"].get("is_connected")):
                        connected = True
                        break
                if not connected:
                    log.error("WiFi did not connect; cannot OTA.")
                    return False
                log.info("WiFi connected.")
            else:
                log.error("Unit is not on WiFi and no --wifi-ssid given; cannot OTA.")
                return False

        # --- OTA our firmware into the inactive slot ---
        log.info("=== OTA our firmware from %s ===", fw_url)
        if dry_run:
            log.info("[DRY RUN] would send ota_update_primary_from_url {url: %s}", fw_url)
        else:
            r4 = await dev.command("ota_update_primary_from_url", {"url": fw_url}, timeout=10)
            log.info("OTA response: %s", str(r4)[:160])
            if r4 and isinstance(r4[0], dict) and r4[0].get("result") == "E01":
                log.error("OTA command returned E01 — still locked.")
                return False
            log.info("OTA triggered. The unit downloads our firmware to the inactive slot and reboots.")

        return True

    except Exception as e:
        log.error("BLE operation failed: %s", e, exc_info=True)
        return False
    finally:
        try:
            await dev.disconnect()
        except Exception:
            pass


async def main():
    parser = argparse.ArgumentParser(description="End-to-end BLE first-flash test")
    parser.add_argument("--proxy", required=True, help="BLE proxy host (ESPHome bluetooth_proxy)")
    parser.add_argument("--proxy-port", type=int, default=6053)
    parser.add_argument("--proxy-psk", default="", help="Proxy noise PSK (reads from secrets.yaml if empty)")
    parser.add_argument("--hatch-host", required=True, help="Hatch IP (for ESPHome API / WiFi OTA)")
    parser.add_argument("--hatch-address", required=True, help="Hatch BLE MAC address")
    parser.add_argument("--address-type", type=int, default=0)
    parser.add_argument("--wifi-ssid", default=None, help="Only needed if the unit isn't already on WiFi")
    parser.add_argument("--wifi-password", default=None)
    parser.add_argument("--fw-url", required=True, help="HTTPS URL for the ESPHome firmware .ota.bin")
    parser.add_argument("--skip-stock-push", action="store_true", help="Skip pushing stock (device already on stock)")
    parser.add_argument("--dry-run", action="store_true", help="Validate everything but don't flash")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(name)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )

    proxy_psk = args.proxy_psk
    if not proxy_psk:
        for key_name in ("proxy_noise_psk", "api_encryption_key"):
            try:
                proxy_psk = _read_secret(key_name)
                break
            except KeyError:
                pass

    # Step 1: Push stock (unless skipped)
    if not args.skip_stock_push:
        log.info("Verifying ESPHome is currently running...")
        alive = await wait_for_esphome(args.hatch_host, timeout=30)
        if not alive:
            log.error("Cannot reach ESPHome on %s. Is the Hatch running ESPHome?", args.hatch_host)
            sys.exit(1)

        await push_stock(args.hatch_host, dry_run=args.dry_run)
        if not args.dry_run:
            log.info("Waiting 30s for stock to boot...")
            await asyncio.sleep(30)

    # Step 2: Wait for BLE advertisement
    adv = await wait_for_ble_advert(args.proxy, args.proxy_port, proxy_psk, timeout=120)
    if not adv:
        log.error("No Hatch BLE advertisement found. Is the device on stock firmware?")
        if not args.skip_stock_push:
            log.info("The stock firmware may have already rolled back to ESPHome.")
            log.info("Check if ESPHome is running: python3 scripts/hatch-status.py")
        sys.exit(1)

    hatch_address = adv["address"]
    address_type = adv.get("address_type", args.address_type)
    log.info("Using BLE address: %s (type %d)", hatch_address, address_type)

    # Steps 3-5: BLE unlock + WiFi + OTA
    ok = await ble_unlock_and_flash(
        args.proxy, args.proxy_port, proxy_psk,
        hatch_address, address_type,
        args.wifi_ssid, args.wifi_password,
        args.fw_url, dry_run=args.dry_run,
    )

    if not ok:
        log.error("BLE flash FAILED.")
        log.info("The stock firmware's WiFi-disconnect watchdog will reboot in ~7 min,")
        log.info("and ESP-IDF rollback will restore ESPHome.")
        sys.exit(1)

    if args.dry_run:
        log.info("[DRY RUN] Would wait for ESPHome to come back")
        log.info("E2E test dry-run COMPLETE.")
        return

    # Step 6: Wait for ESPHome to boot
    log.info("=== Step 6: Waiting for ESPHome to boot ===")
    log.info("The device is downloading firmware. This takes 1-3 minutes.")
    await asyncio.sleep(60)

    alive = await wait_for_esphome(args.hatch_host, timeout=240)
    if alive:
        log.info("=" * 60)
        log.info("E2E FIRST-FLASH TEST: PASS")
        log.info("=" * 60)
        log.info("The full wireless BLE first-flash path works end-to-end.")
    else:
        log.error("ESPHome did not come back within 5 minutes.")
        log.error("Check the device — it may still be downloading or waiting for rollback.")
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
