#!/usr/bin/env python3
"""Tiny control service (hatch-show container on the HA host) so Home Assistant can switch Playtime on and off.
  GET  /status          -> {"playtime": true|false, "song": "<file>"|null (last song file), "item": "<path>"|null}
  POST /playtime/on     -> starts scripts/hatch-show.py (the Playtime show) if it isn't running
  POST /playtime/restart -> stop + start (picks up a new show version)
  POST /playtime/off    -> stops it (the show restores the display and effect itself)
  POST /scene/<cleanup|dressed> -> stops Playtime and runs a task-helper scene once (ISSUES #26)
  POST /prev            -> {"handled": true} if the show is running (restart the song if >5 s in, else the previous one)
  POST /toot            -> {"handled": true} if the show is running: it stops, toots, then carries on;
                           {"handled": false} otherwise, so HA does its own toot
Run: scripts/hatch-modes.py [--port 8098] [--volume 0.9]. No other actions are exposed.
Access: GET /status answers anyone on the LAN (read-only; install scripts check it before a firmware update).
Every POST answers only loopback callers (Home Assistant on the same host, network_mode: host), 403 otherwise.
HATCH_CONTROL_ALLOW="192.168.1.50,..." adds caller addresses that may control the show too."""
import argparse, ipaddress, json, os, subprocess, sys, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
HERE = os.path.dirname(os.path.abspath(__file__)); STATE = os.environ.get('HATCH_STATE', '/tmp')   # shared with hatch-show.py
def sf(name): return os.path.join(STATE, name)
STOP = sf('hatch-show.STOP'); TOOT = sf('hatch-show.TOOT')
ap = argparse.ArgumentParser(); ap.add_argument('--port', type=int, default=8098); ap.add_argument('--volume', default='0.9')
A = ap.parse_args()
ALLOW = {a.strip() for a in os.environ.get('HATCH_CONTROL_ALLOW', '').split(',') if a.strip()}
def may_control(addr):
    try: ip = ipaddress.ip_address(addr)
    except ValueError: return False
    if ip.version == 6 and ip.ipv4_mapped: ip = ip.ipv4_mapped
    return ip.is_loopback or str(ip) in ALLOW
proc = None
def running():
    global proc
    if proc is not None and proc.poll() is None: return True
    # also count a show started by hand: a python process running the script (pgrep -f also matched shells
    # whose command line merely mentioned the path, which read as "Playtime on" and paused TTS renders)
    return bool(show_pids())
def show_pids():
    # Only a python interpreter whose script argument IS hatch-show.py counts (a shell or editor whose command
    # line merely mentions the path does not).
    pids = []
    for l in subprocess.run(['ps', '-eo', 'pid=,args='], capture_output=True, text=True).stdout.splitlines():
        a = l.split()
        if len(a) < 3 or int(a[0]) == os.getpid() or not os.path.basename(a[1]).startswith('python'): continue
        script = next((x for x in a[2:] if not x.startswith('-')), '')
        if script.endswith('scripts/hatch-show.py') or script == 'hatch-show.py': pids.append(int(a[0]))
    return pids
def start(args=()):
    global proc
    # A show that was just told to stop needs a few seconds to restore the display and disconnect: wait for it,
    # and if it hangs, end it, so a stop followed by a start never leaves Playtime off.
    for _ in range(100):
        if not show_pids(): break
        if not os.path.exists(STOP): return            # a show is running and nobody asked it to stop: nothing to do
        time.sleep(0.2)
    for pid in show_pids():
        try: os.kill(pid, 15)
        except ProcessLookupError: pass
    time.sleep(0.5)
    if os.path.exists(STOP): os.remove(STOP)
    log = open(sf('hatch-show.log'), 'a')
    proc = subprocess.Popen([sys.executable, os.path.join(HERE, 'hatch-show.py'), *args], stdout=log, stderr=log,
                            cwd=os.path.join(HERE, '..'))
def stop():
    open(STOP, 'w').close()
    for _ in range(60):
        if not running(): break
        time.sleep(0.2)
class H(BaseHTTPRequestHandler):
    def reply(self, code, obj):
        b = json.dumps(obj).encode(); self.send_response(code); self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        if self.path == '/status':
            r = {'playtime': running(), 'song': None, 'item': None}
            try:   # the show writes NOW at every item start and removes it on exit, so while it runs NOW is current
                now = json.load(open(sf('hatch-show.NOW')))
                if r['playtime']:
                    r['song'], r['item'] = now.get('song'), now.get('item')
                    r['item_age_s'] = round(time.time() - now.get('ts', time.time()))
            except (OSError, ValueError): pass
            return self.reply(200, r)
        self.reply(404, {'error': 'not found'})
    def do_POST(self):
        if not may_control(self.client_address[0]): return self.reply(403, {'error': 'control is loopback-only'})
        if self.path == '/playtime/on': start(); return self.reply(200, {'playtime': True})
        if self.path == '/playtime/princess': stop(); open(STOP, 'w').close(); start(('--playlist', 'princess')); return self.reply(200, {'playtime': True, 'playlist': 'princess'})
        if self.path == '/playtime/restart': stop(); open(STOP, 'w').close(); start(); return self.reply(200, {'playtime': True})
        if self.path == '/playtime/off': stop(); return self.reply(200, {'playtime': running()})
        if self.path in ('/scene/cleanup', '/scene/dressed'):
            stop()
            if os.path.exists(STOP): os.remove(STOP)
            global proc
            log = open(sf('hatch-show.log'), 'a')
            proc = subprocess.Popen([sys.executable, os.path.join(HERE, 'hatch-show.py'), *(['--volume', '0.05'] if os.path.exists(sf('hatch-quiet')) else []), '--scene', self.path.rsplit('/', 1)[1]],
                                    stdout=log, stderr=log, cwd=os.path.join(HERE, '..'))
            return self.reply(200, {'scene': self.path.rsplit('/', 1)[1]})
        if self.path == '/playtime/reload':          # load new show code at the next item boundary (nothing gets cut)
            if running(): open(sf('hatch-show.RELOAD'), 'w').close(); return self.reply(200, {'reload': 'at next item'})
            return self.reply(200, {'reload': False})
        if self.path == '/skip':                     # next track in the running show
            if running(): open(sf('hatch-show.SKIP'), 'w').close(); return self.reply(200, {'handled': True})
            return self.reply(200, {'handled': False})
        if self.path == '/prev':                     # previous track in the running show
            if running(): open(sf('hatch-show.PREV'), 'w').close(); return self.reply(200, {'handled': True})
            return self.reply(200, {'handled': False})
        if self.path == '/toot':
            if running(): open(TOOT, 'w').close(); return self.reply(200, {'handled': True})
            return self.reply(200, {'handled': False})
        self.reply(404, {'error': 'not found'})
    def log_message(self, fmt, *args): print(time.strftime('%H:%M:%S'), self.client_address[0], fmt % args, flush=True)
ThreadingHTTPServer(('0.0.0.0', A.port), H).serve_forever()
