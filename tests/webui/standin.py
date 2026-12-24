#!/usr/bin/env python3
"""A stand-in Hatch on the network: a real HTTP server that answers like the firmware does, for testing the page and
the iOS app from a phone, a simulator or a browser. Nothing here talks to a device. Python's standard library only.

    python3 tests/webui/standin.py [--port 8080] [--bind 0.0.0.0] [--name "Hatch Rest"] [--user hatch --password test]
                                   [--state fresh|rgb|white|playing] [--update none|avail] [--fail]
                                   [--lists new|old|none] [--minute 60]

--user ""   no login, like the release image: the page offers one in the first start. Otherwise the login is one from the
            configuration (`auth:`). Either way another one can be set, changed and removed on the page (/login). The scheme
            is Digest, as in the firmware. The signal USR1 stands for Volume + and Brightness +, held for ten seconds: it removes
            the password that was set.
--state     fresh = just installed, light off, time zone not set; the others are a Hatch that has been set up, with the
            light pink, warm white, or pink with a sound playing.
--update    avail = a newer version is offered. Installing it takes the Hatch away for a few seconds.
--fail      every command (POST) is lost: the connection closes without an answer. The page and its events still work.
--lists     new = playlists with their songs, pause, and playlists of the Hatch's own sounds (section 5 of
            the design); old = as firmware without these answers; none = firmware without playlists.
--minute    how many seconds a minute of an own playlist lasts.

The answers follow ESPHome 2026.7.4 (components/web_server, web_server_idf), ESP-IDF 5.5's HTTP server and hatch_web.h.
The controls and their first values come from harness.html and options.js, their units, limits and icons from
unhatched.yaml; a control that is in only one of the two stops the stand-in with a message.
"""
import argparse, array, base64, gzip, hashlib, hmac, http.server, io, json, os, pathlib, queue, random, re, signal, socket, socketserver, sys
import threading, time, wave
from urllib.parse import parse_qsl
from urllib.parse import unquote_plus
from urllib.request import parse_http_list, parse_keqv_list

ROOT = pathlib.Path(__file__).resolve().parents[2]
INDEX = (b"<!DOCTYPE html><html><head><meta charset=UTF-8><link rel=stylesheet href=/0.css><link rel=icon href=data:></head><body>"
         b"<script type=module src=/0.js></script><esp-app></esp-app></body></html>")   # build_index_html() with js_include
INSTALL_SECONDS, AWAY_SECONDS = 6, 5
# The order of the first full report (core/entity_types.h), and which kinds take commands.
ORDER = ["binary_sensor", "light", "sensor", "switch", "button", "text_sensor", "number", "time", "text", "select", "event", "update"]
READ_ONLY = {"binary_sensor", "sensor", "text_sensor", "event"}


# ---- What the Hatch has: read from the repository, not typed again ----

def js_value(text):
    """A JavaScript literal of harness.html as a Python value; ValueError when it is not a plain literal."""
    def token(m):
        return json.dumps(m[1].replace("\\'", "'")) if m[1] is not None else f'"{m[2]}"'
    return json.loads(re.sub(r"'((?:[^'\\]|\\.)*)'|([A-Za-z_]\w*)(?=\s*:)", token, text))


def read_harness():
    text = (ROOT / "tests/webui/harness.html").read_text()
    for name, value in re.findall(r"^window\.(\w+)=(\[.*\]);", (ROOT / "tests/webui/options.js").read_text(), re.M):
        text = text.replace("window." + name, value)
    table = text[text.index("// ---- entity table"):text.index("function payload(")]
    found, kinds = {}, {"sw": "switch", "ts": "text_sensor", "se": "sensor", "tx": "text", "nu": "number", "sel": "select"}
    for names, domain in re.findall(r"(\[[^\]]*\])\s*\.forEach\(n => ent\('(\w+)', n", table):
        found.update({(domain, n): [] for n in js_value(names)})
    for fn, args in re.findall(r"\b(sw|ts|se|tx|nu|sel|ent)\(((?:'(?:[^'\\]|\\.)*'|\"[^\"]*\"|\[[^\]]*\]|\{[^{}]*\}|[^()'\"\[{])*)\)", table):
        try:
            args = js_value(f"[{args}]")
        except ValueError:
            continue                                     # the helpers' own definitions; anything else is missed below
        domain = kinds.get(fn) or args.pop(0)
        found[domain, args[0]] = args[1:]
    light = table[table.index("const LIGHT"):]
    light = [js_value(o) for o in re.findall(r"\{(?:[^{}]|\{[^{}]*\})*\}", light)[:4]]
    found["light", "Light"] = dict(zip(["white", "rgb", "off", "effects"], light))
    found["update", "Firmware"] = []
    folders = re.search(r"'/card-list'\) return respond\(200, JSON\.stringify\((\[.*?\])\)", text)
    return found, js_value(folders[1])


def read_firmware():
    """Units, limits, icons ... of every named control in unhatched.yaml, as {(domain, name): {key: value}}."""
    text, facts, section, item, sub = (ROOT / "unhatched.yaml").read_text(), {}, "", {}, None
    for line in text.splitlines():
        if m := re.match(r"([a-z_]+):", line):
            section = {"datetime": "time"}.get(m[1], m[1])
        elif line.startswith("  - "):
            item, sub = {}, None
        elif m := re.match(r"( {4}| {6})(\w+): *(.*?)(?:\s+#.*)?$", line):
            key, value = m[2], m[3].strip("\"'")
            if len(m[1]) == 4 and not value:
                sub = {}                                 # "free:" of the debug sensor, with its own name below
                continue
            target = item if len(m[1]) == 4 else sub
            if target is None:
                continue
            target[key] = value
            if key == "name" and section in ORDER:
                facts[section, value] = target
    version = re.search(r'^    version: "([^"]+)"', text, re.M)[1]
    zone = re.search(r"^  timezone: (\S+)", text, re.M)[1]
    return facts, version, zone


