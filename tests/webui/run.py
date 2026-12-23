#!/usr/bin/env python3
"""Tests www/hatch-config.js in headless Chromium against harness.html, a stand-in for the device that sends and
accepts what ESPHome 2026.7.4's web server does (exact entity names, brightness 0..255, "HH:MM:SS", events that carry
only what changed). Nothing here talks to a device.   python3 tests/webui/run.py [--part=1/3] [--shots DIR]"""
import functools, hashlib, html, http.server, pathlib, re, subprocess, sys, tempfile, threading, urllib.parse

ROOT = pathlib.Path(__file__).resolve().parents[2]
class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(ROOT)))
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_port}/tests/webui/harness.html"

def chromium(args, url):
    with tempfile.TemporaryDirectory() as prof:
        return subprocess.run(["chromium", "--headless", "--disable-gpu", "--no-first-run", f"--user-data-dir={prof}",
            "--window-size=390,844", "--virtual-time-budget=40000", *args, url], capture_output=True, text=True, timeout=90).stdout

def page(**p):
    out = chromium(["--dump-dom"], BASE + "#" + urllib.parse.quote(urllib.parse.urlencode({"mod": 1, "log": 1, **p}, quote_via=urllib.parse.quote)))
    m = re.search(r'<pre id="harness-log">(.*?)</pre>', out, re.S)
    return html.unescape(m.group(1)) if m else "(no log)"

