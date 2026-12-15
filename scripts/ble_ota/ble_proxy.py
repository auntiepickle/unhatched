#!/usr/bin/env python3
"""BLE operations through an ESPHome bluetooth_proxy.

Routes all BLE traffic through an ESPHome device running bluetooth_proxy,
using aioesphomeapi. This lets a machine with no Bluetooth adapter (like
precious) drive BLE connections to the Hatch through a nearby ESP32.

Requirements:
  - aioesphomeapi (pip install aioesphomeapi)
  - An ESPHome device with bluetooth_proxy: active: true

Usage:
  python3 ble_proxy.py scan --proxy 192.168.1.140
  python3 ble_proxy.py probe --proxy 192.168.1.140 --address AA:BB:CC:DD:EE:FF
  python3 ble_proxy.py flash --proxy 192.168.1.140 --address AA:BB:CC:DD:EE:FF --url http://host/fw.bin
  python3 ble_proxy.py reboot --proxy 192.168.1.140 --address AA:BB:CC:DD:EE:FF
"""

import argparse
import asyncio
import json
import logging
import sys
import time

log = logging.getLogger("ble_proxy")

SERVICE_UUID = "02340000-5efd-47eb-9c1a-de53f7a2b232"
MANUFACTURER_ID = 1076

PROP_WRITE = 0x08
PROP_WRITE_NO_RESPONSE = 0x04
PROP_NOTIFY = 0x10
PROP_INDICATE = 0x20

CCCD_UUID = "00002902"


def mac_to_int(mac: str) -> int:
    return int(mac.replace(":", ""), 16)


def int_to_mac(addr: int) -> str:
    return ":".join(f"{(addr >> (8 * i)) & 0xFF:02X}" for i in range(5, -1, -1))


