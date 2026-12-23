#!/usr/bin/env python3
"""Keeps what a Hatch is set to and puts it back.   unitstate.py save|diff|back http://<address> before.json
Reads and writes only the controls below, one after the other. Nothing here touches Wi-Fi, playlists or the card."""
import json, sys, time, urllib.parse, urllib.request
KEEP = {"number": ["Volume", "Bedtime Volume", "Clock Brightness", "Story Light Depth", "Sleep Timer"],
        "switch": ["Schedule", "Story Light", "Sleep Timer Light", "Ring At Night", "Morning Light", "Child Lock", "Clock Display"],
        "select": ["Display", "Bedtime Sound", "Ring Tap Action", "Ring Double Tap Action", "Ring Triple Tap Action", "Ring Hold Action",
                   "Nightlight Button Action", "Connect Button Action", "Sound"],
        "text": ["Time Zone", "Bedtime Light", "Wake Light", "Display Text"], "time": ["Bedtime", "Wake Time"], "light": ["Light"]}
WRITE = {"number": "value", "select": "option", "text": "value", "time": "value"}
what, base, path = sys.argv[1:]; base = base.rstrip("/")
def ask(way, method="GET"):
    r = urllib.request.Request(base + "/" + way, method=method, data=b"" if method == "POST" else None)
    with urllib.request.urlopen(r, timeout=8) as a: return a.read()
def now():
    out = {}
    for kind, names in KEEP.items():
        for n in names:
            try: s = json.loads(ask(f"{kind}/{urllib.parse.quote(n)}"))
            except urllib.error.HTTPError as e:
                if e.code != 404: raise
                continue                                  # an older firmware without it
            out[f"{kind}/{n}"] = {k: s.get(k) for k in ("state", "brightness", "color_mode", "color", "effect")} if kind == "light" else s.get("value")
            time.sleep(.1)
    return out
def same(a, b):      # a light that was off: only that it is off; its last level is not brought back, that would light the room
    return a == b or (isinstance(a, dict) and isinstance(b, dict) and a.get("state") == b.get("state") == "OFF")
def put(key, v):
    kind, n = key.split("/", 1); way = f"{kind}/{urllib.parse.quote(n)}/"
    if kind == "switch": way += "turn_on" if v else "turn_off"
    elif kind == "light":
        c = v.get("color") or {}
        q = {"brightness": v.get("brightness") or 1, "effect": v.get("effect") or "None"} | ({"white_value": 255} if v.get("color_mode") == "white" else {k: c.get(k, 0) for k in "rgb"})
        if v["state"] != "ON": way += "turn_off"
        else: way += "turn_on?" + urllib.parse.urlencode(q)
    else: way += "set?" + urllib.parse.urlencode({WRITE[kind]: v}, quote_via=urllib.parse.quote)
    ask(way, "POST"); time.sleep(.3)
if what == "save": json.dump(now(), open(path, "w"), indent=1); print("kept", path)
else:
    was, is_ = json.load(open(path)), now(); other = [k for k in was if not same(was[k], is_.get(k))]
    for k in other: print(f"{k}: was {json.dumps(was[k])}, is {json.dumps(is_.get(k))}")
    if what == "back" and other:
        # What plays and the light last: a sound that starts must find the right volume, and starting it may change neither.
        for k in sorted(other, key=lambda k: (k == "light/Light", k == "select/Sound", k)): put(k, was[k])
        time.sleep(1.5); is_ = now(); left = [k for k in was if not same(was[k], is_.get(k))]
        print("put back, all as before" if not left else "STILL DIFFERENT: " + ", ".join(left)); sys.exit(bool(left))
    elif not other: print("all as before")
