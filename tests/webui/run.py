#!/usr/bin/env python3
"""Tests www/hatch-config.js in headless Chromium against harness.html, a stand-in for the device that sends and
accepts what ESPHome 2026.7.4's web server does (exact entity names, brightness 0..255, "HH:MM:SS", events that carry
only what changed). Nothing here talks to a device.   python3 tests/webui/run.py [--shots DIR]"""
import functools, html, http.server, pathlib, re, subprocess, sys, tempfile, threading, urllib.parse

ROOT = pathlib.Path(__file__).resolve().parents[2]
class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(ROOT)))
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_port}/tests/webui/harness.html"

def chromium(args, url):
    with tempfile.TemporaryDirectory() as prof:
        return subprocess.run(["chromium", "--headless", "--disable-gpu", "--no-first-run", f"--user-data-dir={prof}",
            "--window-size=390,844", "--virtual-time-budget=20000", *args, url], capture_output=True, text=True, timeout=90).stdout

def page(**p):
    out = chromium(["--dump-dom"], BASE + "#" + urllib.parse.quote(urllib.parse.urlencode({"mod": 1, "log": 1, **p}, quote_via=urllib.parse.quote)))
    m = re.search(r'<pre id="harness-log">(.*?)</pre>', out, re.S)
    return html.unescape(m.group(1)) if m else "(no log)"

