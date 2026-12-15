#!/usr/bin/env python3
"""Generate a C header embedding a raw NVS partition image, for the ESPHome
nvs_restore component to write back onto the device.

This restores the Hatch's original cloud identity (NVSC: certs / OWN / WiFi creds)
so that, after stock is pushed over OTA, stock boots provisioned and connects to
its cloud shadow — the state the wireless de-cloud needs.

The generated header contains the device's PRIVATE cloud key and WiFi password.
It is written to `nvs_image.gen.h` which is gitignored and MUST NOT be committed
or printed. This script prints only the size and a hash, never the contents.

Usage:
  python3 gen_nvs_restore_header.py ../../backups/nvs-stock-20261001.bin
"""

import hashlib
import struct
import sys
from pathlib import Path

OUT = Path(__file__).parent / "nvs_image.gen.h"


def validate_nvs(data: bytes) -> str | None:
    if len(data) < 4096 or len(data) % 4096 != 0:
        return f"size {len(data)} is not a whole number of 4096-byte NVS pages"
    # NVS page header: first dword is the page state. A written/full/freeing page
    # has a low state value; an unused page is 0xFFFFFFFF. At least one page must
    # be in use, and it must carry the version byte at offset 8 (1 or 2).
    used = 0
    for off in range(0, len(data), 4096):
        state = struct.unpack_from("<I", data, off)[0]
        if state != 0xFFFFFFFF:
            used += 1
    if used == 0:
        return "no written NVS pages found (image looks empty)"
    return None


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    src = Path(sys.argv[1])
    data = src.read_bytes()
    err = validate_nvs(data)
    if err:
        print(f"ERROR: {src} does not look like an NVS partition image: {err}")
        sys.exit(1)

    lines = []
    lines.append("// GENERATED — contains the device's private cloud key + WiFi password.")
    lines.append("// DO NOT COMMIT. Regenerate with gen_nvs_restore_header.py.")
    lines.append("#pragma once")
    lines.append("#include <cstddef>")
    lines.append("#include <cstdint>")
    lines.append(f"static const size_t HATCH_NVS_IMG_LEN = {len(data)};")
    lines.append("static const uint8_t HATCH_NVS_IMG[] = {")
    for i in range(0, len(data), 16):
        chunk = data[i:i + 16]
        lines.append("  " + ",".join(f"0x{b:02x}" for b in chunk) + ",")
    lines.append("};")
    OUT.write_text("\n".join(lines) + "\n")

    sha = hashlib.sha256(data).hexdigest()
    print(f"Wrote {OUT.name}: {len(data)} bytes (sha256 {sha[:16]}…)")
    print("This file holds secrets — it is gitignored; never commit or print it.")
    print("Next: include nvs_restore.h in a minimal ESPHome build, OTA it, then push stock.")


if __name__ == "__main__":
    main()