class ProxyHatchDevice:
    """BLE connection to a Hatch through an ESPHome bluetooth_proxy."""

    def __init__(self, proxy_host: str, proxy_port: int = 6053,
                 proxy_password: str = "", noise_psk: str = ""):
        self._proxy_host = proxy_host
        self._proxy_port = proxy_port
        self._proxy_password = proxy_password
        self._noise_psk = noise_psk
        self._api = None
        self._device_info = None
        self._address = 0
        self._address_type = None
        self._tx_handle = None
        self._tx_props = 0
        self._rx_handle = None
        self._rx_props = 0
        self._rx_cccd_handle = None
        self._tx2_handle = None
        self._tx2_props = 0
        self._rx2_handle = None
        self._rx2_props = 0
        self._rx2_cccd_handle = None
        self._rid = 0
        self._responses: dict[int, list[dict]] = {}
        self._raw_buf = bytearray()
        self._raw_buf2 = bytearray()
        self._backup_responses: list[str] = []
        self._unsub_connection = None
        self._unsub_notify = None
        self._unsub_notify2 = None
        self._unsub_adverts = None
        self._connected = False
        self._mtu = 23

    async def _connect_proxy(self):
        from aioesphomeapi import APIClient
        self._api = APIClient(
            self._proxy_host, self._proxy_port, self._proxy_password,
            noise_psk=self._noise_psk or None,
        )
        await self._api.connect(login=True)
        self._device_info = await self._api.device_info()
        log.info("Proxy: %s (ESPHome %s)",
                 self._device_info.friendly_name or self._device_info.name,
                 self._device_info.esphome_version)

    async def _disconnect_proxy(self):
        if self._api:
            await self._api.disconnect()
            self._api = None

    @staticmethod
    def _parse_ad_structures(data: bytes) -> dict:
        """Parse BLE AD structures from raw advertisement data."""
        name = ""
        mfr_data = {}
        svc_uuids = []
        i = 0
        while i < len(data):
            if i + 1 >= len(data):
                break
            length = data[i]
            if length == 0:
                i += 1
                continue
            if i + length >= len(data):
                break
            ad_type = data[i + 1]
            ad_data = data[i + 2:i + 1 + length]

            if ad_type == 0x09:
                name = ad_data.decode("utf-8", errors="replace")
            elif ad_type == 0x08 and not name:
                name = ad_data.decode("utf-8", errors="replace")
            elif ad_type == 0xFF and len(ad_data) >= 2:
                company_id = int.from_bytes(ad_data[:2], "little")
                mfr_data[company_id] = bytes(ad_data[2:])
            elif ad_type in (0x02, 0x03) and len(ad_data) >= 2:
                for j in range(0, len(ad_data) - 1, 2):
                    uuid = f"0000{ad_data[j+1]:02x}{ad_data[j]:02x}-0000-1000-8000-00805f9b34fb"
                    svc_uuids.append(uuid)
            elif ad_type in (0x06, 0x07) and len(ad_data) >= 16:
                for j in range(0, len(ad_data) - 15, 16):
                    b = ad_data[j:j+16]
                    uuid = (f"{b[15]:02x}{b[14]:02x}{b[13]:02x}{b[12]:02x}-"
                            f"{b[11]:02x}{b[10]:02x}-{b[9]:02x}{b[8]:02x}-"
                            f"{b[7]:02x}{b[6]:02x}-"
                            f"{b[5]:02x}{b[4]:02x}{b[3]:02x}{b[2]:02x}{b[1]:02x}{b[0]:02x}")
                    svc_uuids.append(uuid)
            i += 1 + length

        return {"name": name, "manufacturer_data": mfr_data, "service_uuids": svc_uuids}

    def _parse_raw_adverts(self, raw_response):
        """Parse raw advertisement response into individual adverts."""
        results = []
        for adv in raw_response.advertisements:
            ad = self._parse_ad_structures(bytes(adv.data)) if adv.data else {
                "name": "", "manufacturer_data": {}, "service_uuids": []
            }
            results.append({
                "address_int": adv.address,
                "address": int_to_mac(adv.address),
                "address_type": adv.address_type,
                "name": ad["name"],
                "rssi": adv.rssi,
                "manufacturer_data": ad["manufacturer_data"],
                "service_uuids": ad["service_uuids"],
            })
        return results

    async def scan(self, timeout: float = 15.0) -> list[dict]:
        await self._connect_proxy()
        try:
            hatch_devices: dict[int, dict] = {}

            def on_raw_adverts(raw_response):
                for adv in self._parse_raw_adverts(raw_response):
                    hit = False
                    name_lower = adv["name"].lower() if adv["name"] else ""
                    if "hatch" in name_lower or name_lower.startswith("riot"):
                        hit = True
                    if MANUFACTURER_ID in adv["manufacturer_data"]:
                        hit = True
                    for uuid in adv["service_uuids"]:
                        if "0234" in uuid.lower():
                            hit = True
                    if hit:
                        hatch_devices[adv["address_int"]] = adv

            unsub = self._api.subscribe_bluetooth_le_raw_advertisements(on_raw_adverts)
            try:
                await asyncio.sleep(timeout)
            finally:
                unsub()

            results = []
            for info in hatch_devices.values():
                info["manufacturer_data"] = {k: v.hex() for k, v in info["manufacturer_data"].items()}
                results.append(info)
            return results
        finally:
            await self._disconnect_proxy()

    async def scan_all(self, timeout: float = 15.0) -> list[dict]:
        """Scan all BLE devices (not just Hatch)."""
        await self._connect_proxy()
        try:
            all_devices: dict[int, dict] = {}

            def on_raw_adverts(raw_response):
                for adv in self._parse_raw_adverts(raw_response):
                    all_devices[adv["address_int"]] = adv

            unsub = self._api.subscribe_bluetooth_le_raw_advertisements(on_raw_adverts)
            try:
                await asyncio.sleep(timeout)
            finally:
                unsub()

            results = []
            for info in sorted(all_devices.values(), key=lambda x: x.get("name") or "zzz"):
                info["manufacturer_data"] = {k: v.hex() for k, v in info["manufacturer_data"].items()}
                results.append(info)
            return results
        finally:
            await self._disconnect_proxy()

    async def connect(self, address: str, address_type: int = 0):
        if not self._api:
            await self._connect_proxy()

        self._address = mac_to_int(address)
        self._address_type = address_type

        # Subscribe to raw adverts — required for the proxy to maintain the connection
        self._unsub_adverts = self._api.subscribe_bluetooth_le_raw_advertisements(
            lambda _: None
        )

        # Get proxy feature flags for the connect call
        feature_flags = self._device_info.bluetooth_proxy_feature_flags_compat(
            self._api.api_version
        )
        log.info("Proxy feature flags: 0x%04x", feature_flags)

        connect_event = asyncio.Event()
        connect_error = [None]

        def on_state(connected: bool, mtu: int, error: int):
            if connected:
                self._connected = True
                self._mtu = mtu if mtu > 0 else 23
                log.info("BLE connected, MTU=%d", self._mtu)
                connect_event.set()
            else:
                self._connected = False
                if error:
                    connect_error[0] = error
                    log.error("BLE connection error: %d", error)
                connect_event.set()

        self._unsub_connection = await self._api.bluetooth_device_connect(
            self._address,
            on_state,
            timeout=15.0,
            feature_flags=feature_flags,
            address_type=self._address_type,
        )

        await asyncio.wait_for(connect_event.wait(), timeout=20.0)
        if not self._connected:
            raise RuntimeError(f"BLE connect failed (error={connect_error[0]})")

        services = await self._api.bluetooth_gatt_get_services(self._address)
        log.info("Discovered %d services", len(services.services))

        uart = None
        for svc in services.services:
            if "0234" in svc.uuid.lower():
                uart = svc
                break

        if not uart:
            all_uuids = [s.uuid for s in services.services]
            raise RuntimeError(f"UART service not found. Services: {all_uuids}")

        tx_chars = []
        rx_chars = []
        for char in uart.characteristics:
            props = char.properties
            if props & (PROP_WRITE | PROP_WRITE_NO_RESPONSE):
                cccd = None
                for desc in char.descriptors:
                    if CCCD_UUID in desc.uuid.lower():
                        cccd = desc.handle
                        break
                tx_chars.append((char, props, cccd))
                log.info("TX char: %s (handle %d, props 0x%02x)", char.uuid, char.handle, props)
            if props & (PROP_NOTIFY | PROP_INDICATE):
                cccd = None
                for desc in char.descriptors:
                    if CCCD_UUID in desc.uuid.lower():
                        cccd = desc.handle
                        break
                rx_chars.append((char, props, cccd))
                log.info("RX char: %s (handle %d, props 0x%02x, cccd=%s)", char.uuid, char.handle, props, cccd)

        if tx_chars:
            self._tx_handle = tx_chars[0][0].handle
            self._tx_props = tx_chars[0][1]
        if rx_chars:
            self._rx_handle = rx_chars[0][0].handle
            self._rx_props = rx_chars[0][1]
            self._rx_cccd_handle = rx_chars[0][2]

        if len(tx_chars) > 1:
            self._tx2_handle = tx_chars[1][0].handle
            self._tx2_props = tx_chars[1][1]
            log.info("Backup TX (pair 2): handle %d", self._tx2_handle)
        if len(rx_chars) > 1:
            self._rx2_handle = rx_chars[1][0].handle
            self._rx2_props = rx_chars[1][1]
            self._rx2_cccd_handle = rx_chars[1][2]
            log.info("Backup RX (pair 2): handle %d, cccd=%s", self._rx2_handle, self._rx2_cccd_handle)

        if not self._tx_handle:
            handles = [(c.uuid, c.handle, c.properties) for c in uart.characteristics]
            raise RuntimeError(f"No writable characteristic. Chars: {handles}")
        if not self._rx_handle:
            handles = [(c.uuid, c.handle, c.properties) for c in uart.characteristics]
            raise RuntimeError(f"No notify characteristic. Chars: {handles}")

        # Enable notifications via CCCD write
        if self._rx_cccd_handle:
            if self._rx_props & PROP_INDICATE:
                cccd_value = b"\x02\x00"
            else:
                cccd_value = b"\x01\x00"
            log.info("Writing CCCD handle %d with %s", self._rx_cccd_handle, cccd_value.hex())
            await self._api.bluetooth_gatt_write_descriptor(
                self._address, self._rx_cccd_handle, cccd_value
            )

        def on_notify(_handle: int, data: bytearray):
            self._on_rx(data)

        stop_coro, remove_cb = await self._api.bluetooth_gatt_start_notify(
            self._address, self._rx_handle, on_notify
        )
        self._unsub_notify = (stop_coro, remove_cb)

    def _on_rx(self, data: bytearray):
        try:
            self._raw_buf.extend(data)
            text = self._raw_buf.decode("utf-8", errors="replace")
            msg = json.loads(text)
            self._raw_buf.clear()
            rid = msg.get("requestId")
            log.debug("RX: %s", json.dumps(msg))
            if rid is not None:
                self._responses.setdefault(rid, []).append(msg)
        except json.JSONDecodeError:
            if len(self._raw_buf) > 4096:
                log.warning("RX buffer overflow (%d bytes), clearing", len(self._raw_buf))
                self._raw_buf.clear()
        except Exception as e:
            log.debug("RX parse error: %s, clearing buffer", e)
            self._raw_buf.clear()

    def _on_rx2(self, data: bytearray):
        self._raw_buf2.extend(data)
        text = self._raw_buf2.decode("utf-8", errors="replace")
        log.debug("RX2 raw (%d bytes): %s", len(data), text[:200])
        try:
            if len(self._raw_buf2) >= 4:
                hdr = self._raw_buf2[:4]
                payload_len = int.from_bytes(hdr, "big")
                if payload_len > 0 and len(self._raw_buf2) >= 4 + payload_len:
                    payload = self._raw_buf2[4:4 + payload_len].decode("utf-8", errors="replace")
                    self._raw_buf2 = self._raw_buf2[4 + payload_len:]
                    log.info("RX2 payload: %s", payload)
                    self._backup_responses.append(payload)
                    return
            # Try without header (raw JSON)
            msg = json.loads(text)
            self._raw_buf2.clear()
            log.info("RX2 JSON: %s", json.dumps(msg))
            self._backup_responses.append(json.dumps(msg))
        except (json.JSONDecodeError, ValueError):
            if len(self._raw_buf2) > 4096:
                self._raw_buf2.clear()

    async def enable_backup_channel(self):
        """Enable notifications on the backup channel (pair 2)."""
        if not self._rx2_handle:
            log.warning("No backup RX characteristic found")
            return False

        if self._rx2_cccd_handle:
            cccd_value = b"\x02\x00" if (self._rx2_props & PROP_INDICATE) else b"\x01\x00"
            log.info("Writing backup CCCD handle %d with %s", self._rx2_cccd_handle, cccd_value.hex())
            await self._api.bluetooth_gatt_write_descriptor(
                self._address, self._rx2_cccd_handle, cccd_value
            )

        def on_notify2(_handle: int, data: bytearray):
            self._on_rx2(data)

        stop_coro, remove_cb = await self._api.bluetooth_gatt_start_notify(
            self._address, self._rx2_handle, on_notify2
        )
        self._unsub_notify2 = (stop_coro, remove_cb)
        log.info("Backup channel (pair 2) notifications enabled")
        return True

    async def send_backup_delta(self, delta: dict, timeout: float = 10.0) -> str | None:
        """Send a shadow delta on the backup channel (pair 2) with 4-byte length header."""
        if not self._tx2_handle:
            raise RuntimeError("No backup TX characteristic (pair 2)")

        raw = json.dumps(delta, separators=(",", ":")).encode()
        # 4-byte big-endian length header
        framed = len(raw).to_bytes(4, "big") + raw
        log.info("TX2 [%d bytes]: %s", len(framed), raw.decode())

        self._backup_responses.clear()

        chunk_size = max(self._mtu - 3, 20)
        use_response = bool(self._tx2_props & PROP_WRITE)

        for i in range(0, len(framed), chunk_size):
            chunk = framed[i:i + chunk_size]
            await self._api.bluetooth_gatt_write(
                self._address, self._tx2_handle, chunk, response=use_response
            )

        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self._backup_responses:
                return self._backup_responses[-1]
            await asyncio.sleep(0.2)

        return None

    async def command(self, cmd: str, payload=None, timeout: float = 5.0) -> list[dict]:
        self._rid += 1
        rid = self._rid
        msg = {"apiVersion": 1, "requestId": rid, "command": cmd}
        if payload:
            msg["payload"] = payload

        raw = json.dumps(msg, separators=(",", ":")).encode()
        log.info("TX [%d]: %s %s", rid, cmd, json.dumps(payload) if payload else "")

        self._responses[rid] = []

        chunk_size = max(self._mtu - 3, 20)
        use_response = bool(self._tx_props & PROP_WRITE)

        for i in range(0, len(raw), chunk_size):
            chunk = raw[i:i + chunk_size]
            await self._api.bluetooth_gatt_write(
                self._address, self._tx_handle, chunk, response=use_response
            )

        end = time.monotonic() + timeout
        while time.monotonic() < end:
            resps = self._responses.get(rid, [])
            if resps and not resps[-1].get("moreResponses", False):
                return resps
            await asyncio.sleep(0.1)

        return self._responses.get(rid, [])

    async def disconnect(self):
        for attr in ('_unsub_notify', '_unsub_notify2'):
            unsub = getattr(self, attr, None)
            if unsub:
                stop_coro, remove_cb = unsub
                remove_cb()
                try:
                    await stop_coro()
                except Exception:
                    pass
                setattr(self, attr, None)

        if self._address and self._api and self._connected:
            try:
                await self._api.bluetooth_device_disconnect(self._address)
            except Exception as e:
                log.debug("BLE disconnect error: %s", e)

        if self._unsub_connection:
            self._unsub_connection()
            self._unsub_connection = None

        if self._unsub_adverts:
            self._unsub_adverts()
            self._unsub_adverts = None

        self._connected = False
        await self._disconnect_proxy()


