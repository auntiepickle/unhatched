#!/usr/bin/env python3
"""Tiny control service on the laptop so Home Assistant can switch Playtime on and off.
  GET  /status          -> {"playtime": true|false}
  POST /playtime/on     -> starts scripts/hatch-show.py (the Playtime show) if it isn't running
  POST /playtime/off    -> stops it (the show restores the display and effect itself)
  POST /scene/<cleanup|dressed> -> stops Playtime and runs a task-helper scene once (ISSUES #26)
  POST /toot            -> {"handled": true} if the show is running: it stops, toots, then carries on;
                           {"handled": false} otherwise, so HA does its own toot
Run: scripts/hatch-modes.py [--port 8098] [--volume 0.9]. LAN only; no other actions are exposed."""
import argparse, json, os, subprocess, sys, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
HERE = os.path.dirname(os.path.abspath(__file__)); STOP = '/tmp/hatch-show.STOP'; TOOT = '/tmp/hatch-show.TOOT'
ap = argparse.ArgumentParser(); ap.add_argument('--port', type=int, default=8098); ap.add_argument('--volume', default='0.9')
A = ap.parse_args()
proc = None
def running():
    global proc
    if proc is not None and proc.poll() is None: return True
    # also count a show started by hand (pgrep on the script name; this file's own name doesn't match)
    return subprocess.run(['pgrep', '-f', 'scripts/hatch-show.py'], capture_output=True).returncode == 0
def start():
    global proc
    for _ in range(50):                       # a show that was just told to stop may need a few seconds
        if not (running() and os.path.exists(STOP)): break
        time.sleep(0.2)
    if running(): return
    if os.path.exists(STOP): os.remove(STOP)
    log = open('/tmp/hatch-show.log', 'a')
    proc = subprocess.Popen([sys.executable, os.path.join(HERE, 'hatch-show.py'), '--volume', A.volume], stdout=log, stderr=log,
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
        if self.path == '/status': return self.reply(200, {'playtime': running()})
        self.reply(404, {'error': 'not found'})
    def do_POST(self):
        if self.path == '/playtime/on': start(); return self.reply(200, {'playtime': True})
        if self.path == '/playtime/off': stop(); return self.reply(200, {'playtime': running()})
        if self.path in ('/scene/cleanup', '/scene/dressed'):
            stop()
            if os.path.exists(STOP): os.remove(STOP)
            global proc
            log = open('/tmp/hatch-show.log', 'a')
            proc = subprocess.Popen([sys.executable, os.path.join(HERE, 'hatch-show.py'), '--volume', '0.05' if os.path.exists('/tmp/hatch-quiet') else A.volume, '--scene', self.path.rsplit('/', 1)[1]],
                                    stdout=log, stderr=log, cwd=os.path.join(HERE, '..'))
            return self.reply(200, {'scene': self.path.rsplit('/', 1)[1]})
        if self.path == '/toot':
            if running(): open(TOOT, 'w').close(); return self.reply(200, {'handled': True})
            return self.reply(200, {'handled': False})
        self.reply(404, {'error': 'not found'})
    def log_message(self, fmt, *args): print(time.strftime('%H:%M:%S'), self.client_address[0], fmt % args, flush=True)
ThreadingHTTPServer(('0.0.0.0', A.port), H).serve_forever()
