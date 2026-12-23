#!/usr/bin/env python3
"""Writes tests/device/wifi_seed.gen.h (ignored by git: *.gen.h) from secrets.yaml: the Wi-Fi name and password as
byte arrays for tests/device/wifiseed.h. Prints lengths only, never the values."""
import pathlib, sys, yaml

root = pathlib.Path(__file__).resolve().parents[2]
sec = yaml.safe_load((root / "secrets.yaml").read_text())
ssid, pw = str(sec["wifi_ssid"]).encode(), str(sec["wifi_password"]).encode()
if not (0 < len(ssid) <= 32 and len(pw) <= 64):
    sys.exit("Wi-Fi name or password has a length the firmware cannot store")
arr = lambda b: ", ".join(f"0x{c:02x}" for c in b + b"\0")
out = root / "tests" / "device" / "wifi_seed.gen.h"
out.write_text(
    "// GENERATED from secrets.yaml by gen_wifi_seed.py. Contains the Wi-Fi password: never commit, never print.\n"
    "#pragma once\n"
    f"static const char WIFI_SEED_SSID[] = {{{arr(ssid)}}};\n"
    f"static const char WIFI_SEED_PASSWORD[] = {{{arr(pw)}}};\n"
)
out.chmod(0o600)
print(f"wrote {out.relative_to(root)}: network name of {len(ssid)} characters, password of {len(pw)}")