def zone_rule():
    """This computer's time zone the way the page writes it (phoneTimeZone() in hatch-config.js)."""
    path = pathlib.Path("/usr/share/zoneinfo") / (os.environ.get("TZ") or "-")
    try:
        rule = (path if path.is_file() else pathlib.Path("/etc/localtime")).read_bytes().rsplit(b"\n", 2)[1].decode()
    except (OSError, IndexError, UnicodeDecodeError):
        rule = "UTC0"
    name = r"(?:<[^>]+>|[A-Za-z]+)"
    m = re.fullmatch(rf"{name}([-+\d:]+)(?:{name}([-+\d:]*),(M[\d.]+)(?:/([-\d:]+))?,(M[\d.]+)(?:/([-\d:]+))?)?", rule)
    if not m:
        return "<STD>0"
    std = m[1].lstrip("+")
    if not m[3]:
        return f"<STD>{std}"
    minutes = lambda t: (-1 if t[0] == "-" else 1) * sum(int(p) * f for p, f in zip(t.lstrip("-+").split(":"), (60, 1)))
    dst = minutes(m[2] or std) - (0 if m[2] else 60)
    dst = ("-" if dst < 0 else "") + str(abs(dst) // 60) + (f":{abs(dst) % 60:02d}" if dst % 60 else "")
    return f"<STD>{std}<DST>{dst},{m[3]}/{m[4] or 2},{m[5]}/{m[6] or 2}"


# ---- The Hatch itself ----

class Hatch:
    def __init__(self, args):
        self.args, self.lock, self.listeners, self.away = args, threading.RLock(), set(), threading.Event()
        found, self.folders = read_harness()
        self.facts, self.version, self.zone = read_firmware()
        missing = [f"{d} {n!r} (only in {'harness.html' if (d, n) in found else 'unhatched.yaml'})" for d, n in sorted(set(found) ^ set(self.facts))]
        if missing:
            sys.exit("standin.py: harness.html and unhatched.yaml do not have the same controls: " + ", ".join(missing))
        folder = ROOT / "components/hatch_rest"           # sound_path(): the twelve sounds of the Rest, and the stock card's others
        self.sound_paths = dict(re.findall(r'\{"([^"]+)", "([^"]+\.\w+)"\}', (folder / "stock_sounds.h").read_text() + (folder / "hatch_sd.h").read_text()))
        self.card = set(self.sound_paths.values())
        self.values = {}
        for (domain, name), given in found.items():
            self.values[domain, name] = given[0] if domain in ("switch", "text_sensor", "sensor", "text", "number", "select") else None
            if domain == "sensor":
                self.facts[domain, name]["unit_of_measurement"] = given[1]
            elif domain == "select":
                self.facts[domain, name]["options"] = given[1]
            elif domain == "time":
                self.values[domain, name] = given[0]["value"]
        self.own_login, self.login_asked = None, args.state != "fresh"
        self.latest = self.version
        if args.update == "avail":
            self.latest = re.sub(r"\d+$", lambda m: str(int(m[0]) + 1), self.version)
        light = found["light", "Light"]
        self.effects = light["effects"]["effects"]
        start = light[{"fresh": "off", "playing": "rgb"}.get(args.state, args.state)]
        rgb = start["color"] if "r" in start["color"] else light["off"]["color"]
        self.light = {"on": start["state"] == "ON", "mode": start["color_mode"], "brightness": start["brightness"] / 255,
                      "rgb": [rgb[c] / 255 for c in "rgb"], "white": 1.0, "effect": 0}
        if args.state != "fresh":
            self.values["text", "Time Zone"] = zone_rule()
        self.set_zone()
        self.last_sound = "White Noise" if args.state == "playing" else "Off"
        self.start("power-on event", first=True)
        self.packs = Packs(self)
        self.shelf = Shelf(self)
        threading.Thread(target=self.clock, daemon=True).start()

    def login(self):
        """The name and password that are valid now: the ones set on the page, else those of the configuration."""
        return self.own_login or (self.args.user, self.args.password)

    # What a (re)start does: what is kept in flash stays, the rest begins again.
    def start(self, reason, first=False):
        with self.lock:
            v = self.values
            self.booted, self.away_for = time.monotonic(), 0
            v["select", "Display"], v["select", "Face"], v["select", "Sound"] = "Clock", "Talk", "Off"
            v["text_sensor", "Now Playing"], v["text_sensor", "Card Ack"], v["text", "Card Play"] = "idle", "", ""
            v["text_sensor", "Reset Reason"], v["text_sensor", "Firmware Version"] = reason, self.version
            v["binary_sensor", "SD Sound Playing"], v["switch", "Amp Enable"], self.light["effect"] = False, False, 0
            self.update_state = "NO UPDATE" if self.latest == self.version else "UPDATE AVAILABLE"
            sound = self.last_sound
            if first:
                v["select", "Sound"] = sound
                self.play(sound)
                return
            self.shelf.chosen()
            self.update_state = "UNKNOWN"                # until it has asked for the newest version
        self.later(3, lambda: self.publish_update("NO UPDATE" if self.latest == self.version else "UPDATE AVAILABLE"))
        if sound != "Off":
            self.later(4, lambda: v["select", "Sound"] == "Off" and self.set("select", "Sound", sound))

    def later(self, seconds, action):
        def run():
            with self.lock:
                if not self.away.is_set():
                    action()
        t = threading.Timer(seconds, run)
        t.daemon = True
        t.start()

    def clock(self):
        done, n = None, 0
        while True:
            time.sleep(1)
            n += 1
            with self.lock:
                if self.away.is_set():
                    continue
                now = time.strftime("%H:%M:00")
                if now != done and self.values["switch", "Schedule"]:
                    if now == self.values["time", "Bedtime"]:
                        self.schedule_bedtime()
                    elif now == self.values["time", "Wake Time"]:
                        self.schedule_wake()
                done = now
                if n % 30 == 0:
                    for name in ("Heap Free", "Heap Max Block", "Loop Time", "PSRAM Free"):
                        self.publish("sensor", name)
                if n % 60 == 0:
                    self.sleep_timer()
                    self.values["sensor", "WiFi Signal"] = random.randint(-74, -68)
                    self.publish("sensor", "WiFi Signal")
                    self.publish("sensor", "Uptime")

    # As in unhatched.yaml, scripts schedule_bedtime and schedule_wake
    def schedule_bedtime(self):
        self.shelf.chosen()
        self.set("switch", "Clock Display", False)
        self.set("number", "Sleep Timer", 0)
        self.schedule_light("Bedtime Light", "15 ff4d8c")
        self.set("number", "Volume", self.values["number", "Bedtime Volume"])
        if self.shelf.kind == "new" and self.shelf.old["bedtime"]:
            self.shelf.play(self.shelf.old["bedtime"], self.shelf.night if self.shelf.old["bedtime"].startswith("pack-") else 0)
        else:
            self.set("select", "Sound", self.values["select", "Bedtime Sound"])

    def schedule_wake(self):
        self.shelf.chosen()
        self.set("number", "Sleep Timer", 0)
        self.set("switch", "Clock Display", True)
        self.set("select", "Sound", "Off")
        if self.values["switch", "Morning Light"]:
            self.schedule_light("Wake Light", "30 white")
        else:
            self.light_call(False, {})

    def schedule_light(self, name, usual):               # hatch_evening.h
        text = r"(off )?(\d+) (white|[0-9a-fA-F]{6})"
        off, percent, colour = (re.fullmatch(text, self.values["text", name]) or re.fullmatch(text, usual)).groups()
        level = {"brightness": int(percent) * 2.55}
        self.light_call(not off, {} if off else {**level, "white_value": 255} if colour == "white"
                        else {**level, **{c: int(colour[i:i + 2], 16) for c, i in zip("rgb", (0, 2, 4))}})

    def sleep_timer(self):                               # every minute
        left = self.values["number", "Sleep Timer"]
        if left:
            self.set("number", "Sleep Timer", left - 1)
        if left == 1:
            self.command("button", "Stop Sound", "press", None)
            if self.values["switch", "Sleep Timer Light"]:
                self.light_call(False, {})

    def set_zone(self):
        os.environ["TZ"] = self.values["text", "Time Zone"] or self.zone
        time.tzset()

    # ---- States as the event stream and GET send them ----
    def report(self, domain, name, full=False):
        facts, value = self.facts[domain, name], self.values[domain, name]
        out = {"name_id": f"{domain}/{name}", "id": f"{domain}-" + re.sub(r"[^a-z0-9_-]", "_", name.lower())}
        if full:
            out.update(domain=domain, name=name, icon=facts.get("icon", ""),
                       entity_category={"config": 1, "diagnostic": 2}.get(facts.get("entity_category"), 0))
        unit = facts.get("unit_of_measurement", "")
        if domain in ("switch", "binary_sensor"):
            out.update(value=bool(value), state="ON" if value else "OFF")
            if full and domain == "switch":
                out["assumed_state"] = False
        elif domain in ("sensor", "number"):
            value = int(time.monotonic() - self.booted) if name == "Uptime" else value
            out.update(value=value if domain == "sensor" else str(value), state=f"{value} {unit}".rstrip())
            if full and domain == "number":
                out.update(min_value=facts["min_value"], max_value=facts["max_value"], step=facts["step"],
                           mode={"box": 1, "slider": 2}.get(facts.get("mode"), 0))
            if full and unit:
                out["uom"] = unit
        elif domain in ("text_sensor", "time", "text", "select"):
            out.update(value=value, state=value)
            if domain == "text":
                out.update(min_length=0, max_length=int(facts["max_length"]), pattern="")
                if full:
                    out["mode"] = 0
            elif domain == "select" and full:
                out["option"] = facts["options"]
        elif domain == "light":
            l = self.light
            byte = lambda x: int(x * 255 + .5)
            out.update(value="ON" if l["on"] else "OFF", effect=self.effects[l["effect"]], effect_index=l["effect"],
                       effect_count=len(self.effects) - 1, color_mode=l["mode"], state="ON" if l["on"] else "OFF", brightness=byte(l["brightness"]))
            if l["mode"] == "white":
                out.update(color={"w": byte(l["white"])}, white_value=byte(l["white"]))
            else:
                out["color"] = dict(zip("rgb", map(byte, l["rgb"])))
            if full:
                out["effects"] = self.effects
        elif domain == "event" and full:
            out.update(event_types=re.findall(r"\w+", facts["event_types"]), device_class="")
        elif domain == "update":
            known = self.update_state != "UNKNOWN"
            out.update(value=self.latest if known else "", state=self.update_state)
            if full:
                out.update(current_version=self.version if known else "", title="Unhatched" if known else "",
                           summary=f"Unhatched {self.latest}" if known else "",
                           release_url="https://github.com/auntiepickle/unhatched/releases" if known else "")
        return out

    def publish(self, domain, name):
        with self.lock:
            text = json.dumps(self.report(domain, name), separators=(",", ":"), ensure_ascii=False)
            for q in self.listeners:
                q.put(("state", text))

    def publish_update(self, state):
        self.update_state = state
        self.publish("update", "Firmware")

    def listen(self):
        """A new listener: the full report as it is now, and a queue that gets every later change."""
        with self.lock:
            q = queue.Queue()
            self.listeners.add(q)
            names = sorted(self.values, key=lambda k: ORDER.index(k[0]))
            return q, [json.dumps(self.report(*k, full=True), separators=(",", ":"), ensure_ascii=False) for k in names]

    # ---- Commands. The web server says 200 to every known control and action; a value the control refuses changes nothing. ----
    def command(self, domain, name, action, arg):
        """False: there is no such action. `arg(name)` gives a query parameter or None."""
        def number(key):
            try:
                return float(arg(key))
            except (TypeError, ValueError):
                return None
        with self.lock:
            if domain == "switch" and action in ("turn_on", "turn_off", "toggle"):
                self.set(domain, name, action == "turn_on" or (action == "toggle" and not self.values[domain, name]))
            elif domain == "light" and action in ("turn_on", "turn_off", "toggle"):
                on = action == "turn_on" or (action == "toggle" and not self.light["on"])
                self.light_call(on, {k: number(k) for k in ("brightness", "r", "g", "b", "white_value")} if action == "turn_on" else {},
                                arg("effect") if action == "turn_on" else None)
            elif domain == "button" and action == "press":
                if name == "Restart":
                    self.leave(1, "Reboot request from restart.button")
                elif name == "Start Bedtime":
                    self.schedule_bedtime()
                elif name == "Stop Sound":
                    self.shelf.chosen()
                    if self.values["text_sensor", "Now Playing"].startswith("spotify|"):
                        self.now("idle")
                    if self.values["text_sensor", "Now Playing"].startswith("card|"):
                        self.now("idle")
                    self.set("select", "Sound", "Off")
            elif domain == "number" and action == "set":
                value, facts = number("value"), self.facts[domain, name]
                if value is not None and float(facts["min_value"]) <= value <= float(facts["max_value"]):
                    self.set(domain, name, int(value + .5))
            elif domain == "time" and action == "set":
                if not arg("value"):
                    return 409
                if m := re.fullmatch(r"(\d\d?):(\d\d)(?::(\d\d))?", arg("value")):
                    h, mi, s = int(m[1]), int(m[2]), int(m[3] or 0)
                    if h < 24 and mi < 60 and s < 60:
                        self.set(domain, name, f"{h:02d}:{mi:02d}:{s:02d}")
            elif domain == "text" and action == "set":
                if arg("value") is not None and len(arg("value").encode()) <= int(self.facts[domain, name]["max_length"]):
                    if name == "Card Play":
                        self.shelf.chosen()
                    self.set(domain, name, arg("value"))
            elif domain == "select" and action == "set":
                if arg("option") in self.facts[domain, name]["options"]:
                    if name == "Sound":
                        self.shelf.chosen()
                    self.set(domain, name, arg("option"))
            elif domain == "update" and action == "install":
                if self.update_state == "UPDATE AVAILABLE":
                    self.publish_update("INSTALLING")
                    self.later(INSTALL_SECONDS, self.install)
            else:
                return False
            return True

    def set(self, domain, name, value):
        if domain == "switch" and self.values[domain, name] == value:
            return                                       # a switch reports only a real change
        self.values[domain, name] = value
        self.publish(domain, name)
        if (domain, name) == ("select", "Sound"):
            self.last_sound = value
            self.play(value)
        elif (domain, name) == ("text", "Card Play"):
            self.play_card(value)
        elif (domain, name) == ("text", "Time Zone"):
            self.set_zone()

    def light_call(self, on, params, effect=None):
        l, p = self.light, {k: min(1, max(0, v / 255)) for k, v in params.items() if v is not None}
        if any(c in p for c in "rgb"):                   # colour or warm white, never both; the brightest channel becomes 255
            rgb = [p.get(c, old) for c, old in zip("rgb", l["rgb"])]
            l["mode"], l["rgb"] = "rgb", [c / max(rgb) for c in rgb] if max(rgb) else [1.0] * 3
        elif p.get("white_value"):
            l["mode"], l["white"] = "white", p["white_value"]
        l["on"], l["brightness"] = on, p.get("brightness", l["brightness"] or (1.0 if on else 0.0))
        names = [e.lower() for e in self.effects]
        if not on:
            l["effect"] = 0
        elif effect and effect.lower() in names:
            l["effect"] = names.index(effect.lower())
        self.publish("light", "Light")

    # The speaker: what plays shows in Now Playing a moment later; the amplifier goes off 3 s after the last sound.
    def play(self, sound):
        self.now(f"loop|{sound}" if sound != "Off" else "idle")

    def play_card(self, request):
        path, _, tag = request.partition("#")
        path, tag = path.partition("@")[0], "#" + tag if tag else ""
        if path in ("", "STOP"):
            if self.values["text_sensor", "Now Playing"].startswith("card|"):
                self.now("idle")
            answer = "stopped:STOP" + tag if tag else ""
        else:
            if self.values["select", "Sound"] != "Off":
                self.set("select", "Sound", "Off")
            known = path in self.card
            if known:
                self.now(f"card|{path}|0.0|{tag[1:]}")
            answer = ("playing:" if known else "error:not-found:") + path + tag
        if answer:
            self.values["text_sensor", "Card Ack"] = answer
            self.publish("text_sensor", "Card Ack")

    def now(self, playing):
        self.wanted = playing

        def show():
            if self.wanted != playing:
                return
            busy = playing != "idle"
            for domain, name, value in (("binary_sensor", "SD Sound Playing", busy), ("text_sensor", "Now Playing", playing)):
                if self.values[domain, name] != value:
                    self.values[domain, name] = value
                    self.publish(domain, name)
            if busy:
                self.set("switch", "Amp Enable", True)
        self.later(.25, show)
        if playing == "idle":
            self.later(3, lambda: self.wanted == "idle" and self.set("switch", "Amp Enable", False))

    # ---- Going away and coming back ----
    def install(self):
        self.leave(0, "Reboot request from http_request.ota", self.latest)

    def leave(self, wait, reason, version=None):
        def go():
            self.version, self.reason = version or self.version, reason
            self.away.set()
        self.later(wait, go)


# ---- Its sound packs ----

class Packs:
    """components/hatch_rest/hatch_packs.h: what is added comes in by itself, a story a second, while it is
    quiet. The packs are made up, and the same server offers them, without a login, as a collection (SHOP)."""
    SHOP = "/shop/"
    OFFERS = {"seaside-tales": ("Seaside Tales", "Read by Little Harbour", [("The Paper Boat", 184), ("The Lazy Gull", 201), ("Fog on the Pier", 233)]),
              "garden-tales": ("Garden Tales", "Read by Little Harbour", [(f"Garden Tale {i + 1}", 120 + 7 * i) for i in range(24)])}
    BYTES, MAX = 1_400_000, 8

    def __init__(self, hatch):
        self.hatch, self.v = hatch, []                   # {"id", "url", "on", "want", "why"}

    def find(self, which):
        return next((p for p in self.v if p["id"] == which), None)

    def rows(self, which):
        pack = self.find(which.removeprefix("pack-"))
        return [{"name": n, "s": s, **({} if i < pack["on"] else {"on": False})} for i, (n, s) in enumerate(self.OFFERS[pack["id"]][2])]

    def answer(self):
        out = []
        for p in self.v:
            name, by, stories = self.OFFERS.get(p["id"], (p["id"], "", []))
            state = "error" if p["why"] else "ready" if not p["want"] else "loading" if self.quiet() else "waiting"
            why = p["why"] or ("sound" if state == "waiting" else "")
            out.append({"id": p["id"], "name": name, "by": by, "n": len(stories), "on": p["on"], "bytes": len(stories) * self.BYTES, "state": state, **({"why": why} if why else {})})
        return {"packs": out, "free": 9_400_000_000, "max": self.MAX}

    def quiet(self):
        return self.hatch.values["select", "Sound"] == "Off" and self.hatch.values["text_sensor", "Now Playing"] in ("", "idle")

    def post(self, what, which, url):
        pack = self.find(which)
        if not re.fullmatch(r"[a-z0-9-]{1,32}", which or "") or what not in ("add", "stop", "remove") or (what == "add" and not re.match(r"https?://", url or (pack or {}).get("url", ""))):
            return 400
        if what == "remove":
            self.v = [p for p in self.v if p is not pack]
            return None
        if what == "stop":
            if not pack:
                return 400
            pack["want"] = False
            return None
        if not pack:
            if len(self.v) >= self.MAX:
                return 409
            pack = {"id": which, "url": url, "on": 0, "want": True, "why": ""}
            self.v.append(pack)
        pack.update(want=True, why="" if which in self.OFFERS else "not-found")
        self.hatch.later(1, lambda: self.load(pack))

    def load(self, pack):
        if not pack["want"] or pack["why"] or pack not in self.v:
            return
        if self.quiet():
            pack["on"] += pack["on"] < len(self.OFFERS[pack["id"]][2])
        if pack["on"] == len(self.OFFERS[pack["id"]][2]):
            pack["want"] = False
        else:
            self.hatch.later(1, lambda: self.load(pack))

    def shop(self, path):
        """The collection, as a file: packs.json, or a pack's pack.txt."""
        name = path[len(self.SHOP):]
        if name == "packs.json":
            return json.dumps({"unhatched_packs": 1, "name": "Little Harbour", "packs": [
                {"id": i, "name": n, "about": "Made up for the tests", "by": by, "licence": "Public domain", "n": len(v), "seconds": sum(s for _, s in v), "bytes": len(v) * self.BYTES, "url": i + "/"}
                for i, (n, by, v) in self.OFFERS.items()]})
        pack = self.OFFERS.get(name.removesuffix("/pack.txt")) if name.endswith("/pack.txt") else None
        if not pack:
            return None
        return f"unhatched-pack\t1\t{pack[0]}\t{pack[1]}\n" + "".join(f"{i:02d}.mp3\t{self.BYTES}\t00000000\t{s}\t{n}\n" for i, (n, s) in enumerate(pack[2]))


# ---- Its playlists ----

class Shelf:
    """components/hatch_rest/hatch_shelf.h, with an account that has six playlists; a list plays three seconds after the tap.
    What each answer says is section 5 of the design. Rows count from 0. Four of the six are special:
    Road Trip is gone, Sunday Cooking has no songs, the Lullabies are private (no names), Quiet Piano is long."""
    ACCOUNT = ["Hatch: Bedtime Stories", "Hatch: Christmas Stories", "Quiet Piano", "Road Trip", "Sunday Cooking", "Lullabies From Around the World"]
    STORIES = [("The Sleepy Lighthouse", 214), ("The Bear Who Counted Stars", 187), ("A Boat Made of Paper", 240), ("Goodnight, Little Harbour", 201)]
    ONCE = {"Brahms", "Twinkle", "Rock-a-bye"}
    OWN_MAX, ROWS_MAX, ONCE_SECONDS = 12, 20, 20

    def __init__(self, hatch):
        self.hatch, self.kind = hatch, hatch.args.lists
        self.account = [{"id": self.known(i), "name": n, "image": "", **({"auto": True} if n.startswith("Hatch") else {})} for i, n in enumerate(self.ACCOUNT)]
        self.old = {"login": True, "state": "", "now": "", "bedtime": "", "minutes": 30, "max": 24, "lists": self.account[:3]}
        self.own, self.count = [], 0                     # {"id", "name", "end", "rows": [(minutes, sound)]}
        self.run = 0                                     # which start is the last one: the timers of the others do nothing
        self.row, self.until, self.left = 0, 0, 0        # until: when the row is over, None: it goes on; left: while paused
        self.paused = self.last = False
        self.night = 0                                   # a pack at bedtime: the story that the next night begins with
        self.asked = set()

    @staticmethod
    def known(i):
        return str(i + 1) * 21 + "L"

    def mine(self, which):
        if which.startswith("pack-"):
            pack = self.hatch.packs.find(which[5:])
            return {"id": which, "end": "stop", "rows": self.hatch.packs.rows(which)} if pack and pack["on"] else None
        return next((l for l in self.own if l["id"] == which), None)

    def rows(self, which):
        if which.startswith("pack-") and self.mine(which):
            return self.hatch.packs.rows(which)
        if own := self.mine(which):
            return [{"name": sound, "min": minutes} for minutes, sound in own["rows"]]
        if which == self.known(2):
            return [{"id": f"track:piano{i:02d}", "name": f"Quiet Piece No. {i + 1}", "by": "The Slow Hands", "s": 150 + i % 7 * 12} for i in range(40)]
        named = which != self.known(5)
        return [{"id": f"track:{which[:3]}{i}", "name": n if named else "", "by": "Little Harbour Stories" if named else "", "s": s} for i, (n, s) in enumerate(self.STORIES)]

    def answer(self):
        if self.kind == "old":
            return self.old
        out = {**self.old, "paused": self.paused, "last": self.last}
        if out["now"]:
            row = self.rows(out["now"])[self.row]
            left = self.left if self.paused else None if self.until is None else max(0, int(self.until - time.monotonic()))
            out["at"] = {"n": self.row, "id": row.get("id") or row["name"], **({} if left is None else {"left": left})}
        if out["bedtime"].startswith("pack-"):
            out["bedtimeRow"] = self.night
        # As the add-on in hatch_spotify_cspot.cc says it, but with a made-up service.
        out["source"] = {"receiver": "ready", "as": "Hatch Direct", "id": "test", "name": "Test Music",
                         "steps": ["Turn the volume down.", "On the Hatch's own Wi-Fi, open the Test Music app and play anything.", "Tap the speaker icon and pick \"{as}\"."],
                         "note": "Once is enough.", "canSignOut": True, "help": {"ready": "Start a playlist here. Or pick \"{as}\" in the Test Music app."}}
        out["ownMax"], out["own"] = self.OWN_MAX, [{"id": l["id"], "name": l["name"], "n": len(l["rows"]), "end": l["end"]} for l in self.own]
        out["own"] += [{"id": "pack-" + p["id"], "name": p["name"], "n": p["n"], "end": "stop", "pack": True} for p in self.hatch.packs.answer()["packs"] if p["on"]]
        return out

    def tracks(self, which):
        """GET ?tracks=: the Hatch fetches the songs of an online list when it is asked for the first time."""
        if self.mine(which):
            state = "ready"
        elif which == self.known(3) or which not in [l["id"] for l in self.account]:
            state = "gone"
        elif which not in self.asked:
            state = "loading"
            self.hatch.later(1, lambda: self.asked.add(which))
        else:
            state = {self.known(4): "ready", self.known(5): "no-names"}.get(which, "ready")
        return {"id": which, "state": state, "tracks": [] if state in ("loading", "gone") or which == self.known(4) else self.rows(which)}

    def chosen(self):
        """Somebody chose another sound, or none."""
        self.run += 1
        self.paused = self.last = False
        self.old.update(state="", now="")

    def play(self, which, row):
        if not self.mine(which) and not self.old["login"]:
            return self.old.update(state="no-login", now="")
        if which == self.old["now"]:
            return self.begin(row)                       # only another song
        self.chosen()
        self.old["state"] = "connecting"
        run, bad = self.run, {self.known(3): "gone", self.known(4): "empty"}.get(which) if self.kind == "new" else None

        def go():
            if run != self.run:
                return
            if bad:
                return self.old.update(state=bad)
            self.old.update(state="", now=which)
            self.begin(row)
        self.hatch.later(.5 if self.mine(which) else 3, go)

    def begin(self, row, seconds=None):
        """A row of the list that is on. `seconds`: what is left of it after a pause."""
        self.run += 1
        self.paused, self.row = False, row
        run, hatch, item, own = self.run, self.hatch, self.rows(self.old["now"])[row], self.mine(self.old["now"])
        if self.old["now"].startswith("pack-"):
            if item.get("on") is False:                  # it is not there yet: the next one
                return hatch.later(.3, lambda: run == self.run and self.over())
            seconds = seconds or item["s"]
            hatch.set("select", "Sound", "Off")
            hatch.now(f"card|/sdcard/Playtime/packs/{self.old['now'][5:]}/{row:02d}.mp3|0.0|")
        elif own:
            sound, goes_on = item["name"], own["end"] == "last" and row == len(own["rows"]) - 1
            if sound not in hatch.facts["select", "Sound"]["options"]:
                self.old["state"] = "missing"
                return hatch.later(.3, lambda: run == self.run and self.over())
            seconds = None if goes_on else seconds or (item["min"] * hatch.args.minute or self.ONCE_SECONDS)
            if item["min"] or goes_on:
                hatch.set("select", "Sound", sound)
            else:                                        # once: played like a story from the card, and reported as one
                hatch.set("select", "Sound", "Off")
                hatch.now(f"card|{hatch.sound_paths[sound]}|0.0|")
        else:
            seconds = seconds or item["s"]
            hatch.set("select", "Sound", "Off")
            title = f"{item['name']} - {item['by']}" if item["name"] else f"{self.STORIES[row][0]} - Little Harbour Stories"
            hatch.now("spotify|" + title)
        self.until = None if seconds is None else time.monotonic() + seconds
        if seconds:
            hatch.later(seconds, lambda: run == self.run and self.over())
        hatch.later(6, lambda: run == self.run and self.old["state"] == "missing" and self.old.update(state=""))

    def over(self):
        own, n = self.mine(self.old["now"]), len(self.rows(self.old["now"]))
        if not self.last and (self.row + 1 < n or (own and own["end"] == "again")):
            return self.begin((self.row + 1) % n)
        self.silence()
        self.chosen()
        if self.kind == "new":
            self.old["state"] = "ended"

    def silence(self):
        self.hatch.set("select", "Sound", "Off")
        self.hatch.now("idle")

    def post(self, what, arg):
        """None: done; else the code to answer with."""
        old, which, new = self.old, arg("id") or "", self.kind == "new"
        if what == "play":
            row, track = int(arg("n") or 0) if new else 0, arg("track")
            if new and (arg("n") or track):
                rows = self.rows(which)
                if row >= len(rows) or (track and track != (rows[row].get("id") or rows[row]["name"])):
                    return 409
            if which.startswith(("own-", "pack-")) and not self.mine(which):
                return 400
            self.play(which, row)
        elif what in ("next", "back"):
            if old["now"]:
                self.last, n = False, len(self.rows(old["now"]))
                self.begin((self.row + (1 if what == "next" else -1)) % n)
        elif what == "pause" and new:
            if old["now"] and not self.paused:
                self.run += 1
                self.paused, self.left = True, None if self.until is None else max(1, int(self.until - time.monotonic()))
                self.silence()
        elif what == "resume" and new:
            if self.paused:
                self.begin(self.row, self.left)
        elif what == "last" and new:
            self.last = arg("on") == "1" and bool(old["now"])
        elif what == "add":
            if not any(l["id"] == which for l in old["lists"]):
                if len(old["lists"]) >= old["max"]:
                    return 409
                old["lists"] = old["lists"] + [{"id": which, "name": arg("name"), "image": arg("image") or ""}]
        elif what == "remove":
            if self.mine(which) and old["now"] == which:
                self.silence()
                self.chosen()
            if which.startswith("pack-"):
                self.hatch.packs.post("remove", which[5:], None)
            old["lists"], self.own = [l for l in old["lists"] if l["id"] != which], [l for l in self.own if l["id"] != which]
            if old["bedtime"] == which:
                old["bedtime"] = ""
        elif what == "bedtime":
            self.night = int(arg("n") or 0) if arg("n") or which != old["bedtime"] else self.night
            old.update(bedtime=which, minutes=int(arg("minutes") or 0))
        elif what == "forget":
            old.update(login=False, lists=[l for l in old["lists"] if not l.get("auto")])
        elif what == "save" and new:
            return self.save(which, (arg("name") or "").strip(), arg("end"), arg("list") or "")
        elif what != "refresh":
            return 400

    def save(self, which, name, end, text):
        rows = [re.fullmatch(r"(\d{1,2})~s~([^~*]+)", part) for part in text.split("*")]
        if not name or len(name.encode()) > 80 or end not in ("last", "again", "stop") or not all(rows) or len(rows) > self.ROWS_MAX:
            return 400
        rows = [(int(m[1]), m[2]) for m in rows]
        if any(minutes == 0 and sound not in self.ONCE for minutes, sound in rows):
            return 400
        have = self.mine(which)
        if not have:                                     # also when another phone has removed it meanwhile
            if len(self.own) >= self.OWN_MAX:
                return 409
            self.count += 1
            have = {"id": which or f"own-{self.count:08x}"}
            self.own.append(have)
        have.update(name=name, end=end, rows=rows)
        if self.old["now"] == which and which:           # it goes on with the row it is at, as far as there is one
            self.row = min(self.row, len(rows) - 1)


# ---- Its web server ----

NOISE = None


def noise():
    """Eight quiet seconds, in place of the files on the memory card."""
    global NOISE
    if NOISE is None:
        out, rnd = io.BytesIO(), random.Random(1)
        with wave.open(out, "wb") as w:
            w.setparams((1, 2, 16000, 0, "NONE", ""))
            w.writeframes(array.array("h", (rnd.randint(-1500, 1500) for _ in range(8 * 16000))).tobytes())
        NOISE = out.getvalue()
    return NOISE


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version, disable_nagle_algorithm = "HTTP/1.1", True
    STATUS = {200: "200 OK", 422: "422 Unprocessable Entity", 206: "206 Partial Content", 416: "416 Range Not Satisfiable", 400: "400 Bad Request", 404: "404 Not Found", 409: "409 Conflict"}   # ESPHome sends any other code as 500
    ERRORS = {400: ("400 Bad Request", "Bad request syntax"), 401: ("401 Unauthorized", "No permission -- see authorization schemes"),
              405: ("405 Method Not Allowed", "Specified method is invalid for this resource"), 411: ("411 Length Required", "Client must specify Content-Length"),
              414: ("414 URI Too Long", "URI is too long"), 431: ("431 Request Header Fields Too Large", "Header fields are too long"),
              505: ("505 Version Not Supported", "HTTP version not supported by server")}

    def log_message(self, *a):
        pass

    def say(self, status):
        print(time.strftime("%H:%M:%S"), self.client_address[0], self.command, self.path, "->", status, flush=True)

    def write(self, status, content_type, headers, body, chunked=False):
        head = f"HTTP/1.1 {status}\r\nContent-Type: {content_type}\r\n" + ("Transfer-Encoding: chunked\r\n" if chunked else f"Content-Length: {len(body)}\r\n")
        self.wfile.write((head + "".join(f"{k}: {v}\r\n" for k, v in headers) + "\r\n").encode() + body)

    def send(self, code, content_type="text/html", body=b"", *headers):
        status = self.STATUS.get(code, "500 Internal Server Error")
        self.write(status, content_type, [("Accept-Ranges", "none"), ("Access-Control-Allow-Origin", "*"), *headers], body.encode() if isinstance(body, str) else body)
        self.say(status[:3])

    def send_error(self, code, message=None, explain=None):    # called by the base class too, for what it cannot read
        status, text = self.ERRORS.get({501: 405}.get(code, code), self.ERRORS[400])
        if not getattr(self, "path", None):
            self.command, self.path = "?", "?"
        self.write(status, "text/html", [], text.encode())
        self.close_connection = True
        self.say(status[:3])

    def arg(self, name):
        for part in "&".join(filter(None, (self.form, self.query))).split("&"):
            key, _, value = part.partition("=")
            if key == name:
                return unquote_plus(value)
        return None

    def logged_in(self):
        """web_server_idf.cpp, check_digest_auth(): nothing is remembered between two requests."""
        name, password = self.server.hatch.login()
        given = self.headers.get("Authorization") or ""
        if not name:
            return True
        if given.startswith("Digest "):
            d = parse_keqv_list(parse_http_list(given[7:]))
            md5 = lambda *parts: hashlib.md5(":".join(parts).encode()).hexdigest()
            part = lambda key: d.get(key, "")
            want = md5(md5(name, part("realm"), password), part("nonce"), part("nc"), part("cnonce"), part("qop"), md5(self.command, part("uri")))
            if part("username") == name and hmac.compare_digest(part("response").encode(), want.encode()):
                return True
        status, text = self.ERRORS[401]
        ask = f'Digest realm="Login Required", qop="auth", nonce="{os.urandom(16).hex()}", opaque="{os.urandom(16).hex()}"'
        self.write(status, "text/html", [("Connection", "keep-alive"), ("WWW-Authenticate", ask)], text.encode())
        self.say(401)
        return False

    def login(self, post):
        """components/hatch_rest/hatch_login.h"""
        hatch, what, before = self.server.hatch, self.arg("do"), self.server.hatch.login()
        if post:
            host, origin = self.headers.get("Host") or "", self.headers.get("Origin")
            if not self.headers.get("X-Hatch") or (origin and origin != f"http://{host}"):
                return self.send(400, "text/plain", "not from this page")
            bare, last = host.partition(":")[0], host.partition(":")[0].rpartition(".")[2]
            if not (host.startswith("[") or last and (last == bare or last.isdigit() or last in ("local", "lan", "home", "internal", "localdomain", "arpa") or bare.endswith(".fritz.box"))):
                return self.send(409, "text/plain", "not under this name")
            name, password = self.arg("name") or "", self.arg("password") or ""
            if what == "set":
                if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", name) or not re.fullmatch(r'(?! )[ !#-\[\]-~]{8,64}(?<! )', password):
                    return self.send(422, "text/plain", "no")
                hatch.own_login = (name, password)
            elif what == "remove":
                hatch.own_login = None
            elif what != "skip":
                return self.send(422, "text/plain", "no")
            hatch.login_asked = True
        name, built = hatch.login()[0], bool(hatch.args.user)
        self.send(200, "application/json", json.dumps({"on": bool(name), "own": bool(hatch.own_login), "built_in": built, "ask": not name and not hatch.login_asked, "name": name}, separators=(",", ":")))
        if post and what != "skip" and name:             # whoever has the page open has to ask again
            self.server.hang_up(self.connection)

    def handle_request(self):
        hatch, post = self.server.hatch, self.command == "POST"
        if len(self.path) > 512:
            return self.send_error(414)
        if sum(len(k) + len(v) + 4 for k, v in self.headers.items()) > 2048:      # CONFIG_HTTPD_MAX_REQ_HDR_LEN (cspot_lib)
            return self.send_error(431)
        self.form = ""
        if post:
            if not self.headers.get("Content-Length"):
                self.write(self.ERRORS[411][0], "text/html", [], self.ERRORS[411][1].encode())
                return self.say(411)
            body = self.rfile.read(int(self.headers["Content-Length"]))
            if len(body) > 2048:                         # as long as the headers may be: web_server_idf.cpp
                return self.send_error(400)
            if "urlencoded" in (self.headers.get("Content-Type") or "urlencoded"):
                self.form = body.decode("utf-8", "replace")
            if hatch.args.fail:
                self.close_connection = True
                return self.say("lost (--fail)")
        path, _, self.query = self.path.partition("?")
        path = unquote_plus(path)
        get, domain = self.command == "GET", path[1:].partition("/")[0]
        if get and path.startswith(Packs.SHOP):          # somebody's server on the internet, not the Hatch
            text = hatch.packs.shop(path)
            return self.send(200, "text/plain; charset=utf-8", text) if text else self.send(404, "text/plain", "Not Found")
        if get and path == "/test/clean":                # not of the Hatch either: the app's tests begin with it
            with hatch.lock:
                for which in [l["id"] for l in hatch.shelf.own] + ["pack-" + p["id"] for p in hatch.packs.v]:
                    hatch.shelf.post("remove", {"id": which}.get)
            return self.send(200, "text/plain", "clean")
        if path == "/spotify_info":                      # the one address without a login: a Spotify app cannot send one
            return self.spotify(post)
        control = domain in ORDER and path.startswith(f"/{domain}/") and (get or (post and domain not in READ_ONLY))
        if not (path in ("/", "/0.js", "/0.css") or control or (get and path in ("/events", "/card-list", "/card-file", "/sound-path", "/lamp")) or path in ("/playlists", "/packs", "/login")):
            return self.send(404, "text/plain", "Not Found")
        if not self.logged_in():
            return
        if path == "/":
            return self.send(200, "text/html", INDEX)
        if path == "/events":
            return self.events()
        if path == "/lamp":
            return self.send(200, "application/octet-stream", (ROOT / "components/hatch_rest/lamp.pack").read_bytes(),
                             ("Cache-Control", "private, max-age=31536000, immutable"))
        if path == "/playlists":
            return self.playlists(post)
        if path == "/packs":
            return self.packs(post)
        if path == "/login":
            return self.login(post)
        if path == "/sound-path":
            found = hatch.sound_paths.get(self.arg("name") or "")
            return self.send(200 if found else 404, "application/json", json.dumps({"path": found} if found else {"error": "not found"}, separators=(",", ":")))
        if path in ("/card-list", "/card-file"):
            return self.card(path == "/card-list")
        origin = self.headers.get("Origin")              # another site's page may not command the Hatch
        if origin and origin.partition("://")[2] != self.headers.get("Host"):
            return self.send(403)
        if path == "/0.css":
            return self.send(200, "text/css", gzip.compress((ROOT / "www/hatch-page.css").read_bytes()), ("Content-Encoding", "gzip"))
        if path == "/0.js":
            return self.send(200, "text/javascript", gzip.compress((ROOT / "www/hatch-config.js").read_bytes()), ("Content-Encoding", "gzip"))
        self.control(domain, path[len(domain) + 2:].split("/"), post)

    do_GET = do_POST = do_OPTIONS = handle_request

    def control(self, domain, rest, post):
        hatch, name = self.server.hatch, rest[0]
        if len(rest) > 2 or (len(rest) == 2 and (not post or not rest[1])):
            return self.send(404, "text/plain", "Not Found")
        if (domain, name) not in hatch.values:           # the exact name, capitals and spaces included
            return self.send(404)
        if not post:
            with hatch.lock:
                return self.send(200, "application/json", json.dumps(hatch.report(domain, name, self.arg("detail") == "all"), separators=(",", ":"), ensure_ascii=False))
        done = hatch.command(domain, name, rest[1] if len(rest) == 2 else "", self.arg)
        self.send(done if done == 409 else 200 if done else 404)

    def card(self, listing):
        hatch, rel = self.server.hatch, self.arg("path") or ""
        if ".." in rel or rel.startswith("/") or not (rel or listing):
            return self.send(400, *(("application/json", "[]") if listing else ("text/plain", "bad path")))
        if listing:
            entries = hatch.folders if not rel else []
            under = {p[len(rel) + 1:].partition("/")[::2] for p in hatch.card if rel and p.startswith(rel.rstrip("/") + "/")}
            entries = entries or [{"name": n, "type": "dir" if more else "file", "size": 0 if more else len(noise())} for n, more in sorted({(n, bool(m)) for n, m in under})]
            return self.send(200, "application/json", json.dumps(entries, separators=(",", ":")))
        if rel not in hatch.card:
            return self.send(404, "text/plain", "not found")
        kind = {"wav": "audio/wav", "mp3": "audio/mpeg"}.get(rel.rpartition(".")[2].lower(), "application/octet-stream")
        data, headers, status = noise(), [("Cache-Control", "no-cache"), ("Accept-Ranges", "bytes")], "200 OK"
        if m := re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or ""):      # a phone asks for a piece first
            size = len(data)
            first, last = (int(m[1]), min(int(m[2] or size - 1), size - 1)) if m[1] else (max(0, size - int(m[2] or 0)), size - 1)
            if m[1] and not m[2]:
                last = min(last, first + 65535)          # the Hatch sends pieces, so that other commands get through between them
            if first > last:
                return self.send(416, "text/plain", b"", ("Content-Range", f"bytes */{size}"))
            data, status = data[first:last + 1], "206 Partial Content"
            headers.append(("Content-Range", f"bytes {first}-{last}/{size}"))
            self.write(status, kind, headers, data)
            return self.say(206)
        self.write(status, kind, headers, b"", chunked=True)
        for i in range(0, len(data), 1024):
            self.chunk(data[i:i + 1024])
        self.chunk(b"")
        self.say(int(status[:3]))

    def chunk(self, data, size="{:x}"):
        self.wfile.write(size.format(len(data)).encode() + b"\r\n" + data + b"\r\n")

    def spotify(self, post):
        name = self.server.hatch.args.name
        if post:
            ok = all(self.arg(k) for k in ("userName", "blob", "clientKey"))
            answer = {"status": 101, "spotifyError": 0, "statusString": "ERROR-OK"} if ok else {"status": 202, "spotifyError": 0, "statusString": "ERROR-INVALID-ARGUMENTS"}
        else:
            answer = {"status": 101, "statusString": "OK", "version": "2.9.0", "libraryVersion": "stand-in", "accountReq": "PREMIUM", "brandDisplayName": "cspot",
                      "modelDisplayName": name, "voiceSupport": "NO", "availability": "", "productID": 0, "tokenType": "default", "groupStatus": "NONE",
                      "resolverVersion": "1", "scope": "streaming", "clientID": "", "activeUser": "", "deviceID": hashlib.sha1(name.encode()).hexdigest(),
                      "remoteName": name, "publicKey": base64.b64encode(bytes(96)).decode(), "deviceType": "deviceType"}
        self.send(200, "application/json", json.dumps(answer, separators=(",", ":")))

    def packs(self, post):
        packs = self.server.hatch.packs
        if self.server.hatch.shelf.kind != "new":
            return self.send(404, "text/plain", "Not Found")
        with self.server.hatch.lock:
            if post and not self.headers.get("X-Hatch"):
                return self.send(403, "text/plain", "not from this page")
            problem = post and packs.post(self.arg("do"), self.arg("id"), self.arg("url"))
            text = json.dumps(packs.answer(), separators=(",", ":"), ensure_ascii=False)
        self.send(problem, "text/plain", "no") if problem else self.send(200, "application/json", text)

    def playlists(self, post):
        shelf = self.server.hatch.shelf
        given = dict(parse_qsl(self.query, keep_blank_values=True))
        if shelf.kind == "none":
            return self.send(404, "text/plain", "Not Found")
        with self.server.hatch.lock:
            if post:
                if not self.headers.get("X-Hatch"):
                    return self.send(403, "text/plain", "not from this page")
                problem = shelf.post(self.arg("do"), self.arg)
                if problem:
                    return self.send(problem, "text/plain", "no")
                answer = shelf.answer()
            elif "all" in given:
                answer = {"known": shelf.old["login"], "lists": shelf.account}
            elif "tracks" in given and shelf.kind == "new":
                answer = shelf.tracks(given["tracks"])
            else:
                answer = shelf.answer()
            text = json.dumps(answer, separators=(",", ":"), ensure_ascii=False)
        self.send(200, "application/json", text)

    def events(self):
        hatch = self.server.hatch
        self.write("200 OK", "text/event-stream", [("Cache-Control", "no-cache"), ("Connection", "keep-alive"), ("Access-Control-Allow-Origin", "*")], b"", chunked=True)
        self.chunk(b"\r\n")
        self.say("listening")
        self.close_connection = True

        def event(kind, text):
            head = f"retry: 30000\r\nid: {max(1, int((time.monotonic() - hatch.booted) * 1000))}\r\n" if kind == "ping" else ""
            self.chunk(f"{head}event: {kind}\r\ndata: {text}\r\n\r\n".encode(), "{:08x}")
        uptime = lambda: int(time.monotonic() - hatch.booted)
        q, report = hatch.listen()
        try:
            event("ping", json.dumps({"title": hatch.args.name, "comment": "", "ota": True, "log": True, "lang": "en", "uptime": uptime()}, separators=(",", ":"), ensure_ascii=False))
            for text in report:                          # one per turn of the device's main loop
                event("state", text)
                time.sleep(.01)
            ping = time.monotonic() + 10
            while True:
                try:
                    event(*q.get(timeout=max(.01, ping - time.monotonic())))
                except queue.Empty:
                    event("ping", f'{{"uptime":{uptime()}}}')
                    ping += 10
        except OSError:
            pass                                         # the listener left, or the Hatch did
        finally:
            with hatch.lock:
                hatch.listeners.discard(q)
            self.say("left")


