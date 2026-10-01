#!/usr/bin/env python3
"""After an esptool command run with --baud N (N != 115200) and --after no-reset, the stub loader keeps
listening at N, but every new esptool session syncs at 115200 and fails with "No serial data received".
This sends the stub a CHANGE_BAUDRATE back to 115200.  Usage: stub-baud-reset.py [/dev/ttyUSB0] [current_baud]"""
import serial, struct, sys, time
port = sys.argv[1] if len(sys.argv) > 1 else '/dev/ttyUSB0'
cur = int(sys.argv[2]) if len(sys.argv) > 2 else 460800
slip = lambda b: b'\xc0' + b.replace(b'\xdb', b'\xdb\xdd').replace(b'\xc0', b'\xdb\xdc') + b'\xc0'
s = serial.Serial(port, cur, timeout=0.5); s.reset_input_buffer()
s.write(slip(struct.pack('<BBHI', 0, 0x0F, 8, 0) + struct.pack('<II', 115200, cur))); time.sleep(0.2)
r = s.read(32); s.close()
print("stub baud reset:", "ok" if r.startswith(b'\xc0\x01\x0f') else f"no/odd reply {r.hex()}")
