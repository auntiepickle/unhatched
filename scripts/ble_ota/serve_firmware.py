#!/usr/bin/env python3
"""Serve firmware files for the BLE OTA test.

Serves both the stock firmware (for flashing back to stock) and the
ESPHome firmware (for the BLE OTA flash) on a simple HTTP server.

Usage:
  # Serve both files for the HA agent to pull over VPN
  python3 serve_firmware.py

  # Serve a single firmware for the stock Hatch to download
  python3 serve_firmware.py --single builds/hatch-rest-0.1.1-dev.6-0f0643b.ota.bin

  # Custom port
  python3 serve_firmware.py --port 9999

For the stock Hatch OTA, the device downloads firmware from the URL
over WiFi. If HTTPS is required, pair with cloudflared:
  cloudflared tunnel --url http://localhost:<port>
"""

import argparse
import hashlib
import http.server
import json
import os
import struct
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

MULTI_FILES = {
    "/stock.bin": os.path.join(REPO, "firmware", "riot_DFU_7_1_641.bin"),
    "/esphome.bin": os.path.join(REPO, "builds", "hatch-rest-0.1.1-dev.6-0f0643b.ota.bin"),
}


def validate_firmware(path):
    """Validate an ESP-IDF firmware image and return info."""
    with open(path, "rb") as f:
        data = f.read()

    info = {"path": os.path.basename(path), "size": len(data), "valid": False,
            "sha256": hashlib.sha256(data).hexdigest()}

    if data[0] != 0xE9:
        info["error"] = f"Bad magic byte: 0x{data[0]:02x} (expected 0xe9)"
        return info

    info["segments"] = data[1]

    if data[23] == 1:
        image_data = data[:-32]
        appended_hash = data[-32:]
        computed_hash = hashlib.sha256(image_data).digest()
        info["hash_appended"] = True
        info["hash_valid"] = appended_hash == computed_hash
        if not info["hash_valid"]:
            info["error"] = "SHA-256 hash mismatch"
            return info
    else:
        info["hash_appended"] = False

    magic = struct.pack("<I", 0xABCD5432)
    idx = data.find(magic)
    if idx >= 0:
        desc = data[idx:idx + 256]
        info["secure_version"] = struct.unpack_from("<I", desc, 4)[0]
        info["app_version"] = desc[16:48].split(b"\x00")[0].decode("utf-8", errors="replace")
        info["project_name"] = desc[48:80].split(b"\x00")[0].decode("utf-8", errors="replace")
        info["idf_version"] = desc[112:144].split(b"\x00")[0].decode("utf-8", errors="replace")

    info["valid"] = True
    return info


class MultiHandler(http.server.BaseHTTPRequestHandler):
    """Serves multiple firmware files at named paths."""
    file_map = {}

    def do_GET(self):
        if self.path == "/info":
            info = {}
            for url_path, file_path in self.file_map.items():
                if os.path.exists(file_path):
                    info[url_path] = validate_firmware(file_path)
                else:
                    info[url_path] = {"error": "not found", "path": file_path}
            body = json.dumps(info, indent=2).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if self.path in self.file_map:
            fpath = self.file_map[self.path]
            if not os.path.exists(fpath):
                self.send_error(404, f"File not found: {os.path.basename(fpath)}")
                return
            data = open(fpath, "rb").read()
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Content-Disposition",
                             f"attachment; filename={os.path.basename(fpath)}")
            self.end_headers()
            self.wfile.write(data)
            self.log_message("Served %s (%d bytes)", self.path, len(data))
            return

        paths = ", ".join(self.file_map.keys())
        self.send_error(404, f"Available: /info, {paths}")

    def do_HEAD(self):
        if self.path in self.file_map:
            fpath = self.file_map[self.path]
            if os.path.exists(fpath):
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(os.path.getsize(fpath)))
                self.end_headers()
                return
        self.send_error(404)

    def log_message(self, fmt, *args):
        print(f"[{self.client_address[0]}] {fmt % args}")


def main():
    p = argparse.ArgumentParser(description="Serve firmware for BLE OTA test")
    p.add_argument("--port", type=int, default=9876)
    p.add_argument("--bind", default="0.0.0.0")
    p.add_argument("--single", help="Serve a single file at /firmware.bin")
    args = p.parse_args()

    if args.single:
        if not os.path.exists(args.single):
            print(f"ERROR: {args.single} not found")
            sys.exit(1)
        file_map = {"/firmware.bin": os.path.abspath(args.single)}
    else:
        file_map = dict(MULTI_FILES)

    print("Files:")
    invalid = []
    for url_path, file_path in file_map.items():
        if os.path.exists(file_path):
            info = validate_firmware(file_path)
            project = info.get("project_name", "?")
            version = info.get("app_version", "?")
            valid = "OK" if info.get("valid") else f"INVALID: {info.get('error', '?')}"
            print(f"  {url_path:15s} → {os.path.basename(file_path)}")
            print(f"                   {info['size']:,} B, {project} {version}, {valid}")
            if not info.get("valid"):
                print(f"  WARNING: {file_path} failed validation — will NOT be served")
                invalid.append(url_path)
        else:
            print(f"  {url_path:15s} → MISSING: {file_path}")
    for k in invalid:
        del file_map[k]

    MultiHandler.file_map = file_map

    server = http.server.HTTPServer((args.bind, args.port), MultiHandler)
    server.timeout = 30
    print(f"\nServing on http://{args.bind}:{args.port}/")
    print(f"  Info: http://0.0.0.0:{args.port}/info")
    for url_path in file_map:
        print(f"  File: http://0.0.0.0:{args.port}{url_path}")
    print(f"\nFor the HA agent (over VPN, cutter = 10.99.1.X):")
    print(f"  curl http://10.99.1.X:{args.port}/info")

    if args.single:
        print(f"\nFor cloudflared (if stock Hatch requires HTTPS):")
        print(f"  cloudflared tunnel --url http://localhost:{args.port}")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
