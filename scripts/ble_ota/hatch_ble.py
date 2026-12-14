#!/usr/bin/env python3
"""BLE protocol handler for Hatch Rest 2nd Gen (RIOT).

Communicates over the device's custom GATT UART service using JSON commands.
"""

import asyncio
import json
import logging
from dataclasses import dataclass, field

from bleak import BleakClient, BleakScanner
from bleak.backends.device import BLEDevice

log = logging.getLogger(__name__)

SERVICE_UUID = "02340000-5efd-47eb-9c1a-de53f7a2b232"
CHAR_UUIDS = {
    "char1": "02340001-5efd-47eb-9c1a-de53f7a2b232",
    "char2": "02340002-5efd-47eb-9c1a-de53f7a2b232",
    "char3": "02340003-5efd-47eb-9c1a-de53f7a2b232",
    "char4": "02340004-5efd-47eb-9c1a-de53f7a2b232",
}

MANUFACTURER_ID = 1076


@dataclass
class HatchBLE:
    """BLE connection to a Hatch Rest 2nd Gen."""

    client: BleakClient | None = None
    _request_id: int = 0
    _rx_char: str | None = None
    _tx_char: str | None = None
    _responses: dict = field(default_factory=dict)
    _notify_buffer: bytearray = field(default_factory=bytearray)

    @staticmethod
    async def scan(timeout: float = 10.0) -> list[tuple[BLEDevice, object]]:
        """Scan for Hatch Rest 2nd Gen devices. Returns (device, adv_data) pairs."""
        results = []
        scanner = BleakScanner()
        found = await scanner.discover(timeout=timeout, return_adv=True)
        for _addr, (device, adv_data) in found.items():
            is_hatch = False
            if device.name and "Hatch" in device.name:
                is_hatch = True
            if adv_data.manufacturer_data and MANUFACTURER_ID in adv_data.manufacturer_data:
                is_hatch = True
            if is_hatch:
                results.append((device, adv_data))
        return results

    async def connect(self, device: BLEDevice | str):
        """Connect to a Hatch device and discover the UART service."""
        self.client = BleakClient(device)
        await self.client.connect()
        log.info("Connected to %s", self.client.address)

        services = self.client.services
        log.info("Services discovered:")
        for svc in services:
            log.info("  Service: %s", svc.uuid)
            for char in svc.characteristics:
                props = ", ".join(char.properties)
                log.info("    Char %s: %s [%s]", char.uuid, char.description or "?", props)

        uart_svc = services.get_service(SERVICE_UUID)
        if not uart_svc:
            for svc in services:
                if "0234" in svc.uuid:
                    uart_svc = svc
                    break

        if not uart_svc:
            raise RuntimeError(f"UART service {SERVICE_UUID} not found. Available: {[s.uuid for s in services]}")

        for char in uart_svc.characteristics:
            if "write" in char.properties or "write-without-response" in char.properties:
                if not self._tx_char:
                    self._tx_char = char.uuid
                    log.info("TX (write) char: %s", char.uuid)
            if "notify" in char.properties or "indicate" in char.properties:
                if not self._rx_char:
                    self._rx_char = char.uuid
                    log.info("RX (notify) char: %s", char.uuid)

        if not self._tx_char:
            log.warning("No write characteristic found, trying char1")
            self._tx_char = CHAR_UUIDS["char1"]

        if self._rx_char:
            await self.client.start_notify(self._rx_char, self._on_notify)
            log.info("Subscribed to notifications on %s", self._rx_char)

    def _on_notify(self, _sender, data: bytearray):
        """Handle incoming BLE notification."""
        log.debug("RX raw: %s", data.hex())
        try:
            text = data.decode("utf-8", errors="replace")
            log.info("RX: %s", text.rstrip())
            try:
                msg = json.loads(text)
                rid = msg.get("requestId")
                if rid is not None:
                    if rid not in self._responses:
                        self._responses[rid] = []
                    self._responses[rid].append(msg)
            except json.JSONDecodeError:
                pass
        except Exception:
            log.debug("RX binary: %d bytes", len(data))

    async def send_command(self, command: str, payload: dict | None = None,
                           timeout: float = 5.0) -> list[dict]:
        """Send a JSON command and wait for response(s)."""
        self._request_id += 1
        rid = self._request_id

        msg = {
            "apiVersion": 1,
            "requestId": rid,
            "command": command,
        }
        if payload is not None:
            msg["payload"] = payload

        raw = json.dumps(msg, separators=(",", ":")).encode("utf-8")
        log.info("TX: %s", raw.decode())

        self._responses[rid] = []
        await self.client.write_gatt_char(self._tx_char, raw, response=True)

        deadline = asyncio.get_event_loop().time() + timeout
        while asyncio.get_event_loop().time() < deadline:
            resps = self._responses.get(rid, [])
            if resps:
                last = resps[-1]
                if not last.get("moreResponses", False):
                    return resps
            await asyncio.sleep(0.1)

        return self._responses.get(rid, [])

    async def disconnect(self):
        if self.client and self.client.is_connected:
            await self.client.disconnect()
            log.info("Disconnected")


async def scan_devices(timeout: float = 10.0):
    """Scan and print discovered Hatch devices."""
    print(f"Scanning for Hatch devices ({timeout}s)...")
    print(f"  Looking for name containing 'Hatch' or manufacturer ID {MANUFACTURER_ID}")
    results = await HatchBLE.scan(timeout=timeout)
    if not results:
        print("No Hatch devices found.")
        print("\nNamed BLE devices seen:")
        scanner = BleakScanner()
        all_found = await scanner.discover(timeout=timeout, return_adv=True)
        for _addr, (d, adv) in sorted(all_found.items(), key=lambda x: x[1][0].name or "zzz"):
            if d.name:
                mfr = list(adv.manufacturer_data.keys()) if adv.manufacturer_data else []
                print(f"  {d.address}  rssi={adv.rssi:4d}  {d.name}  mfr={mfr}")
    else:
        for device, adv in results:
            mfr = list(adv.manufacturer_data.keys()) if adv.manufacturer_data else []
            print(f"  {device.address}  rssi={adv.rssi:4d}  {device.name}  mfr={mfr}")
    return results


async def probe_device(address: str):
    """Connect to a device, enumerate services, and try basic commands."""
    hatch = HatchBLE()
    try:
        await hatch.connect(address)

        print("\n--- Probing device ---")
        for cmd in ["get_mac_address", "get_system_status", "is_connected_to_wifi"]:
            print(f"\nCommand: {cmd}")
            resp = await hatch.send_command(cmd)
            for r in resp:
                print(f"  Response: {json.dumps(r, indent=2)}")
            if not resp:
                print("  (no response)")
    finally:
        await hatch.disconnect()


if __name__ == "__main__":
    import sys
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    if len(sys.argv) > 1 and sys.argv[1] == "probe":
        if len(sys.argv) < 3:
            print("Usage: hatch_ble.py probe <address>")
            sys.exit(1)
        asyncio.run(probe_device(sys.argv[2]))
    else:
        asyncio.run(scan_devices())
