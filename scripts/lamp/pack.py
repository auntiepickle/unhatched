#!/usr/bin/env python3
"""Packs the rendered lamp (lamp.json and six WebP layers) into the one file the device serves at /lamp.
   python3 scripts/lamp/pack.py <folder with the render>
Layout: 4 bytes little-endian length of the JSON, the JSON, then the pictures one after another ("files": name -> offset
from the end of the JSON, length). The page asks for /lamp?v=<LAMP_VERSION>; the browser keeps the answer for a year, so
LAMP_VERSION in www/hatch-config.js has to change with the file. tests/webui/run.py checks that."""
import hashlib, json, pathlib, struct, sys
src, root = pathlib.Path(sys.argv[1]), pathlib.Path(__file__).resolve().parents[2]
d = json.loads((src / "lamp.json").read_text())
blob, files = b"", {}
for name, layer in d["layers"].items():
    b = (src / layer["file"]).read_bytes()
    files[name] = [len(blob), len(b)]
    blob += b
head = json.dumps({"canvas": d["canvas"], "box": d["lamp_box"], "centre": d["centre"], "pTop": d["band"]["p_top"], "pBottom": d["band"]["p_bottom"],
                   "rings": [[r[k] for k in "pabhe"] for r in d["rings"]], "files": files}, separators=(",", ":")).encode()
out = struct.pack("<I", len(head)) + head + blob
(root / "components/hatch_rest/lamp.pack").write_bytes(out)
print(len(out), "bytes, LAMP_VERSION", hashlib.sha256(out).hexdigest()[:8])
