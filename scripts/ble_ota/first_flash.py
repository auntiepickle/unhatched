#!/usr/bin/env python3
"""Wireless first-flash for Hatch Rest 2nd Gen.

Replaces stock firmware with Unhatched (ESPHome) over the air using the
device's own BLE command interface. No soldering, no serial, no teardown.

Requirements:
  - Python 3.10+
  - bleak (pip install bleak)
  - Bluetooth adapter on the host
  - The Hatch within BLE range (~10m)
  - Firmware served at a reachable HTTPS URL (or HTTP if the device accepts it)

Usage:
  # Scan for nearby Hatch devices
  python3 first_flash.py scan

  # Probe a device (check status, WiFi, etc.)
  python3 first_flash.py probe <address>

  # Flash firmware from a URL
  python3 first_flash.py flash <address> --url <firmware_url>

  # Flash with WiFi setup (if device isn't connected)
  python3 first_flash.py flash <address> --url <url> --ssid MyNetwork --password MyPass

  # Serve firmware locally and flash (requires cloudflared for HTTPS)
  python3 first_flash.py flash <address> --serve builds/firmware.ota.bin
"""

import argparse
import asyncio
import json
import logging
import socket
import struct
import hashlib
import http.server
import sys
import threading
import time

try:
    from bleak import BleakClient, BleakScanner
except ImportError:
    print("ERROR: bleak not installed. Run: pip install bleak")
    sys.exit(1)

log = logging.getLogger("first_flash")

# -- Constants --

SERVICE_UUID = "02340000-5efd-47eb-9c1a-de53f7a2b232"
MANUFACTURER_ID = 1076  # Hatch Baby


# -- BLE Protocol --

class HatchDevice:
    """BLE connection to a stock Hatch Rest 2nd Gen."""

    def __init__(self):
        self.client = None
        self._rid = 0
        self._tx = None
        self._rx = None
        self._responses = {}
        self._raw_buf = bytearray()

    async def scan(self, timeout=10.0):
        """Find Hatch devices via BLE."""
        results = []
        found = await BleakScanner.discover(timeout=timeout, return_adv=True)
        for _addr, (dev, adv) in found.items():
            hit = False
            if dev.name and "Hatch" in dev.name:
                hit = True
            if adv.manufacturer_data and MANUFACTURER_ID in adv.manufacturer_data:
                hit = True
            if hit:
                results.append((dev, adv))
        return results

    async def connect(self, device):
        """Connect and discover the UART service."""
        self.client = BleakClient(device)
        await self.client.connect()
        log.info("Connected: %s (%s)", self.client.address,
                 getattr(device, 'name', '?'))

        svcs = self.client.services
        uart = svcs.get_service(SERVICE_UUID)
        if not uart:
            for s in svcs:
                if "0234" in s.uuid:
                    uart = s
                    break
        if not uart:
            all_svcs = [s.uuid for s in svcs]
            raise RuntimeError(f"UART service not found. Services: {all_svcs}")

        for c in uart.characteristics:
            props = c.properties
            if ("write" in props or "write-without-response" in props) and not self._tx:
                self._tx = c.uuid
            if ("notify" in props or "indicate" in props) and not self._rx:
                self._rx = c.uuid

        if not self._tx:
            chars = sorted(uart.characteristics, key=lambda c: c.uuid)
            if len(chars) >= 2:
                self._tx = chars[0].uuid
                self._rx = chars[1].uuid

        if not self._tx:
            raise RuntimeError("No writable characteristic found on UART service")
        if not self._rx:
            raise RuntimeError("No notify characteristic found on UART service")

        log.info("TX: %s", self._tx)
        log.info("RX: %s", self._rx)

        await self.client.start_notify(self._rx, self._on_rx)

        # Print all services for debugging
        for s in svcs:
            for c in s.characteristics:
                log.debug("  %s %s [%s]", s.uuid, c.uuid,
                          ",".join(c.properties))

    def _on_rx(self, _sender, data: bytearray):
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

    async def command(self, cmd, payload=None, timeout=5.0):
        """Send a command, wait for response."""
        self._rid += 1
        rid = self._rid
        msg = {"apiVersion": 1, "requestId": rid, "command": cmd}
        if payload:
            msg["payload"] = payload

        raw = json.dumps(msg, separators=(",", ":")).encode()
        log.info("TX [%d]: %s %s", rid, cmd, json.dumps(payload) if payload else "")

        self._responses[rid] = []

        # Chunk if needed (BLE MTU is typically ~20-512 bytes)
        mtu = getattr(self.client, 'mtu_size', 20) - 3
        if mtu < 20:
            mtu = 20

        char = self.client.services.get_characteristic(self._tx)
        use_response = char is not None and "write" in char.properties

        for i in range(0, len(raw), mtu):
            chunk = raw[i:i + mtu]
            await self.client.write_gatt_char(self._tx, chunk, response=use_response)

        end = time.monotonic() + timeout
        while time.monotonic() < end:
            resps = self._responses.get(rid, [])
            if resps and not resps[-1].get("moreResponses", False):
                return resps
            await asyncio.sleep(0.1)

        return self._responses.get(rid, [])

    async def disconnect(self):
        if self.client and self.client.is_connected:
            await self.client.disconnect()


