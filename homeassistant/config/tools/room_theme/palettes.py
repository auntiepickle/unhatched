#!/usr/bin/env python3
"""Print {"n": songs, "palettes": {"<stem>": [[r,g,b] 0-255, ...]}} from /config/www/hatch/themes/manifest.json
for sensor.hatch_theme_palettes (Room Theme). Keys are file stems so Playtime card names (.wav) and HA files (.flac)
both match. Colours are re-checked here: red/orange (hue < 40 or > 340, saturation > 0.15) becomes pink."""
import colorsys, json, os
M = '/config/www/hatch/themes/manifest.json'
out = {}
try:
    items = json.load(open(M)).get('items', [])
except Exception:
    items = []
for it in items:
    stem = os.path.splitext(os.path.basename(str(it.get('file', ''))))[0]
    pal = []
    for c in it.get('palette') or []:
        try:
            r, g, b = (min(max(float(v), 0.0), 1.0) for v in c[:3])
        except Exception:
            continue
        h, s, v = colorsys.rgb_to_hsv(r, g, b)
        if s > 0.15 and (h * 360 < 40 or h * 360 > 340):
            r, g, b = 1.0, 0.39, 0.67
        pal.append([round(r * 255), round(g * 255), round(b * 255)])
    if stem and pal:
        out[stem] = pal[:4]
print(json.dumps({'n': len(out), 'palettes': out}, separators=(',', ':')))