async def cmd_scan(args):
    dev = ProxyHatchDevice(args.proxy, args.proxy_port, noise_psk=args.noise_psk or "")
    print(f"Scanning through {args.proxy}:{args.proxy_port} ({args.timeout}s)...")

    results = await dev.scan(timeout=args.timeout)
    if not results:
        print("\nNo Hatch devices found.")
        print("Showing all BLE devices:")
        all_devs = await dev.scan_all(timeout=args.timeout)
        for d in all_devs:
            name = d.get("name") or "(unnamed)"
            print(f"  {d['address']}  {name}  rssi={d.get('rssi')}")
        print(f"\n{len(all_devs)} devices total")
    else:
        print(f"\nFound {len(results)} Hatch device(s):")
        for d in results:
            print(f"  {d['address']}  {d.get('name', '?')}  rssi={d.get('rssi')}  addr_type={d.get('address_type', '?')}")
            if d.get('service_uuids'):
                print(f"    services: {d['service_uuids']}")
            if d.get('manufacturer_data'):
                print(f"    mfr data: {d['manufacturer_data']}")
    return results


async def cmd_probe(args):
    dev = ProxyHatchDevice(args.proxy, args.proxy_port, noise_psk=args.noise_psk or "")
    try:
        print(f"Connecting to {args.address} through {args.proxy}...")
        await dev.connect(args.address, address_type=args.address_type)

        cmds = ["get_mac_address", "get_system_status", "is_connected_to_wifi",
                "get_firmware_version"]
        for c in cmds:
            print(f"\n> {c}")
            resp = await dev.command(c)
            if resp:
                for r in resp:
                    p = r.get("payload", r)
                    print(f"  {json.dumps(p, indent=2)}")
            else:
                print("  (no response)")
    finally:
        await dev.disconnect()


