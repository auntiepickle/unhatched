#!/usr/bin/env python3
"""End-to-end test: push stock → unlock via BLE → flash ESPHome via BLE OTA.

Proves the full wireless first-flash path on our household Hatch:

  1. Push stock firmware via WiFi OTA (the Hatch is running ESPHome)
  2. Wait for stock to boot and advertise on BLE
  3. Connect via BLE, unlock the debug lock via the backup channel (pair 2)
  4. Send WiFi credentials and trigger OTA download via pair 1 (command channel)
  5. Wait for the Hatch to come back as ESPHome

This is NOT what an alpha tester does (they start from stock). This is a
controlled test that simulates the BLE first-flash path by pushing stock
first, then flashing back to ESPHome over BLE — proving the entire chain.

Usage:
  python3 e2e_first_flash.py --proxy 10.99.1.140 --hatch-address 34:94:54:4F:22:2A \\
    --hatch-host 10.99.1.4 --fw-url https://example.com/firmware.ota.bin \\
    --wifi-ssid MyNetwork --wifi-password MyPassword

  Add --skip-stock-push to test only the BLE flash (device already on stock).
  Add --dry-run to run everything except the actual flashes.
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


async def ble_unlock_and_flash(proxy_host: str, proxy_port: int, noise_psk: str,
                                hatch_address: str, address_type: int,
                                wifi_ssid: str, wifi_password: str,
                                fw_url: str, dry_run: bool = False) -> bool:
    """Connect via BLE, unlock debug lock, set WiFi, trigger OTA."""
    from ble_proxy import ProxyHatchDevice

    dev = ProxyHatchDevice(proxy_host, proxy_port, noise_psk=noise_psk)
    try:
        # --- Connect ---
        log.info("=== Step 3: BLE connect to %s ===", hatch_address)
        await dev.connect(hatch_address, address_type=address_type)

        # --- Check pair 1 first (might already be unlocked on a stock device) ---
        log.info("Testing pair 1 (command channel)...")
        resp = await dev.command("get_mac_address", timeout=5)
        pair1_locked = False
        if resp:
            first = resp[0]
            if isinstance(first, dict) and first.get("result") == "E01":
                log.info("Pair 1 is locked (E01). Will unlock via backup channel.")
                pair1_locked = True
            elif isinstance(first, dict) and first.get("payload"):
                log.info("Pair 1 works! MAC: %s", first["payload"])
        else:
            raw_text = dev._raw_buf.decode("utf-8", errors="replace") if dev._raw_buf else ""
            if "E01" in raw_text:
                pair1_locked = True
                log.info("Pair 1 returned E01 (raw). Will unlock via backup channel.")
            else:
                log.warning("No response from pair 1")

        # --- Unlock via backup channel (pair 2) if needed ---
        if pair1_locked:
            log.info("=== Step 3b: Unlock debug lock via backup channel ===")
            if not dev._tx2_handle:
                log.error("No backup TX characteristic (pair 2) found!")
                return False

            await dev.enable_backup_channel()
            await asyncio.sleep(0.5)

            unlock_delta = {"current": {"debug": {"DEBUG_LOCK": 0, "ACTION": "unlock"}}}
            log.info("Sending unlock delta: %s", json.dumps(unlock_delta))

            if dry_run:
                log.info("[DRY RUN] Would send unlock delta")
            else:
                resp2 = await dev.send_backup_delta(unlock_delta, timeout=10)
                log.info("Backup channel response: %s", resp2)

                # Give the firmware time to process and write to NVS
                await asyncio.sleep(2)

                # Verify unlock worked by retrying pair 1
                log.info("Retesting pair 1 after unlock...")
                dev._raw_buf.clear()
                resp = await dev.command("get_mac_address", timeout=5)
                if resp:
                    first = resp[0]
                    if isinstance(first, dict) and first.get("result") == "E01":
                        log.error("STILL LOCKED after unlock attempt. E01 persists.")
                        log.info("The debug unlock via backup channel did not clear the lock.")
                        log.info("This means the BLE first-flash path needs a different approach.")
                        return False
                    elif isinstance(first, dict) and first.get("payload"):
                        log.info("UNLOCKED! MAC: %s", first["payload"])
                    else:
                        log.warning("Unexpected response: %s", first)
                else:
                    raw_text = dev._raw_buf.decode("utf-8", errors="replace") if dev._raw_buf else ""
                    if "E01" in raw_text:
                        log.error("STILL LOCKED (raw E01). Unlock via backup channel failed.")
                        return False
                    else:
                        log.warning("No response from pair 1 after unlock (raw: %s)", raw_text[:100])

        # --- Set WiFi ---
        log.info("=== Step 4: Set WiFi credentials ===")
        if dry_run:
            log.info("[DRY RUN] Would set WiFi: %s", wifi_ssid)
        else:
            log.info("Setting SSID: %s", wifi_ssid)
            r1 = await dev.command("set_ssid", {"ssid": wifi_ssid}, timeout=5)
            log.info("set_ssid response: %s", r1)

            log.info("Setting WiFi password...")
            r2 = await dev.command("set_wifi_password", {"password": wifi_password}, timeout=5)
            log.info("set_wifi_password response: %s", r2)

            # Wait for WiFi connection
            log.info("Waiting for WiFi connection...")
            connected = False
            for attempt in range(30):
                await asyncio.sleep(2)
                r3 = await dev.command("is_connected_to_wifi", timeout=5)
                if r3:
                    p = r3[0].get("payload", r3[0]) if isinstance(r3[0], dict) else {}
                    is_conn = p.get("is_connected") if isinstance(p, dict) else False
                    if is_conn:
                        log.info("WiFi connected!")
                        connected = True
                        break
                    log.info("Attempt %d: not connected yet", attempt + 1)
                else:
                    log.info("Attempt %d: no response", attempt + 1)
            if not connected:
                log.error("WiFi connection failed after 60 seconds")
                return False

        # --- Trigger OTA ---
        log.info("=== Step 5: Trigger OTA from %s ===", fw_url)
        if dry_run:
            log.info("[DRY RUN] Would trigger OTA")
        else:
            r4 = await dev.command("ota_update_primary_from_url", {"url": fw_url}, timeout=10)
            log.info("OTA response: %s", r4)
            log.info("OTA started. The device will download the firmware and reboot.")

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
    parser.add_argument("--wifi-ssid", required=True)
    parser.add_argument("--wifi-password", required=True)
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