class Server(http.server.ThreadingHTTPServer):
    daemon_threads, request_queue_size = True, 64

    def __init__(self, address, hatch):
        self.hatch, self.open, self.open_lock = hatch, set(), threading.Lock()
        super().__init__(address, Handler)

    def server_bind(self):                               # without the base class's name lookup, which can take long on a Mac
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def process_request(self, request, client):
        with self.open_lock:
            self.open.add(request)
        super().process_request(request, client)

    def shutdown_request(self, request):
        with self.open_lock:
            self.open.discard(request)
        super().shutdown_request(request)

    def handle_error(self, request, client):
        if not isinstance(sys.exc_info()[1], OSError):   # a client that hangs up is not an error
            super().handle_error(request, client)

    def hang_up(self, but):
        with self.open_lock:
            for s in self.open - {but}:
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

    def leave(self):
        """Off the network: nobody new gets in, and every open connection ends."""
        self.shutdown()
        self.server_close()
        with self.open_lock:
            for s in self.open:
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--port", type=int, default=8080)
    p.add_argument("--bind", default="0.0.0.0")
    p.add_argument("--name", default="Hatch Rest")
    p.add_argument("--user", default="hatch")
    p.add_argument("--password", default="test")
    p.add_argument("--state", choices=["fresh", "rgb", "white", "playing"], default="fresh")
    p.add_argument("--update", choices=["none", "avail"], default="none")
    p.add_argument("--fail", action="store_true")
    p.add_argument("--lists", choices=["new", "old", "none"], default="new")
    p.add_argument("--minute", type=float, default=60)
    args = p.parse_args()
    stop, hatch = threading.Event(), Hatch(args)
    if hasattr(signal, "SIGUSR1"):
        signal.signal(signal.SIGUSR1, lambda *_: (setattr(hatch, "own_login", None), setattr(hatch, "login_asked", True)))
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, lambda *_: stop.set())
    while not stop.is_set():
        try:
            server = Server((args.bind, args.port), hatch)
        except OSError as e:
            sys.exit(f"standin.py: cannot use port {args.port} on {args.bind}: {e.strerror}")
        threading.Thread(target=server.serve_forever, args=(.1,), daemon=True).start()
        login = f"login {args.user} / {args.password}" if args.user else "no login"
        host = "<this computer>" if args.bind in ("0.0.0.0", "::", "") else args.bind
        print(f'"{args.name}" {hatch.version} is at http://{host}:{server.server_port}/ ({login})', flush=True)
        while not stop.is_set() and not hatch.away.is_set():
            stop.wait(.1)
        server.leave()
        if hatch.away.is_set() and not stop.is_set():
            print(f"away for {AWAY_SECONDS} s ({hatch.reason})", flush=True)
            stop.wait(AWAY_SECONDS)
            hatch.away.clear()
            hatch.start(hatch.reason)
    print("stopped", flush=True)


if __name__ == "__main__":
    main()