async def cmd_flash(args):
    if not args.url:
        print("ERROR: --url required")
        return False

    if not args.url.startswith("http"):
        print("ERROR: URL must start with http:// or https://")
        return False

    dev = ProxyHatchDevice(args.proxy, args.proxy_port, noise_psk=args.noise_psk or "")
    try:
        print(f"Connecting to {args.address} through {args.proxy}...")
        await dev.connect(args.address, address_type=args.address_type)

        print("\nQuerying device...")
        resp = await dev.command("get_mac_address")
        if resp:
            print(f"  MAC: {resp[0].get('payload', resp[0])}")

        resp = await dev.command("is_connected_to_wifi")
        wifi_ok = False
        if resp:
            p = resp[0].get("payload", resp[0])
            if isinstance(p, dict):
                result = p.get("result", "")
            else:
                result = str(p)
            wifi_ok = result in ("true", True)
            print(f"  WiFi: {'connected' if wifi_ok else result}")

        if not wifi_ok and not args.ssid:
            print("\nWARNING: Device may not be on WiFi. OTA requires WiFi to download.")
            print("Use --ssid/--wifi-password to configure WiFi first.")

        if not wifi_ok and args.ssid and args.wifi_password:
            print(f"\nSetting WiFi: {args.ssid}")
            await dev.command("set_ssid", {"ssid": args.ssid})
            await asyncio.sleep(1)
            await dev.command("set_wifi_password", {"password": args.wifi_password})
            print("Waiting for connection...")
            for i in range(20):
                await asyncio.sleep(3)
                resp = await dev.command("is_connected_to_wifi")
                if resp:
                    p = resp[0].get("payload", resp[0])
                    r = p.get("result", "") if isinstance(p, dict) else str(p)
                    if r in ("true", True):
                        print("  Connected!")
                        wifi_ok = True
                        break
                    print(f"  Attempt {i+1}: {r}")
            if not wifi_ok:
                print("ERROR: WiFi failed.")
                return False

        print(f"\n{'='*60}")
        print(f"FIRMWARE URL: {args.url}")
        print("This replaces the stock firmware. The device will reboot.")
        print(f"{'='*60}")

        if not args.yes:
            loop = asyncio.get_event_loop()
            confirm = await loop.run_in_executor(
                None, lambda: input("\nFlash? [y/N] ").strip().lower()
            )
            if confirm != "y":
                print("Aborted.")
                return False

        print("\nTriggering OTA update...")
        resp = await dev.command(
            "ota_update_primary_from_url",
            {"url": args.url},
            timeout=15.0,
        )

        if resp:
            for r in resp:
                payload = r.get("payload", r)
                print(f"  Response: {json.dumps(payload)}")
                if isinstance(payload, dict) and payload.get("error"):
                    print(f"\nERROR: Device rejected OTA: {payload['error']}")
                    return False
        else:
            print("  (no response within 15s — device may be downloading)")

        print("\nOTA command sent. Watch the device:")
        print("  - Device downloads firmware over WiFi")
        print("  - Reboots when done (~30-120s)")
        print("  - After reboot, look for ESPHome fallback AP or WiFi reconnect")
        print("\nDO NOT power-cycle during update.")

        print("\nWaiting up to 180s for device to download and reboot...")
        for i in range(180):
            await asyncio.sleep(1)
            if not dev._connected:
                print(f"\n  BLE disconnected at {i+1}s — likely rebooting!")
                return True
            if (i + 1) % 30 == 0:
                print(f"  ... {i+1}s, still connected")

        print("\n  Device stayed connected for 180s — OTA may not have started.")
        return False

    finally:
        await dev.disconnect()