# name, parameters, what must appear, what must not
SETTINGS = "sel:[aria-label=Settings]"
SOUNDS = "sel:.what"
CASES = [
  ("home, fresh unit", {}, ["Hatch Rest", "Volume", "Bedtime", "Water", "Set a bedtime"], ["Connecting to your"]),
  ("pick a sound, library stays", {"steps": SOUNDS + "|text:Basics|text:Water|wait:300"},
     ["POST /select/Sound/set?option=Water -> 200", "Nature", "Turn the sound off"], []),
  ("play button plays and stops", {"steps": "sel:.play|wait:400|sel:.play|wait:400"},
     ["set?option=Water -> 200", "set?option=Off -> 200"], []),
  ("search keeps the field while events arrive", {"steps": SOUNDS + "|type:input[type=search]=thunder|sse:sensor-uptime|wait:200|focusinfo:"},
     ['FOCUS: INPUT[Search sounds] value="thunder"', "Thunderstorm"], ["Dishwasher"]),
  ("light at 15 %", {"light": "rgb"}, ["15%"], ["3800%"]),
  ("lamp tapped", {"light": "rgb", "steps": "sel:.tap|wait:300"}, ["POST /light/Light/turn_off -> 200", "Off"], []),
  ("brightness slider sends once", {"light": "rgb", "steps": "type:.bright=60|wait:300"}, ["turn_on?brightness=153 -> 200", "60%", "total requests 1"], []),
  ("more colours and effects", {"light": "white", "steps": "sel:[aria-label^=More]|wait:200"}, ["Moves with sound", "Lilac"], []),
  ("warm white", {"light": "rgb", "steps": "sel:[aria-label=\"Warm White\"]|wait:200"}, ["turn_on?white_value=255 -> 200"], []),
  ("bedtime scene, no volume 0", {"steps": "text:Bedtime|wait:1500"},
     ["POST /number/Volume/set?value=25 -> 200", "r=255&g=77&b=140", "POST /switch/Clock%20Display/turn_off -> 200"], ["value=0 "]),
  ("schedule times", {"steps": "sel:.night|count:input[type=time]|type:input[aria-label=Bedtime]=20:05"},
     ["COUNT input[type=time] 2", "POST /time/Bedtime/set?value=20:05:00 -> 200", "Wake-up time", "Bedtime sound", "The schedule is off"], []),
  ("slide through the day", {"steps": "sel:.night|has:Bedtime and wake-up|wait:300|type:[aria-label=\"Slide through the day\"]=1170|wait:200"},
     ["Bedtime: the light turns dim pink", "Water starts"], []),
  ("update check failed", {"steps": SETTINGS + "|has:Updates and device"}, ["Could not check for a newer version", "Installed: 0.1.1-alpha.4"], ["newest version"]),
  ("no update", {"upd": "none", "steps": SETTINGS + "|has:Updates and device"}, ["This is the newest version"], []),
  ("update ready, install", {"upd": "avail", "steps": SETTINGS + "|has:Updates and device|text:Install it now|wait:300"},
     ["POST /update/Firmware/install -> 200", "Do not unplug"], []),
  ("update, unit comes back", {"upd": "avail", "steps": SETTINGS + "|has:Updates and device|text:Install it now|sse:drop|wait:4000"},
     ["The Hatch has restarted"], ["Do not unplug"]),
  ("command fails", {"api": "fail", "steps": "text:Bedtime|textof:#hatch-toast"}, ["did not reach the Hatch"], []),
  ("connection lost", {"steps": "sse:drop|wait:300"}, ["Can't reach the Hatch"], []),
  ("nothing heard yet", {"s": "empty"}, ["Connecting to your Hatch"], ["Volume"]),
  ("Spotify ready", {"steps": SETTINGS + "|has:Spotify and memory card"}, ['pick "Hatch in the app"', "Ready"], ["Bridge"]),
  ("Wi-Fi", {"steps": SETTINGS + "|has:Wi-Fi"}, ["Signal: good", "Hatch-Rest Fallback"], ["SSID", "Scan"]),
  ("buttons", {"steps": SETTINGS + "|text:Buttons"}, ["Next light colour"], ["GPIO", "YAML"]),
  ("scene editor", {"steps": SETTINGS + "|has:Scenes|text:Edit|wait:200"}, ["Clock face", "Edit Scene"], []),
  ("time zone from the phone", {"steps": "text:Use this phone's time zone|wait:300"}, ["POST /text/Time%20Zone/set?value=", "-> 200"], ["Is the clock right"]),
  ("back to the lamp", {"steps": SETTINGS + "|text:Back|wait:200"}, ["Set a bedtime"], ["Updates and device"]),
  ("memory card", {"steps": SETTINGS + "|has:Spotify and memory card|text:Look at the files|wait:300"}, ["Rest_Sounds"], ["System Volume Information"]),
]
bad = 0
for name, params, want, never in CASES:
    log = page(**params)
    missing = [w for w in want if w not in log]
    present = [n for n in never + ["JS ERROR", "UNHANDLED", "STEP FAILED", "STEP ERROR", "undefined", "NaN"] if n in log]
    print(("ok    " if not missing and not present else "FAIL  ") + name)
    if missing or present:
        bad += 1
        print("      missing:", missing, "| must not appear:", present)
        print("\n".join("      | " + l for l in log.splitlines() if l.strip())[:2200])
if "--shots" in sys.argv:
    out = pathlib.Path(sys.argv[sys.argv.index("--shots") + 1]); out.mkdir(parents=True, exist_ok=True)
    tz = "text:Use this phone's time zone|wait:300"
    for name, steps, extra in [("home", tz + "|text:Bedtime|wait:2600", {"light": "rgb"}), ("home-off", tz, {}), ("first-open", "", {"light": "white"}),
                               ("sounds", SOUNDS + "|text:Basics|text:Water|wait:300", {}), ("schedule", tz + "|sel:.night|has:Bedtime and wake-up|wait:300|type:[aria-label=\"Slide through the day\"]=1170", {}),
                               ("settings", SETTINGS, {}), ("update", SETTINGS + "|has:Updates and device", {"upd": "avail"}), ("light", tz + "|sel:[aria-label^=More]", {"light": "rgb"})]:
        chromium([f"--screenshot={out / (name + '.png')}"], BASE + "#" + urllib.parse.quote(urllib.parse.urlencode({"mod": 1, "steps": steps, **extra}, quote_via=urllib.parse.quote)))
print(f"{len(CASES) - bad} of {len(CASES)} pass")
sys.exit(1 if bad else 0)