# -- Firmware Validation --

def validate_image(path):
    """Check an ESP-IDF firmware image is valid."""
    with open(path, "rb") as f:
        data = f.read()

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


# -- Local Firmware Server --

def start_server(firmware_path, port=8443):
    """Start a local HTTP server for the firmware. Returns the URL."""
    with open(firmware_path, "rb") as f:
        firmware_data = f.read()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path in ("/firmware.bin", "/"):
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(len(firmware_data)))
                self.end_headers()
                self.wfile.write(firmware_data)
            else:
                self.send_error(404)

        def log_message(self, fmt, *args):
            log.info("[http] " + fmt % args)

    server = http.server.HTTPServer(("0.0.0.0", port), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    local_ip = socket.gethostbyname(socket.gethostname())
    return server, f"http://{local_ip}:{port}/firmware.bin"


# -- Commands --

async def cmd_scan(args):
    """Scan for Hatch devices."""
    dev = HatchDevice()
    print(f"Scanning for Hatch devices ({args.timeout}s)...")
    results = await dev.scan(timeout=args.timeout)
    if not results:
        print("\nNo Hatch devices found.")
        print("Make sure the device is powered on and within BLE range.")
        print("Stock firmware advertises as 'Hatch Restore' with manufacturer ID 1076.")
        print("\nShowing all named BLE devices:")
        found = await BleakScanner.discover(timeout=args.timeout, return_adv=True)
        for _a, (d, adv) in sorted(found.items(), key=lambda x: x[1][0].name or "zzz"):
            if d.name:
                mfr = list(adv.manufacturer_data.keys()) if adv.manufacturer_data else []
                print(f"  {d.address}  {d.name}  rssi={adv.rssi}  mfr={mfr}")
    else:
        print(f"\nFound {len(results)} Hatch device(s):")
        for d, adv in results:
            print(f"  {d.address}  {d.name}  rssi={adv.rssi}")
    return results


async def cmd_probe(args):
    """Connect and probe a device."""
    dev = HatchDevice()
    try:
        await dev.connect(args.device)

        cmds = ["get_mac_address", "get_system_status", "is_connected_to_wifi"]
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
    """Flash firmware via BLE OTA."""
    # Determine firmware URL
    firmware_url = args.url
    local_server = None

    if args.serve:
        info, err = validate_image(args.serve)
        if err:
            print(f"ERROR: Invalid firmware: {err}")
            return False
        print(f"Firmware: {args.serve}")
        print(f"  Size: {info['size']:,} bytes")
        if "version" in info:
            print(f"  Version: {info['version']}")
            print(f"  Project: {info['project']}")

        local_ip = socket.gethostbyname(socket.gethostname())
        local_server, _local_url = start_server(args.serve, port=args.port)
        local_url = f"http://{local_ip}:{args.port}/firmware.bin"
        print(f"\nLocal server: {local_url}")
        print(f"\nThe stock Hatch may require HTTPS with a trusted certificate.")
        print(f"If plain HTTP fails, set up a tunnel:")
        print(f"  cloudflared tunnel --url http://localhost:{args.port}")

        if not firmware_url:
            firmware_url = local_url
            print(f"\nUsing local HTTP URL: {firmware_url}")
            print(f"(Override with --url if you need HTTPS)")

    if not firmware_url:
        print("ERROR: No firmware URL. Use --url or --serve.")
        return False

    # Validate URL
    if not firmware_url.startswith("http"):
        print(f"ERROR: URL must start with http:// or https://: {firmware_url}")
        return False

    dev = HatchDevice()
    try:
        print(f"\nConnecting to {args.device}...")
        await dev.connect(args.device)

        # Check device status
        print("\nQuerying device...")
        resp = await dev.command("get_mac_address")
        if resp:
            print(f"  MAC: {resp[0].get('payload', resp[0])}")

        resp = await dev.command("get_system_status")
        if resp:
            status = resp[0].get("payload", resp[0])
            print(f"  Status: {json.dumps(status)}")

        # Check WiFi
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

        if not wifi_ok:
            if args.ssid and args.password:
                print(f"\nSetting WiFi: {args.ssid}")
                await dev.command("set_ssid", {"ssid": args.ssid})
                await asyncio.sleep(1)
                await dev.command("set_wifi_password", {"password": args.password})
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
            else:
                print("\nWARNING: Device may not be on WiFi.")
                print("Use --ssid/--password if OTA fails to download.")

        # Confirm
        print(f"\n{'='*60}")
        print(f"FIRMWARE URL: {firmware_url}")
        print(f"This replaces the stock firmware. The device will reboot.")
        print(f"{'='*60}")

        if not args.yes:
            confirm = input("\nFlash? [y/N] ").strip().lower()
            if confirm != "y":
                print("Aborted.")
                return False

        # Send OTA command
        print("\nTriggering OTA update...")
        resp = await dev.command(
            "ota_update_primary_from_url",
            {"url": firmware_url},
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
        print("  - LED may change during download/flash")
        print("  - Device reboots when done (~30-120s)")
        print("  - After reboot, look for 'Hatch-Rest Fallback' WiFi AP")
        print("  - Connect to that AP to configure the new firmware")
        print("\nDO NOT unplug during update.")

        # Monitor — wait long enough for download + flash (up to 180s)
        print("\nWaiting up to 180s for device to download and reboot...")
        for i in range(180):
            await asyncio.sleep(1)
            if not dev.client.is_connected:
                print(f"\n  Device disconnected at {i+1}s — likely rebooting!")
                return True
            if (i + 1) % 30 == 0:
                print(f"  ... {i+1}s, still connected")

        print("\n  Device stayed connected for 180s — OTA may not have started.")
        return False

    finally:
        await dev.disconnect()


async def cmd_reset(args):
    """Reset device ownership."""
    dev = HatchDevice()
    try:
        await dev.connect(args.device)
        print("Resetting ownership...")
        resp = await dev.command("set_owned_false")
        if resp:
            for r in resp:
                print(f"  {json.dumps(r.get('payload', r))}")
        else:
            print("  (no response)")
    finally:
        await dev.disconnect()


# -- Scan helper for flash/probe: resolve device name or address --

async def resolve_device(addr_or_name, timeout=10.0):
    """Find a BLE device by address or name fragment."""
    # If it looks like a MAC address, use it directly
    if ":" in addr_or_name and len(addr_or_name) == 17:
        # Scan to get a device object (more reliable than raw address)
        found = await BleakScanner.discover(timeout=timeout, return_adv=True)
        for _a, (dev, _adv) in found.items():
            if dev.address.upper() == addr_or_name.upper():
                return dev
        # Fall back to raw address
        return addr_or_name

    # Search by name
    found = await BleakScanner.discover(timeout=timeout, return_adv=True)
    for _a, (dev, _adv) in found.items():
        if dev.name and addr_or_name.lower() in dev.name.lower():
            print(f"Found: {dev.address} {dev.name}")
            return dev
    raise RuntimeError(f"Device '{addr_or_name}' not found in scan")


def main():
    p = argparse.ArgumentParser(
        description="Wireless first-flash for Hatch Rest 2nd Gen",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd")

    # scan
    s = sub.add_parser("scan", help="Find Hatch devices")
    s.add_argument("-t", "--timeout", type=float, default=10.0)

    # probe
    s = sub.add_parser("probe", help="Query device status")
    s.add_argument("device", help="BLE address or name")
    s.add_argument("-t", "--timeout", type=float, default=10.0)

    # flash
    s = sub.add_parser("flash", help="Flash firmware via OTA")
    s.add_argument("device", help="BLE address or name")
    s.add_argument("--url", help="HTTPS URL of firmware .ota.bin")
    s.add_argument("--serve", help="Local firmware file to serve")
    s.add_argument("--port", type=int, default=8443)
    s.add_argument("--ssid", help="WiFi SSID")
    s.add_argument("--password", help="WiFi password")
    s.add_argument("-y", "--yes", action="store_true", help="Skip confirmation")
    s.add_argument("-t", "--timeout", type=float, default=10.0)

    # reset
    s = sub.add_parser("reset-owner", help="Reset device ownership")
    s.add_argument("device", help="BLE address or name")
    s.add_argument("-t", "--timeout", type=float, default=10.0)

    args = p.parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s: %(message)s",
    )

    if args.cmd == "scan":
        asyncio.run(cmd_scan(args))
    elif args.cmd == "probe":
        args.device = asyncio.run(resolve_device(args.device, args.timeout))
        asyncio.run(cmd_probe(args))
    elif args.cmd == "flash":
        args.device = asyncio.run(resolve_device(args.device, args.timeout))
        ok = asyncio.run(cmd_flash(args))
        sys.exit(0 if ok else 1)
    elif args.cmd == "reset-owner":
        args.device = asyncio.run(resolve_device(args.device, args.timeout))
        asyncio.run(cmd_reset(args))
    else:
        p.print_help()


if __name__ == "__main__":
    main()
