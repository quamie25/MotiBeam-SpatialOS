#!/usr/bin/env python3
"""MotiBeam wall viewer: read-only remote view of the projected wall, over SSH.

Runs on the operator's Mac. Shows the Pi's screen in a local browser tab:

    python3 tools/wall_viewer.py                      # opens http://127.0.0.1:8765/
    python3 tools/wall_viewer.py --interval 10 --scale 0.5
    python3 tools/wall_viewer.py --check              # one timed capture, then exit

How it works
- One SSH master connection to the Pi (your existing key; encrypted and
  authenticated by SSH). Each frame runs a fixed command on the Pi:
  `grim -s <scale> -` (Wayland screenshot to stdout). Nothing is written to
  disk on either machine: the latest frame is kept in memory only.
- A small web page is served on 127.0.0.1 only (never the network).
- Read-only: no keyboard, mouse or any other input is sent to the Pi.
- On demand: frames are captured only while a browser tab is open on the
  page (stops 15 s after the last view), at most one every --interval s.
- Nothing is installed or started on the Pi; no notification services are
  touched. Cost per frame on the Pi 4: ~0.05-0.17 s of one CPU core and
  ~30-120 KB over Wi-Fi (measured 2026-12-08).

Privacy: the view shows exactly what the wall shows, including the text of
any notification card on screen. Use only with the participant's consent;
do not record or share the view.
"""
import argparse
import http.server
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser

DEFAULT_HOST = "motibeam@192.168.1.203"
REMOTE_ENV = "XDG_RUNTIME_DIR=/run/user/1000 WAYLAND_DISPLAY=wayland-0"
IDLE_STOP_S = 15
MIN_INTERVAL_S = 2.0

PAGE = """<!doctype html><html><head><meta charset="utf-8">
<title>MotiBeam wall (read-only)</title>
<style>
 body{margin:0;background:#111;color:#bbb;font:14px -apple-system,sans-serif}
 header{padding:8px 12px;display:flex;gap:16px;align-items:center}
 #age.stale{color:#e9a23b} #age.err{color:#e5534b}
 img{display:block;max-width:100vw;max-height:calc(100vh - 40px);margin:0 auto;
     image-rendering:auto;background:#000}
</style></head><body>
<header><b>MotiBeam wall</b><span>read-only view over SSH</span>
<span id="age">connecting...</span></header>
<img id="f" alt="wall">
<script>
const img=document.getElementById('f'), age=document.getElementById('age');
async function tick(){
  try{
    const r=await fetch('/status',{cache:'no-store'}); const s=await r.json();
    if(s.error){age.textContent='Error: '+s.error; age.className='err';}
    else if(s.t){const a=Math.round(Date.now()/1000-s.t);
      age.textContent='captured '+a+' s ago ('+s.ms+' ms, '+Math.round(s.bytes/1024)+' KB)';
      age.className=a>3*s.interval?'stale':'';
      if(s.seq!==tick.seq){img.src='/frame.png?'+s.seq; tick.seq=s.seq;}}
  }catch(e){age.textContent='viewer stopped'; age.className='err';}
  setTimeout(tick,1000);
}
tick();
</script></body></html>"""


class Capturer:
    def __init__(self, host, scale, interval):
        self.host, self.scale, self.interval = host, scale, interval
        self.ctl_dir = tempfile.mkdtemp(prefix="mbview-")  # 0700, socket only
        self.ctl = os.path.join(self.ctl_dir, "ctl")
        self.lock = threading.Lock()
        self.frame, self.meta = None, {"t": None, "seq": 0, "error": None}
        self.last_view = 0.0
        self.stop = threading.Event()

    def ssh(self, *remote, timeout=20):
        cmd = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ControlMaster=auto",
               "-o", "ControlPath=" + self.ctl, "-o", "ControlPersist=60",
               "-o", "ServerAliveInterval=15", "-o", "ClearAllForwardings=yes",
               self.host] + list(remote)
        return subprocess.run(cmd, capture_output=True, timeout=timeout)

    def capture(self):
        t0 = time.time()
        r = self.ssh("%s grim -s %.2f -" % (REMOTE_ENV, self.scale))
        ms = int((time.time() - t0) * 1000)
        if r.returncode != 0 or not r.stdout.startswith(b"\x89PNG"):
            err = (r.stderr.decode("utf-8", "replace").strip() or "capture failed")[:200]
            with self.lock:
                self.meta["error"] = err
            return None
        with self.lock:
            self.frame = r.stdout
            self.meta.update(t=time.time(), ms=ms, bytes=len(r.stdout),
                             seq=self.meta["seq"] + 1, error=None)
        return ms

    def run(self):
        while not self.stop.is_set():
            if time.time() - self.last_view < IDLE_STOP_S:
                try:
                    self.capture()
                except subprocess.TimeoutExpired:
                    with self.lock:
                        self.meta["error"] = "Pi did not answer within 20 s"
                self.stop.wait(self.interval)
            else:
                self.stop.wait(0.5)

    def close(self):
        self.stop.set()
        subprocess.run(["ssh", "-o", "ControlPath=" + self.ctl, "-O", "exit", self.host],
                       capture_output=True)
        shutil.rmtree(self.ctl_dir, ignore_errors=True)


def make_handler(cap, interval):
    class H(http.server.BaseHTTPRequestHandler):
        def _send(self, code, body, ctype):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            cap.last_view = time.time()
            path = self.path.split("?", 1)[0]
            if path == "/":
                self._send(200, PAGE.encode(), "text/html; charset=utf-8")
            elif path == "/status":
                import json
                with cap.lock:
                    m = dict(cap.meta, interval=interval)
                self._send(200, json.dumps(m).encode(), "application/json")
            elif path == "/frame.png":
                with cap.lock:
                    f = cap.frame
                if f is None:
                    self._send(503, b"no frame yet", "text/plain")
                else:
                    self._send(200, f, "image/png")
            else:
                self._send(404, b"not found", "text/plain")

        def log_message(self, *a):  # no access log
            pass
    return H


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--host", default=DEFAULT_HOST, help="SSH destination (default %(default)s)")
    ap.add_argument("--interval", type=float, default=5.0, help="seconds between frames (min 2)")
    ap.add_argument("--scale", type=float, default=0.5, help="capture scale 0.25-1.0")
    ap.add_argument("--port", type=int, default=8765, help="local port on 127.0.0.1")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--check", action="store_true", help="one timed capture, print, exit")
    a = ap.parse_args()
    a.interval = max(MIN_INTERVAL_S, a.interval)
    a.scale = min(1.0, max(0.25, a.scale))

    cap = Capturer(a.host, a.scale, a.interval)
    try:
        if a.check:
            ms = cap.capture()
            if ms is None:
                print("capture failed:", cap.meta["error"])
                return 1
            print("ok: %d KB in %d ms (incl. SSH)" % (cap.meta["bytes"] // 1024, ms))
            return 0
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(cap, a.interval))
        threading.Thread(target=cap.run, daemon=True).start()
        url = "http://127.0.0.1:%d/" % a.port
        print("MotiBeam wall viewer (read-only): %s   Ctrl-C to stop" % url)
        if not a.no_browser:
            webbrowser.open(url)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        srv.server_close()
        return 0
    finally:
        cap.close()


if __name__ == "__main__":
    sys.exit(main())