async def cmd_reboot(args):
    """Send a reboot command over BLE (used to trigger rollback)."""
    dev = ProxyHatchDevice(args.proxy, args.proxy_port, noise_psk=args.noise_psk or "")
    try:
        print(f"Connecting to {args.address} through {args.proxy}...")
        await dev.connect(args.address, address_type=args.address_type)

        print("Sending reboot command...")
        cmd = args.reboot_cmd or "restart_the_processor"
        resp = await dev.command(cmd, timeout=5.0)
        if resp:
            for r in resp:
                print(f"  {json.dumps(r.get('payload', r))}")
        else:
            print("  (no response — device may already be rebooting)")

        await asyncio.sleep(2)
        if not dev._connected:
            print("Device disconnected — reboot triggered.")
        else:
            print("Device still connected. Try 'reboot_and_revert' instead.")
    finally:
        await dev.disconnect()


def main():
    p = argparse.ArgumentParser(
        description="BLE operations through ESPHome bluetooth_proxy",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("-v", "--verbose", action="store_true")
    p.add_argument("--proxy", required=True, help="ESPHome proxy host (e.g. 192.168.1.140)")
    p.add_argument("--proxy-port", type=int, default=6053)
    p.add_argument("--noise-psk", help="Noise PSK for encrypted proxy API")
    sub = p.add_subparsers(dest="cmd")

    s = sub.add_parser("scan", help="Find Hatch devices via proxy")
    s.add_argument("-t", "--timeout", type=float, default=15.0)

    s = sub.add_parser("probe", help="Query device status")
    s.add_argument("--address", required=True, help="BLE MAC address")
    s.add_argument("--address-type", type=int, default=0)

    s = sub.add_parser("flash", help="Flash firmware via BLE OTA")
    s.add_argument("--address", required=True, help="BLE MAC address")
    s.add_argument("--address-type", type=int, default=0)
    s.add_argument("--url", required=True, help="Firmware URL")
    s.add_argument("--ssid", help="WiFi SSID")
    s.add_argument("--wifi-password", help="WiFi password")
    s.add_argument("-y", "--yes", action="store_true", help="Skip confirmation")

    s = sub.add_parser("reboot", help="Reboot device via BLE (triggers rollback)")
    s.add_argument("--address", required=True, help="BLE MAC address")
    s.add_argument("--address-type", type=int, default=0)
    s.add_argument("--reboot-cmd", help="Reboot command (default: restart_the_processor)")

    args = p.parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s: %(message)s",
    )

    if args.cmd == "scan":
        asyncio.run(cmd_scan(args))
    elif args.cmd == "probe":
        asyncio.run(cmd_probe(args))
    elif args.cmd == "flash":
        ok = asyncio.run(cmd_flash(args))
        sys.exit(0 if ok else 1)
    elif args.cmd == "reboot":
        asyncio.run(cmd_reboot(args))
    else:
        p.print_help()


if __name__ == "__main__":
    main()