# name, parameters, what must appear, what must not
SETTINGS = "sel:[aria-label^=Settings]"
SOUNDS = "sel:.what"
ZONE = "sel:.notice button|wait:300"
SCENES, SOUND, CLOCK, MORE = (f"sel:[data-tab={t}]" for t in ("scenes", "sound", "clock", "more"))      # the quick controls over the lamp
PASSWORD, NAME, SECRET = SETTINGS + "|wait:300|has:Password|wait:300", '.login [aria-label="Name"]', '.login [aria-label="Password"]'
DARK = f"{CLOCK}|sel:[aria-label=\"Turn the clock off\"]|wait:1500"      # the clock off
DEVICE = SETTINGS + "|has:Updates and restart"
LISTS = SOUNDS + "|text:Playlists|has:Add or remove playlists"
CASES = [
  ("home, fresh unit", {}, ["Water", "Set the Hatch's clock to", "Not playing", "Light", "Sound", "Scenes", "More", "Full screen"], ["Connecting to your", "Bedtime is off"]),
  ("the quick tabs", {"light": "rgb", "steps": f"{ZONE}|textof:.panel|{SOUND}|textof:.panel|{CLOCK}|textof:.panel|{SCENES}|textof:.panel|{MORE}|textof:.panel"},
     ["15%", "All sounds", "Sleep timer", "White Noise", "Night Light", "All Off", "Schedule\\nOff", "All faces\\nTime\\nSleepy", "50%", "Buttons\\nWhat they do", "Settings"], ["Demo", "STEP"]),
  ("a quick sound plays, and its row stays put", {"steps": f"{ZONE}|{SOUND}|text:Rain|wait:900|count:.quick[data-pane=sound] [aria-pressed=true]|textof:.quick [data-sound]|textof:.what"}, ["set?option=Rain -> 200", "COUNT .quick[data-pane=sound] [aria-pressed=true] 1", '.quick [data-sound] "Water"', "Volume 40%"], []),
  ("home, clock set", {"steps": f"{ZONE}|{MORE}"}, ["POST /text/Time%20Zone/set?value=", "-> 200", "Schedule", "Done. The Hatch's clock"], ["Set the Hatch's clock to"]),
  ("pick a sound, library stays", {"steps": SOUNDS + "|text:Basics|text:Water|wait:300"}, ["POST /select/Sound/set?option=Water -> 200", "Nature", "Ocean", "Stop"], []),
  ("play button plays and stops", {"steps": "sel:.play|wait:900|sel:.play|wait:400"}, ["set?option=Water -> 200", "POST /button/Stop%20Sound/press -> 200"], ["set?option=Off"]),
  ("play button, older firmware", {"old": 1, "steps": "sel:.play|wait:900|sel:.play|wait:400"}, ["set?option=Water -> 200", "set?option=Off -> 200"], ["Stop%20Sound"]),
  ("two taps on Stop count once", {"steps": "sel:.play|wait:900|sel:.play|sel:.play|wait:900"}, ["Stop%20Sound/press -> 200", "total requests 2", "Not playing"], []),
  ("Spotify can be stopped", {"np": "spotify|A Song - Someone", "steps": "textof:.what|sel:.play|wait:400|textof:.what"}, ['A Song - Someone', "From Spotify", "Stop%20Sound/press -> 200", "Not playing"], []),
  ("Spotify, older firmware", {"old": 1, "np": "spotify|", "steps": SCENES + "|text:All Off|wait:1500|textof:#hatch-say"}, ["Music", "Spotify is still playing"], ["Stop%20Sound"]),
  ("a story from the card", {"np": "card|RestMini_Sounds/FiveLittleMonkeys_20210218.mp3|0.0|"}, ["Five Little Monkeys"], ["mp3", "|0.0", "2021"]),
  ("search keeps the field while events arrive", {"steps": SOUNDS + "|type:input[type=search]=thunder|sse:sensor-uptime|wait:200|focusinfo:"},
     ['FOCUS: INPUT[Search sounds] value="thunder"', "Thunderstorm"], ["Dishwasher"]),
  ("light at 15 %", {"light": "rgb"}, ["15%"], ["3800%"]),
  ("the light button", {"light": "rgb", "steps": "sel:.power|wait:300|textof:.bright ~ output"}, ["POST /light/Light/turn_off -> 200", 'output "Off"'], []),
  ("a tap on the lamp never switches anything", {"light": "rgb", "steps": "sel:.tap|wait:900|count:.at-rest|sel:.tap|wait:900|count:.at-rest"}, ["COUNT .at-rest 1", "COUNT .at-rest 0", "total requests 0"], []),
  ("the light in a dark room", {"steps": SCENES + "|text:All Off|wait:900|sel:.clock|sel:[aria-label=\"Turn the clock off\"]|wait:300|sel:[data-tab=light]|sel:.power|wait:300|textof:.bright ~ output"},
     ["Clock%20Display/turn_off", "turn_on?brightness=38&transition=1 -> 200", '"15%"'], []),
  ("brightness slider sends once", {"light": "rgb", "steps": "type:.bright=60|wait:300"}, ["turn_on?brightness=153 -> 200", "60%", "total requests 1"], []),
  ("more colors and effects", {"light": "white", "steps": "sel:[aria-label^=More]|wait:200"}, ["Moves with sound", "Lilac", "Your own", "Brightness"], []),
  ("the chosen color is marked", {"light": "rgb", "steps": "sel:[aria-label=Seafoam]|wait:300|textof:.home [aria-pressed=true]|count:.colours [aria-pressed=true]"}, ["COUNT .colours [aria-pressed=true] 1"], []),
  ("warm white", {"light": "rgb", "steps": "sel:[aria-label=\"Warm White\"]|wait:200"}, ["turn_on?white_value=255 -> 200"], []),
  ("bedtime scene is the schedule's bedtime", {"steps": SCENES + "|sel:[data-scene=Bedtime]|wait:1500|textof:.what|count:.scenes [aria-pressed=true]"},
     ["POST /button/Start%20Bedtime/press -> 200", "Volume 25%", "COUNT .scenes [aria-pressed=true] 1"], ["value=0 ", "/light/"]),
  ("Night Light leaves the sound alone", {"steps": SCENES + "|sel:.play|wait:600|text:Night Light|wait:900|textof:.what"}, ["turn_on?brightness=13&white_value=255", "Volume 40%", "total requests 2"], []),
  ("schedule: moving the bedtime turns it on", {"steps": ZONE + "|sel:.night|count:input[type=time]|type:input[aria-label=Bedtime]=20:05|blur:|wait:900|textof:#hatch-say"},
     ["COUNT input[type=time] 2", "POST /time/Bedtime/set?value=20:05:00 -> 200", "Schedule/turn_on -> 200", "Wake-up time", "Bedtime sound", "Bedtime volume"], ["The schedule is off"]),
  ("slide through the day", {"steps": ZONE + "|sel:.night|has:Run this schedule|wait:300|type:[aria-label=\"Slide through the day\"]=1170|wait:200"},
     ["Bedtime: the light turns dim pink", "Water starts at 25%"], []),
  ("update check failed", {"steps": DEVICE + "|sel:.page summary"}, ["No answer about updates yet", "Installed: 0.1.1-alpha.4", "it was plugged in (power-on event)"], ["No newer version"]),
  ("no update", {"upd": "none", "steps": DEVICE}, ["No newer version"], []),
  ("update ready, install", {"upd": "avail", "steps": DEVICE + "|text:Install it now|wait:300"}, ["POST /update/Firmware/install -> 200", "Keep the Hatch plugged in", "Update"], ["Restart the Hatch"]),
  ("update asks twice while a sound plays", {"upd": "avail", "steps": "sel:.play|wait:600|" + DEVICE + "|text:Install it now|wait:300"}, ["Tap again to install"], ["Firmware/install"]),
  ("update, unit comes back", {"upd": "avail", "steps": DEVICE + "|text:Install it now|sse:updated|sse:drop|wait:4000"}, ["PAGE LOADED AGAIN", "Updated to version 0.1.1-alpha.5"], ["Installing."]),
  ("update, connection drops only", {"upd": "avail", "steps": DEVICE + "|text:Install it now|sse:drop|wait:4000"}, ["Installing."], ["Updated to version"]),
  ("update fails", {"upd": "fails", "steps": DEVICE + "|text:Install it now|wait:1800"}, ["The update didn't go through. The Hatch still runs version 0.1.1-alpha.4", "Install it now"], ["Installing."]),
  ("command fails", {"api": "fail", "steps": SCENES + "|has:Bedtime|textof:#hatch-say|" + SOUND + "|type:.vol=80|wait:300|textof:.vol ~ output"}, ["The Hatch didn't get that", '"40%"'], []),
  ("command gets no answer", {"api": "hang", "steps": "sel:.play|textof:.what|wait:6500|textof:#hatch-say|textof:.what"}, ["Volume 40%", "The Hatch isn't answering", "Not playing"], []),
  ("connection lost", {"steps": "sse:drop|wait:300"}, ["Can't reach the Hatch"], []),
  ("nothing heard yet", {"s": "empty"}, ["Connecting to your Hatch"], ["Volume"]),
  ("Spotify ready", {"steps": SETTINGS + "|has:Spotify, memory card"}, ['pick "Hatch in the app"', "Ready"], ["Bridge", "idle"]),
  ("Wi-Fi", {"steps": SETTINGS + "|has:Wi-Fi"}, ["Signal: good", "like hatch-rest-1a2b3c"], ["SSID", "Scan"]),
  ("buttons, older firmware", {"old": 1, "steps": SETTINGS + "|text:Buttons"}, ["Changes the light to the next color"], ["GPIO", "YAML", "colour", "Double tap"]),
  ("buttons", {"steps": SETTINGS + "|text:Buttons|textof:.body"}, ["The ring on top", "Double tap", "Hold for a second", "Two arrows", "only a single tap works", "comes back. Spotify goes on"], ["STEP FAILED", "GPIO", "colour", "undefined", "silly noise comes from"]),
  ("what a double tap does", {"steps": SETTINGS + "|text:Buttons|type:[aria-label=\"Double tap\"]=Start Bedtime|wait:400|textof:.body|has:All of these at night|wait:400|textof:.body"},
     ["POST /select/Ring%20Double%20Tap%20Action/set?option=Start%20Bedtime -> 200", "does what the schedule does at bedtime", "Ring%20At%20Night/turn_on -> 200", "A small hand"], ["STEP FAILED"]),
  ("every button has its own setting", {"steps": SETTINGS + "|text:Buttons|" + "|".join(f'type:[aria-label=\"{n}\"]=Everything Off' for n in ("Tap", "Triple tap", "Hold for a second", "Night light", "Two arrows")) + "|wait:300"},
     [f"POST /select/{n}%20Action/set?option=Everything%20Off -> 200" for n in ("Ring%20Tap", "Ring%20Triple%20Tap", "Ring%20Hold", "Nightlight%20Button", "Connect%20Button")], ["STEP FAILED"]),
  ("a tap on the clock, full screen", {"light": "rgb", "steps": f"{ZONE}|sel:.view|wait:900|count:.at-rest|sel:.clock|wait:600|count:.at-rest|textof:.tabs [aria-pressed=true]|textof:.faces|sel:.clock|wait:900|count:.at-rest|sel:.tap|wait:600|textof:.tabs [aria-pressed=true]"},
     ["COUNT .at-rest 1", "COUNT .at-rest 0", 'TEXT .tabs [aria-pressed=true] "Clock"', "All faces", 'TEXT .tabs [aria-pressed=true] "Light"'], ["STEP FAILED"]),
  ("a tap on the clock beside other controls", {"steps": f"{ZONE}|{SOUND}|sel:.clock|wait:300|textof:.tabs [aria-pressed=true]|count:.at-rest"}, ['"Clock"', "COUNT .at-rest 0"], ["STEP FAILED"]),
  ("the clock's quick controls", {"steps": f"{ZONE}|{CLOCK}|sel:[data-pane=clock] [aria-label=\"Clock brightness down\"]|wait:900|sel:[data-face=Moon]|wait:400|sel:[aria-label=\"Turn the clock off\"]|wait:900|textof:.dim ~ output|count:.faces [aria-pressed=true]|sel:[data-face=Fish]|wait:500|textof:.dim ~ output"},
     ["Clock%20Brightness/set?value=45 -> 200", "Display/set?option=Moon -> 200", "Clock%20Display/turn_off -> 200", 'output "Off"', "COUNT .faces [aria-pressed=true] 0", "Display/set?option=Fish -> 200", "Clock%20Display/turn_on -> 200", 'output "45%"'], ["STEP FAILED"]),
  ("the clock's quick controls, older firmware", {"old": 1, "steps": f"{ZONE}|{CLOCK}|textof:.dim ~ output|sel:[data-face=Moon]|wait:400"}, ['output "On"', "Display/set?option=Moon -> 200"], ["STEP FAILED", "Clock%20Brightness"]),
  ("scene editor", {"steps": SETTINGS + "|has:Scenes|has:Night Light|wait:200"}, ["Edit scene", "Leave as it is", "Clock"], []),
  ("All Off with the light turned on", {"steps": SETTINGS + "|has:Scenes|has:All Off|text:On|wait:200|text:Try it|wait:900"}, ["turn_on?brightness=77&r=255&g=77&b=140", "Edit scene"], []),
  ("two scenes saved stay two", {"light": "rgb", "steps": SCENES + "|sel:.new|text:Save|wait:200|sel:.new|text:Save|wait:200"}, ["My scene", "My scene 2"], ["STEP"]),
  ("a scene is deleted after asking twice", {"light": "rgb", "steps": "sel:.new|text:Save|wait:200|" + SETTINGS + "|has:Scenes|has:My scene|text:Delete scene|wait:400|text:Tap again to delete|wait:200"}, ["Tap a scene to edit it"], ["My scene"]),
  ("the place is kept while events arrive", {"steps": SETTINGS + "|focus:.line:nth-child(5)|sse:sensor-uptime|sse:text-echo|wait:300|focusinfo:"}, ["FOCUS: BUTTON", "Wi-Fi"], ["FOCUS: BODY"]),
  ("back to the lamp", {"steps": f"{ZONE}|{MORE}|has:Settings|sel:[aria-label=Back]|wait:200"}, ["Wi-Fi, updates", "Full screen"], ["Updates and restart"]),
  ("Stop while a scene is being sent", {"lag": 700, "steps": SCENES + "|text:Nap|sel:.play|wait:4000|textof:.what"}, ["Stop%20Sound/press", "Not playing"], ["option=Rain"]),
  ("a second scene wins over the first", {"lag": 700, "light": "rgb", "steps": SCENES + "|text:Wake Up|text:All Off|wait:5000|sel:[data-tab=light]|textof:.bright ~ output|count:.scenes [aria-pressed=true]"},
     ["turn_off?transition=3 -> 200", 'output "Off"', "COUNT .scenes [aria-pressed=true] 1"], ["Clock%20Display"]),
  ("the light button while a scene is being sent", {"lag": 700, "steps": SCENES + "|text:Nap|sel:.power|wait:4000"}, ["option=Rain", "turn_off -> 200"], ["r=180"]),
  ("away from the scene editor and back", {"steps": "sel:.play|wait:600|" + SETTINGS + "|has:Scenes|has:Night Light|type:input.field=Owl light|blur:|sel:.playing button|wait:300|textof:.page h1|sel:[aria-label=Back]|wait:300|focus:input.field|focusinfo:"},
     ['"Sounds"', "Edit scene", 'value="Owl light"'], []),
  ("a double tap does not confirm", {"steps": DEVICE + "|text:Restart the Hatch|text:Tap again to restart|wait:300"}, ["Tap again to restart"], ["Restart/press"]),
  ("asking twice keeps the focus", {"steps": DEVICE + "|focus:[data-key=restart]|text:Restart the Hatch|focusinfo:|wait:400|text:Tap again to restart|wait:300"}, ['FOCUS: BUTTON value="" text="Tap again to restart"', "Restart/press -> 200"], []),
  ("schedule: soft light at wake-up", {"steps": ZONE + "|sel:.night|has:Run this schedule|has:Light at wake-up|wait:300|has:Light at wake-up|wait:300|textof:.body|sel:[aria-label=Back]|wait:300|type:[aria-label=\"Slide through the day\"]=390|wait:200|textof:.body"},
     ["Morning%20Light/turn_on -> 200", "comes up over a minute", "Warm White, 30%", "a soft white light comes up", "stays on until you turn it off"], ["STEP FAILED"]),
  ("schedule: a green light at wake-up", {"steps": ZONE + "|sel:.night|has:Run this schedule|has:Light at wake-up|wait:300|has:Light at wake-up|wait:300|text:Green|wait:300|count:.swatches [aria-pressed=true]|sel:[aria-label=Back]|wait:300|textof:.body"},
     ["POST /text/Wake%20Light/set?value=30%203cff50 -> 200", "Green, 30%", "a soft green light comes up", "COUNT .swatches [aria-pressed=true] 1"], ["STEP FAILED"]),
  ("schedule: no light at bedtime, and back", {"steps": ZONE + "|sel:.night|has:Run this schedule|has:Light at bedtime|wait:300|has:Light at bedtime|wait:300|textof:.body|sel:[aria-label=Back]|wait:300|type:[aria-label=\"Slide through the day\"]=1170|wait:200|textof:.body|has:Light at bedtime|wait:300|has:Light at bedtime|wait:300|textof:.body"},
     ["Bedtime%20Light/set?value=off%2015%20ff4d8c -> 200", "the room stays dark", "No light", "Bedtime: the light goes off, the clock goes dark", "Bedtime%20Light/set?value=15%20ff4d8c -> 200"], ["STEP FAILED"]),
  ("the bedtime light, one percent more, shown for a moment", {"light": "white", "steps": ZONE + "|sel:.night|has:Light at bedtime|wait:300|sel:.page [aria-label=\"Brightness up\"]|sel:.page [aria-label=\"Brightness up\"]|wait:900|text:Lavender|wait:400|text:Show it for a moment|wait:300|textof:.acts|wait:7000|textof:.acts"},
     ["Bedtime%20Light/set?value=17%20ff4d8c -> 200", "Bedtime%20Light/set?value=17%20b482ff -> 200", "turn_on?brightness=43&r=180&g=130&b=255&effect=None&transition=1 -> 200", "Stop showing it", "turn_on?brightness=77&white_value=255&effect=None&transition=1 -> 200", "Show it for a moment"], ["value=16", "STEP FAILED"]),
  ("a color, and the light turned off, right after plus: both stay", {"steps": ZONE + "|sel:.night|has:Light at bedtime|wait:300|sel:.page [aria-label=\"Brightness up\"]|text:Lavender|wait:900|sel:.page [aria-label=\"Brightness up\"]|has:Light at bedtime|wait:900|textof:.body"},
     ["set?value=15%20b482ff -> 200", "set?value=16%20b482ff -> 200", "set?value=off%2016%20b482ff -> 200", "set?value=off%2017%20b482ff -> 200", "the room stays dark"], ["16%20ff4d8c", "value=17%20", "STEP FAILED"]),
  ("plus on two sliders, one right after the other", {"light": "rgb", "steps": f"{ZONE}|sel:[aria-label=\"Brightness down\"]|{SOUND}|sel:[aria-label=\"Volume up\"]|wait:900|textof:.vol ~ output"},
     ["turn_on?brightness=38 -> 200", "POST /number/Volume/set?value=42 -> 200", 'output "42%"', "total requests 3"], ["STEP FAILED"]),
  ("minus, then the light off: it stays off", {"light": "rgb", "steps": f'{ZONE}|sel:[aria-label="Brightness down"]|sel:.power|wait:1500|textof:.bright ~ output'}, ["Light/turn_off -> 200", 'TEXT .bright ~ output "Off"'], ["turn_on", "STEP FAILED"]),
  ("minus, then the clock off: it stays off", {"steps": f'{ZONE}|{CLOCK}|sel:[aria-label="Clock brightness down"]|sel:[aria-label="Turn the clock off"]|wait:1500|textof:.dim ~ output'}, ["Clock%20Display/turn_off -> 200", 'TEXT .dim ~ output "Off"'], ["turn_on", "Clock%20Brightness", "STEP FAILED"]),
  ("minus, then the clock off while the Hatch is slow: it stays off", {"lag": 700, "steps": f'{ZONE}|wait:1500|{CLOCK}|sel:[aria-label="Clock brightness down"]|wait:1|sel:[aria-label="Turn the clock off"]|wait:3500|textof:.dim ~ output'},
     ["Clock%20Brightness/set?value=45 -> 200", "Clock%20Display/turn_off -> 200", 'TEXT .dim ~ output "Off"'], ["turn_on", "STEP FAILED"]),
  ("the bedtime light is shown, and the answer never comes: it still goes back", {"light": "white", "lag": 6500, "steps": ZONE + "|wait:7000|sel:.night|has:Light at bedtime|wait:300|text:Show it for a moment|wait:14000|textof:.acts"},
     ["turn_on?brightness=38&r=255&g=77&b=140&effect=None&transition=1 -> 200", "turn_on?brightness=77&white_value=255&effect=None&transition=1 -> 200"], ["STEP FAILED"]),
  ("the phone is locked while the bedtime light is shown", {"light": "white", "steps": ZONE + "|sel:.night|has:Light at bedtime|wait:300|text:Show it for a moment|wait:900|phone:locked|wait:300|textof:.acts"},
     ["turn_on?brightness=38&r=255&g=77&b=140&effect=None&transition=1 -> 200", "turn_on?brightness=77&white_value=255&effect=None&transition=1 -> 200", "Show it for a moment"], ["Stop showing it", "STEP FAILED"]),
  ("the bedtime scene has the schedule's light", {"steps": ZONE + "|sel:.night|has:Light at bedtime|wait:300|text:Seafoam|wait:300|sel:[aria-label=Back]|sel:[aria-label=Back]|" + SCENES + "|has:Bedtime|wait:1500|count:.colours [aria-label=Seafoam][aria-pressed=true]"}, ["POST /button/Start%20Bedtime/press -> 200", "COUNT .colours [aria-label=Seafoam][aria-pressed=true] 1"], ["STEP FAILED"]),
  ("schedule, older firmware", {"old": 1, "steps": ZONE + "|sel:.night|has:Run this schedule|has:Soft light|wait:300|textof:.body"}, ["Morning%20Light/turn_on -> 200", "the light turns dim pink", "a soft white light comes up"], ["Light at bedtime", "STEP FAILED"]),
  ("small steps for volume and brightness", {"light": "rgb", "steps": f"{ZONE}|sel:[aria-label=\"Brightness down\"]|sel:[aria-label=\"Brightness down\"]|wait:900|textof:.bright ~ output|{SOUND}|sel:[aria-label=\"Volume up\"]|wait:900|textof:.vol ~ output"},
     ["turn_on?brightness=33 -> 200", 'output "13%"', "POST /number/Volume/set?value=42 -> 200", 'output "42%"', "total requests 3"], ["STEP FAILED"]),
  ("steps stand while the Hatch reports something else", {"light": "rgb", "steps": f"{ZONE}|{SOUND}|sel:[aria-label=\"Volume up\"]|sse:number-volume|wait:150|textof:.vol ~ output|sel:[aria-label=\"Volume up\"]|wait:900|textof:.vol ~ output"}, ['output "42%"', "set?value=44 -> 200", 'output "44%"'], ['output "40%"', "STEP FAILED"]),
  ("steps end at the end", {"steps": f"{ZONE}|{SOUND}|type:.vol=99|wait:400|sel:[aria-label=\"Volume up\"]|sel:[aria-label=\"Volume up\"]|wait:900|textof:.vol ~ output"}, ["set?value=100 -> 200", 'output "100%"'], ["value=101", "STEP FAILED"]),
  ("holding a step goes on", {"steps": f"{ZONE}|{SOUND}|hold:[aria-label=\"Volume down\"]=1100|wait:900|textof:.vol ~ output"}, ["HELD", "POST /number/Volume/set?value="], ["set?value=38", "set?value=40", "STEP FAILED"]),
  ("the sleep timer", {"light": "rgb", "steps": f"{ZONE}|{SOUND}|sel:.play|wait:600|text:Sleep timer|wait:300|textof:.body|text:30 min|wait:300|textof:.body|has:Turn the light off|wait:300|textof:.body|sel:[aria-label=Back]|wait:300|textof:.quick .timer|textof:.what"},
     ["The sound and the light go off after", "POST /number/Sleep%20Timer/set?value=30 -> 200", "The sound and the light go off in 30 minutes.", "Stop the timer", "Sleep%20Timer%20Light/turn_off -> 200", "The sound goes off in 30 minutes.", "Off in 30 min"], ["STEP FAILED"]),
  ("the sleep timer, only the light on", {"light": "rgb", "steps": "sel:[aria-label^=More]|has:Sleep timer|text:1 hour|wait:300|textof:.body|sel:[aria-label=Back]|sel:[aria-label=Back]|wait:300|textof:.what|" + SOUND + "|has:Off in|text:Stop the timer|wait:300|textof:.body"},
     ["The light goes off in 60 minutes.", "Light off in 60 min", "Sleep%20Timer/set?value=0 -> 200", "The light goes off after"], ["STEP FAILED"]),
  ("no timer in older firmware", {"old": 1, "steps": f"{ZONE}|{SOUND}|textof:.panel|{SOUNDS}|textof:.body"}, ["All sounds"], ["Timer", "STEP FAILED"]),
  ("the clock's brightness", {"steps": f"{ZONE}|{SETTINGS}|has:Clock|sel:.page [aria-label=\"Brightness down\"]|wait:900|textof:.body"}, ["POST /number/Clock%20Brightness/set?value=45 -> 200", "45%"], ["STEP FAILED"]),
  ("night: Play starts at the bedtime volume", {"now": "22:00", "steps": ZONE + "|" + DARK + "|sel:.play|wait:900"},
     ["Volume/set?value=25 -> 200", "Sound/set?option=Water -> 200"], ["STEP FAILED"]),
  ("day: Play leaves the volume alone", {"now": "14:00", "steps": ZONE + "|" + DARK + "|sel:.play|wait:900"}, ["Sound/set?option=Water -> 200"], ["Volume/set", "STEP FAILED"]),
  ("night: Stop, tapped before the playlist has started", {"now": "22:00", "lag": 2000, "steps": f"{ZONE}|{DARK}|{SOUND}|sel:[data-list]|wait:200|sel:.play|wait:4000|textof:.what"},
     ["Volume/set?value=25 -> 200", "Stop%20Sound/press -> 200", "Not playing"], ["do=play", "STEP FAILED"]),
  ("night: All Off, tapped before the sound has started", {"now": "22:00", "lag": 2000, "steps": f"{ZONE}|{DARK}|sel:.play|wait:200|{SCENES}|text:All Off|wait:4000|textof:.what"},
     ["Volume/set?value=25 -> 200", "Not playing"], ["Sound/set?option=Water", "STEP FAILED"]),
  ("night: a scene of light alone leaves the sound that is starting", {"now": "22:00", "lag": 2000, "steps": f"{ZONE}|{DARK}|sel:.play|wait:200|{SCENES}|text:Night Light|wait:4000|textof:.what"},
     ["Volume/set?value=25 -> 200", "Sound/set?option=Water -> 200"], ["STEP FAILED"]),
  ("night: no sound when the volume could not be set", {"now": "22:00", "refuse": "/number/Volume", "steps": f"{ZONE}|{DARK}|sel:.play|wait:900|{SOUND}|sel:[data-list]|wait:4000|textof:.what"},
     ["Volume/set?value=25 -> 500", "Not playing"], ["Sound/set?option", "do=play", "STEP FAILED"]),
  ("schedule turned on after midnight", {"now": "00:30", "steps": ZONE + "|sel:.night|has:Run this schedule|wait:300|textof:#hatch-say"}, ["The next bedtime is at 7:30"], ["tomorrow"]),
  ("schedule turned on late in the evening", {"now": "21:00", "steps": ZONE + "|sel:.night|has:Run this schedule|wait:300|textof:#hatch-say"}, ["so this starts tomorrow"], ["The next bedtime"]),
  ("schedule: the page stays true while the wheels are open", {"now": "14:00", "steps": ZONE + "|wait:6000|sel:.night|type:input[aria-label=Bedtime]=20:30|wait:1200|textof:.day-top|type:input[aria-label=Bedtime]=20:45|wait:1500|count:#hatch-say.on|textof:.words|blur:|wait:300|textof:#hatch-say"},
     ["set?value=20:30:00 -> 200", "set?value=20:45:00 -> 200", "COUNT #hatch-say.on 0", "by itself until 8:45", "The schedule is on now: 8:45"], ["The schedule is off", "on now: 8:30"]),
  ("an install whose answer is lost is followed", {"upd": "avail", "late": 1, "steps": DEVICE + "|text:Install it now|wait:6500|has:Installing|sse:updated|sse:drop|wait:4000"}, ["PAGE LOADED AGAIN", "Updated to version 0.1.1-alpha.5"], []),
  ("an update that fails is told on every screen", {"upd": "fails", "steps": DEVICE + "|text:Install it now|sel:[aria-label=Back]|sel:[aria-label=Back]|wait:1500|textof:#hatch-say"}, ["TEXT #hatch-say \"The update didn't go through"], []),
  ("Sounds opens on Basics", {"ls": 'unhatched_recents=["Ocean","Rain"]', "steps": SOUNDS + "|textof:.one [aria-pressed=true]|text:Recently played|sel:.row:nth-child(2) button|wait:400|textof:.body .row"}, ['[aria-pressed=true] "Basics"', 'option=Rain -> 200', '.body .row "Ocean"'], []),
  ("a browser that keeps nothing says so", {"nostore": 1, "steps": "sel:.new|text:Save|wait:200|textof:#hatch-say"}, ["doesn't let the page save anything", "New scene"], []),
  ("a scene without a light leaves it alone", {"ls": 'unhatched_scenes=[{"name":"Just Rain","sound":"Rain","volume":20}]', "steps": SETTINGS + "|has:Scenes|textof:.scene:last-of-type|has:Just Rain|wait:200|textof:.chips [aria-pressed=true]|text:Try it|wait:900"},
     ['.chips [aria-pressed=true] "Leave as it is"', "option=Rain -> 200", "total requests 2"], ["/light/"]),
  ("at rest: only the lamp, what plays and Stop", {"rest": 1500, "light": "rgb", "steps": ZONE + "|sel:.play|wait:9000|count:.at-rest|textof:.home|sel:.play|wait:600|count:.at-rest|sel:.view|wait:300|count:.at-rest|textof:.panel"},
     ["COUNT .at-rest 1", '"Water\\nVolume 40%\\nControls"', "Stop%20Sound/press -> 200", "COUNT .at-rest 0", "Scenes"], []),
  ("full screen: what plays opens its volume, Full screen goes back", {"light": "rgb", "steps": f"{ZONE}|sel:.view|wait:900|count:.at-rest|sel:.what|wait:500|textof:.panel|sel:.view|wait:900|count:.at-rest|count:.page"}, ["COUNT .at-rest 1", "All sounds", "40%", "COUNT .page 0"], ["COUNT .at-rest 0", "STEP"]),
  ("the faces move", {"steps": f"{ZONE}|{SETTINGS}|has:Clock|text:Dot eater|wait:900"}, ["set?option=Pac-Man -> 200"], []),
  ("no rest before the clock is set", {"rest": 1500, "steps": "wait:9000|count:.at-rest"}, ["COUNT .at-rest 0", "Set the Hatch's clock to"], []),
  ("no rest while the Hatch is away", {"rest": 4000, "steps": ZONE + "|wait:1000|sse:gone|wait:9000|count:.at-rest"}, ["COUNT .at-rest 0", "Can't reach the Hatch"], []),
  ("the controls can stay", {"rest": 1500, "steps": ZONE + "|" + SETTINGS + "|has:Full screen after|sel:[aria-label=Back]|wait:9000|count:.at-rest"}, ["COUNT .at-rest 0"], []),
  ("playlists stand beside the sounds", {"steps": SOUNDS + "|text:Playlists|wait:300|textof:.body"}, ["Bedtime Stories", "Christmas Stories", "Quiet Piano", "Add or remove playlists"], ["Hatch: "]),
  ("a playlist starts from the page", {"steps": f"{ZONE}|{SOUND}|sel:[data-list]|wait:300|textof:.what|sel:.what|wait:2600|count:.row.on|sel:[aria-label=Back]|wait:300|textof:.what|sel:.play|wait:1200|textof:.what"},
     ["BODY do=play&id=111111111111111111111L", "Starting, this can take", "COUNT .row.on 1", "\"The Sleepy Lighthouse\\nFrom Bedtime Stories", "Stop%20Sound/press -> 200"], ["The Hatch didn't"]),
  ("another sound while a playlist plays", {"steps": f"{ZONE}|{SOUND}|sel:[data-list]|wait:2600|sel:.what|wait:300|textof:.chips|has:Next|wait:300|text:Basics|wait:200|text:Water|wait:300|sel:[aria-label=Back]|sel:.what|text:Playlists|has:Add or remove|wait:200|textof:.body"},
     ["Playlists", "Noise", "BODY do=next", "set?option=Water -> 200"], ["STEP FAILED"]),
  ("a playlist and nobody signed in", {"lists": "out", "steps": SOUNDS + "|has:Playlists|textof:.body|type:input[type=url]=https://open.spotify.com/intl-de/playlist/ABCDEFGHIJKLMNOPQRSTUV?si|text:Add|wait:400|has:Rainy Day|wait:600|textof:#hatch-say"},
     ["Sign the Hatch in to Spotify", "Hatch in the app", "do=add&id=ABCDEFGHIJKLMNOPQRSTUV&name=Rainy+Day+Stories", "isn't signed in to Spotify yet", "Hatch in the app"], ["Choose from your Spotify"]),
  ("Spotify is away", {"lists": "fails", "steps": SOUNDS + "|text:Playlists|has:Quiet Piano|wait:2800|textof:#hatch-say|count:[aria-busy=true]"}, ["Spotify isn't answering the Hatch", "COUNT [aria-busy=true] 0"], []),
  ("a link that is no playlist", {"steps": LISTS + "|type:input[type=url]=https://open.spotify.com/track/ABCDEFGHIJKLMNOPQRSTUV|text:Add|wait:300|textof:#hatch-say"}, ["That isn't a link to a playlist"], ["do=add"]),
  ("a private playlist by its link", {"lists": "private", "steps": LISTS + "|type:input[type=url]=https://open.spotify.com/playlist/ABCDEFGHIJKLMNOPQRSTUV|text:Add|wait:400"}, ["name=Playlist&image="], []),
  ("choosing from the account", {"steps": LISTS + "|has:Choose from your Spotify|wait:12000|textof:.body|has:Road Trip|wait:300|count:[aria-checked=true]|type:input[type=search]=quiet|wait:200|has:Quiet Piano|wait:300|count:.row.list"},
     ["do=refresh", "Here because of its name", "do=add&id=444444444444444444444L&name=Road+Trip", "COUNT [aria-checked=true] 4", "do=remove&id=333333333333333333333L", "COUNT .row.list 1"], []),
  ("a playlist comes off after two taps", {"steps": LISTS + "|count:[aria-label*=\"emove \"]|sel:[aria-label*=\"emove \"]|wait:700|sel:[aria-label*=\"emove \"]|wait:400|count:.row.list"}, ["COUNT [aria-label*=\"emove \"] 1", "do=remove&id=333", "COUNT .row.list 2"], []),
  ("a playlist at bedtime", {"steps": ZONE + "|sel:.night|type:select[aria-label=\"Bedtime sound\"]=list:111111111111111111111L|wait:400|textof:.body|type:select[aria-label=\"It plays for\"]=60|wait:300|type:select[aria-label=\"Bedtime sound\"]=Rain|wait:400|count:select[aria-label=Then]"},
     ["do=bedtime&id=111111111111111111111L&minutes=30", "Bedtime Stories plays", "your sound starts instead", "minutes=60", "do=bedtime&id=&minutes=60", "option=Rain -> 200", "COUNT select[aria-label=Then] 0"], []),
  ("a scene with a playlist", {"ls": 'unhatched_scenes=[{"name":"Story time","list":{"id":"111111111111111111111L","name":"Bedtime Stories"},"volume":20,"light":{"on":true,"brightness":10,"r":255,"g":120,"b":160}}]',
     "steps": f"{ZONE}|{SCENES}|has:Story time|wait:3500|textof:.what|count:.scenes [aria-pressed=true]|{MORE}|{SETTINGS}|has:Scenes|textof:.body"}, ["set?value=20", "do=play&id=111", "From Bedtime Stories", "COUNT .scenes [aria-pressed=true] 1", "Bedtime Stories at 20%, light 10%"], []),
  ("what is on becomes a scene, playlist and all", {"steps": f"{ZONE}|{SOUND}|sel:[data-list]|wait:3000|{SCENES}|sel:.new|text:Save|wait:300|{MORE}|{SETTINGS}|has:Scenes|textof:.body"}, ["Bedtime Stories at 40%"], []),
  ("firmware without playlists", {"lists": "none", "steps": SOUNDS + "|textof:.body"}, ["Music from Spotify"], ["Playlists", "Spotify playlists"]),
  ("full screen after a tab: only the lamp", {"light": "rgb", "steps": f"{ZONE}|{MORE}|sel:.view|wait:900|textof:.home|sel:.tap|{CLOCK}|sel:.view|wait:900|textof:.home"}, ["COUNT", "Controls"][1:], ["Schedule", "All faces", "STEP FAILED"]),
  ("minus while the light is off", {"steps": "sel:[aria-label=\"Brightness down\"]|wait:900|textof:.bright ~ output"}, ['output "Off"', "total requests 0"], ["STEP FAILED"]),
  ("one tap from Settings to the lamp", {"steps": f"{ZONE}|{SETTINGS}|has:Clock|sel:.page .full|wait:900|count:.page|count:.at-rest"}, ["COUNT .page 0", "COUNT .at-rest 1"], ["STEP FAILED"]),
  ("the lock of the buttons", {"steps": f"{ZONE}|{SETTINGS}|has:Buttons|has:Lock the buttons|wait:400|textof:.body"}, ["Child%20Lock/turn_on -> 200", "do nothing now"], ["STEP FAILED"]),
  ("first start: the clock first, then a password, which can be skipped", {"login": "ask", "steps": f"textof:.notice|{ZONE}|textof:.notice|wait:1700|textof:.notice|sel:.skip|wait:300|count:.notice button|{SETTINGS}|textof:.body"},
     ["Set the Hatch's clock to", "Without one, anyone on your home Wi-Fi", "BODY do=skip", "COUNT .notice button 0", "Not set"], ["STEP FAILED"]),
  ("skipping that does not arrive is taken back", {"login": "ask", "refuse": "/login", "steps": f"{ZONE}|wait:1700|count:.skip"}, ["COUNT .skip 0"], ["STEP FAILED"]),
  ("a password is set", {"login": "ask", "steps": f"{ZONE}|wait:1700|has:Set a password|wait:300|textof:.body|type:{NAME}=mom|type:{SECRET}=battery staple|sel:.login .main|wait:4500|textof:.body|count:.offline|count:#hatch-say.on"},
     ["This Hatch has no password", "BODY do=set&name=mom&password=battery+staple", "The password is set.", "Your browser asks for it next. The name is mom.", "Volume + and Brightness +", "COUNT .offline 0", "COUNT #hatch-say.on 0"], ["STEP FAILED"]),
  ("after that the page is loaded again, so that the browser asks", {"steps": f"{PASSWORD}|type:{SECRET}=battery staple|sel:.login .main|wait:300|text:Go on|wait:500"}, ["PAGE LOADED AGAIN", "The password works."], []),
  ("going back does the same", {"steps": f"{PASSWORD}|type:{SECRET}=battery staple|sel:.login .main|wait:300|sel:[aria-label=Back]|wait:800"}, ["PAGE LOADED AGAIN", "The password works."], []),
  ("a password that is not possible", {"steps": f"{PASSWORD}|type:{NAME}=our house|type:{SECRET}=battery staple|sel:.login .main|wait:900|textof:#hatch-say|type:{NAME}=hatch|type:{SECRET}=short|sel:.login .main|wait:900|textof:#hatch-say|type:{SECRET}=pass\"word|sel:.login .main|wait:900|textof:#hatch-say|type:{SECRET}=passw\u00f6rter|sel:.login .main|wait:300|textof:#hatch-say"},
     ["The name can have", "at least 8 characters", "letters without accents"], ["do=set", "STEP FAILED"]),
  ("the password can be looked at, and what was typed stays", {"steps": f"{PASSWORD}|count:{SECRET}[type=password]|type:{SECRET}=battery staple|text:Show|wait:300|count:{SECRET}[type=text]|sse:sensor-uptime|wait:300|text:Hide|wait:300|count:{SECRET}[type=password]|sel:.login .main|wait:300"},
     ["[type=password] 1", "[type=text] 1", "do=set&name=hatch&password=battery+staple"], ["STEP FAILED"]),
  ("a password is removed after two taps", {"login": "own", "steps": f"{PASSWORD}|textof:.body|text:Remove the password|wait:700|text:Tap again to remove it|wait:400|textof:.body|textof:#hatch-say"},
     ["The name is hatch.", "Change the password", "BODY do=remove", "This Hatch has no password", "The password is removed."], ["PAGE LOADED AGAIN", "Go on", "STEP FAILED"]),
  ("removed, and the one in the configuration counts again", {"login": "both", "steps": f"{PASSWORD}|text:Remove the password|wait:700|text:Tap again to remove it|wait:400|textof:.body"}, ["The password you set here is removed.", "asks for the Hatch's first one next. The name is first."], ["STEP FAILED"]),
  ("a password that came with the software", {"login": "built", "steps": f"{PASSWORD}|textof:.body"}, ["The name is first. Both came with the software", "Change it"], ["Remove", "STEP FAILED"]),
  ("a password from a page under a foreign name", {"login": "elsewhere", "steps": f"{PASSWORD}|type:{SECRET}=battery staple|sel:.login .main|wait:300|textof:#hatch-say|textof:.body"}, ["Open it by its number", "This Hatch has no password"], ["Go on", "STEP FAILED"]),
  ("the Hatch does not answer about the password", {"refuse": "/login", "steps": f"{ZONE}|wait:1700|count:.notice button|{SETTINGS}|textof:.body"}, ["COUNT .notice button 0", "Updates and restart"], ["Not set", "STEP FAILED"]),
  ("firmware without a password of its own", {"login": "none", "steps": f"{ZONE}|wait:1700|count:.notice button|{SETTINGS}|textof:.body"}, ["COUNT .notice button 0", "Buttons"], ["Password", "STEP FAILED"]),
  ("memory card", {"steps": SETTINGS + "|has:Spotify, memory card|text:Look at the files|wait:300"}, ["Rest_Sounds"], ["System Volume Information"]),
]
bad = 0
if subprocess.run([sys.executable, ROOT / "tests/webui/faces.py"], capture_output=True).returncode:
    bad += 1; print("FAIL  the clock's moving pictures differ from the firmware's: tests/webui/faces.py --write")
offered = re.findall(r'"([^"]+)"', re.search(r"&button_actions \[(.*?)\]", (ROOT / "unhatched.yaml").read_text(), re.S)[1])
for path, where in (("www/hatch-config.js", r"const ACTIONS = \{(.*?)\};"), ("tests/webui/options.js", r"window\.ACTS=\[(.*?)\];")):
    text = re.search(where, (ROOT / path).read_text(), re.S)[1]
    if (re.findall(r"'([^']+)':", text) or re.findall(r'"([^"]+)"', text)) != offered:
        bad += 1; print(f"FAIL  {path} does not have the firmware's button actions, in its order")
part, of = map(int, next((a.split("=")[1] for a in sys.argv if a.startswith("--part=")), "1/1").split("/"))      # --part=1/3 ... side by side
CASES = CASES[part - 1::of]
version = hashlib.sha256((ROOT / "components/hatch_rest/lamp.pack").read_bytes()).hexdigest()[:8]
if f"LAMP_VERSION = '{version}'" not in (ROOT / "www/hatch-config.js").read_text():
    bad += 1; print("FAIL  LAMP_VERSION in hatch-config.js is not that of lamp.pack:", version)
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
    for name, steps, extra in [("home", f"{ZONE}|{SCENES}|has:Bedtime|wait:3200", {"light": "rgb"}), ("home-off", ZONE, {}), ("first-open", "", {"light": "white"}),
                               ("sounds", SOUNDS + "|text:Basics|text:Water|wait:300", {}), ("schedule", ZONE + "|sel:.night|has:Run this schedule|wait:300|type:[aria-label=\"Slide through the day\"]=1170", {}),
                               ("settings", ZONE + "|" + SETTINGS, {}), ("update", DEVICE, {"upd": "avail"}), ("light", ZONE + "|sel:[aria-label^=More]", {"light": "rgb"})]:
        chromium([f"--screenshot={out / (name + '.png')}"], BASE + "#" + urllib.parse.quote(urllib.parse.urlencode({"mod": 1, "steps": steps, **extra}, quote_via=urllib.parse.quote)))
print(f"{max(0, len(CASES) - bad)} of {len(CASES)} pass")
sys.exit(1 if bad else 0)
