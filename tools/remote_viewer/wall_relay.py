#!/usr/bin/env python3
"""MotiBeam wall monitor: live, read-only mirror of the projected wall.

Runs on the operator's Mac (Python 3 standard library only). Start and stop
it with the `wallview` script next to this file; see README.md.

  Pi  --(one SSH session, your key)-->  Mac relay  --(HTTPS + password, LAN only)-->  browser

Pi side: nothing is installed or left running. While somebody is watching,
the relay keeps one SSH session open that runs a small capture loop
(`grim -l 1 -`, the Wayland screenshot tool already on the Pi) at the chosen
frame rate and writes the PNG frames to the SSH channel. The loop exits when
the SSH session closes (stdin EOF), which the relay does 20 s after the last
viewer leaves. Frames are never written to disk on either machine.

Security: HTTPS (self-signed certificate made on first start), HTTP Basic
password (random, stored 0600 in ~/.config/motibeam-wallview/), requests
from non-private addresses refused, GET only, no input of any kind reaches
the Pi. No access log; the relay log holds start/stop/errors only.
"""
import argparse
import base64
import hmac
import http.server
import ipaddress
import json
import os
import socket
import ssl
import struct
import subprocess
import sys
import threading
import time

CONF = os.path.expanduser("~/.config/motibeam-wallview")
DEFAULT_HOST = "motibeam@192.168.1.203"
IDLE_STOP_S = 20

# Runs on the Pi via `python3 -c`. Captures at most FPS frames/s, one at a
# time; a full channel blocks the write, so a stalled viewer costs no CPU.
# Exits on stdin EOF (SSH gone) or a broken pipe. Records only start/stop
# times (no images, no text) for the reliability report.
REMOTE = r'''
import os, sys, time, json, struct, subprocess, threading
fps = max(0.2, min(3.0, float(sys.argv[1])))
env = dict(os.environ, XDG_RUNTIME_DIR="/run/user/1000", WAYLAND_DISPLAY="wayland-0")
log = os.path.expanduser("~/.local/state/motibeam/monitoring.jsonl")
def mark(ev):
    try:
        with open(log, "a") as f:
            f.write(json.dumps({"t": round(time.time(), 1), "event": ev, "fps": fps}) + "\n")
        os.chmod(log, 0o600)
    except Exception:
        pass
def watch_stdin():
    try:
        sys.stdin.buffer.read()
    finally:
        mark("monitor_stop"); os._exit(0)
mark("monitor_start")
threading.Thread(target=watch_stdin, daemon=True).start()
out = sys.stdout.buffer
try:
    while True:
        t0 = time.time()
        r = subprocess.run(["grim", "-l", "1", "-"], env=env, capture_output=True, timeout=10)
        if r.returncode == 0 and r.stdout:
            out.write(struct.pack(">Id", len(r.stdout), time.time()) + r.stdout)
            out.flush()
        time.sleep(max(0.0, 1.0 / fps - (time.time() - t0)))
except Exception:
    pass
finally:
    mark("monitor_stop")
'''

PAGE = r"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black">
<meta name="apple-mobile-web-app-title" content="MotiBeam wall">
<title>MotiBeam wall</title>
<style>
 html,body{margin:0;height:100%;background:#000;color:#ccc;
   font:14px -apple-system,BlinkMacSystemFont,sans-serif;overflow:hidden}
 #bar{position:fixed;left:0;right:0;top:0;height:36px;display:flex;align-items:center;
   gap:12px;padding:0 12px;padding-top:env(safe-area-inset-top);background:#161616;
   border-bottom:1px solid #2a2a2a;z-index:2}
 #dot{width:11px;height:11px;border-radius:50%;background:#777;flex:none}
 #dot.live{background:#3fb950} #dot.stale{background:#e3a008} #dot.down{background:#e5534b}
 #state{font-weight:600;white-space:nowrap} #age{color:#999;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}
 @media (max-width:640px){body{font-size:12px} .x{display:none} #bar{gap:8px;padding:0 8px} button{padding:3px 8px}}
 #sp{flex:1}
 button{background:#2a2a2a;color:#ddd;border:1px solid #3a3a3a;border-radius:6px;
   padding:4px 10px;font:inherit}
 #stage{position:fixed;left:0;right:0;bottom:0;top:calc(37px + env(safe-area-inset-top));
   display:flex;align-items:center;justify-content:center}
 #f{max-width:100%;max-height:100%;width:auto;height:auto;aspect-ratio:16/9;
   object-fit:contain;background:#000}
 body.full #bar{display:none} body.full #stage{top:0}
 #hint{position:fixed;bottom:8px;left:0;right:0;text-align:center;color:#666;font-size:12px}
</style></head><body>
<div id="bar"><span id="dot"></span><span id="state">Connecting…</span>
<span id="age"></span><span class="x" id="meta"></span><span id="sp"></span>
<button id="fs" title="Full screen (tap the picture to exit)">Full screen</button></div>
<div id="stage"><img id="f" alt=""></div>
<div id="hint"></div>
<script>
const img=document.getElementById('f'),dot=document.getElementById('dot'),
 st=document.getElementById('state'),age=document.getElementById('age'),hint=document.getElementById('hint');
let seq=-1,lastT=0,fps=1,fail=0,res='';
function show(cls,txt){dot.className=cls;st.textContent=txt;}
function fmt(t){return new Date(t*1000).toLocaleTimeString();}
async function frame(){
  const r=await fetch('/frame?after='+seq,{cache:'no-store',credentials:'same-origin'});
  if(r.status===204)return;
  if(!r.ok)throw new Error('http '+r.status);
  const s=parseInt(r.headers.get('X-Seq')),t=parseFloat(r.headers.get('X-Frame-Time'));
  const b=await r.blob(),u=URL.createObjectURL(b);
  await new Promise(ok=>{img.onload=ok;img.onerror=ok;img.src=u;});
  URL.revokeObjectURL(u);seq=s;lastT=t;
  if(img.naturalWidth)res=img.naturalWidth+'×'+img.naturalHeight;
}
async function loop(){
  try{
    const r=await fetch('/status',{cache:'no-store',credentials:'same-origin'});
    const s=await r.json();fps=s.fps||1;
    if(s.seq!==seq&&s.seq>0)await frame();
    fail=0;
    const a=lastT?Date.now()/1000-lastT:null;
    if(!s.connected&&!lastT)show('down',s.error?'Pi unreachable':'Connecting…');
    else if(a!==null&&a<Math.max(4,4/fps))show('live','Live');
    else if(s.connected)show('stale','Waiting for frames');
    else show('down','Reconnecting to Pi');
    age.textContent=lastT?(fmt(lastT)+' · '+Math.round(a)+' s ago'):(s.error||'');
    document.getElementById('meta').textContent=lastT?(res+' · '+fps+' fps'):'';
  }catch(e){fail++;show('down','Offline, retrying');}
  setTimeout(loop,Math.min(5000,Math.max(300,1000/Math.max(fps,0.5)/2)*(fail?Math.min(10,fail):1)));
}
const fsb=document.getElementById('fs');
function softFull(){document.body.classList.add('full');
  hint.textContent='Tap the picture to show the status bar again. iPhone: Share › Add to Home Screen opens it without Safari bars.';
  setTimeout(()=>hint.textContent='',6000);}
fsb.onclick=()=>{const el=document.documentElement;
  try{const r=el.requestFullscreen?el.requestFullscreen():(el.webkitRequestFullscreen?el.webkitRequestFullscreen():null);
    if(r&&r.catch)r.catch(()=>{});}catch(e){}
  setTimeout(()=>{if(!document.fullscreenElement&&!document.webkitFullscreenElement)softFull();
    else document.body.classList.add('full');},500);};
img.onclick=()=>{document.body.classList.remove('full');
  if(document.fullscreenElement)document.exitFullscreen();
  else if(document.webkitFullscreenElement)document.webkitExitFullscreen();};
document.addEventListener('fullscreenchange',()=>{if(!document.fullscreenElement)document.body.classList.remove('full');});
loop();
</script></body></html>"""


def log(*a):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)


class Stream:
    """One SSH capture session to the Pi, alive only while somebody watches."""

    def __init__(self, host, fps):
        self.host, self.fps = host, fps
        self.lock = threading.Lock()
        self.cond = threading.Condition(self.lock)
        self.frame, self.frame_t, self.seq = None, 0.0, 0
        self.connected, self.error = False, None
        self.last_view = 0.0
        self.proc = None
        threading.Thread(target=self._run, daemon=True).start()

    def touch(self):
        self.last_view = time.time()

    def _run(self):
        backoff = 2
        while True:
            if time.time() - self.last_view > IDLE_STOP_S:
                time.sleep(0.5)
                continue
            started = time.time()
            self._session()
            if time.time() - started > 30:
                backoff = 2
            if time.time() - self.last_view <= IDLE_STOP_S:
                time.sleep(backoff)
                backoff = min(30, backoff * 2)

    def _session(self):
        cmd = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
               "-o", "ServerAliveInterval=5", "-o", "ServerAliveCountMax=3",
               "-o", "ClearAllForwardings=yes", self.host,
               "exec nice -n 10 python3 -c %s %s" % (sh_quote(REMOTE), self.fps)]
        log("stream: connecting (%s fps)" % self.fps)
        try:
            p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE)
        except OSError as e:
            self._set(False, str(e))
            return
        self.proc = p
        out = p.stdout
        try:
            while True:
                if time.time() - self.last_view > IDLE_STOP_S:
                    log("stream: no viewers, closing")
                    break
                hdr = read_exact(out, 12)
                if hdr is None:
                    break
                n, t = struct.unpack(">Id", hdr)
                if n > 20_000_000:
                    raise ValueError("bad frame length")
                data = read_exact(out, n)
                if data is None:
                    break
                with self.cond:
                    self.frame, self.frame_t, self.seq = data, t, self.seq + 1
                    self.connected, self.error = True, None
                    self.cond.notify_all()
        except Exception as e:
            log("stream error:", type(e).__name__)
        finally:
            try:
                p.stdin.close()      # remote loop sees EOF and exits
            except Exception:
                pass
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
            err = (p.stderr.read() or b"").decode("utf-8", "replace").strip().splitlines()
            self._set(False, (err[-1][:160] if err else None))
            self.proc = None
            log("stream: closed")

    def _set(self, connected, error):
        with self.lock:
            self.connected, self.error = connected, error

    def stop(self):
        p = self.proc
        if p:
            try:
                p.stdin.close()
            except Exception:
                pass


def read_exact(f, n):
    buf = b""
    while len(buf) < n:
        chunk = f.read(n - len(buf))
        if not chunk:
            return None
        buf += chunk
    return buf


def sh_quote(s):
    return "'" + s.replace("'", "'\"'\"'") + "'"


def make_handler(stream, user, password):
    want = base64.b64encode(("%s:%s" % (user, password)).encode()).decode()

    class H(http.server.BaseHTTPRequestHandler):
        server_version = "MotiBeamWall"
        sys_version = ""

        def _send(self, code, body=b"", ctype="text/plain", extra=None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; img-src 'self' blob:; "
                             "style-src 'unsafe-inline'; script-src 'unsafe-inline'")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _allowed(self):
            ip = ipaddress.ip_address(self.client_address[0].split("%")[0])
            if not (ip.is_private or ip.is_loopback or ip.is_link_local):
                self._send(403, b"local network only")
                return False
            got = self.headers.get("Authorization", "")
            if not (got.startswith("Basic ") and hmac.compare_digest(got[6:].strip(), want)):
                self._send(401, b"password required", extra={
                    "WWW-Authenticate": 'Basic realm="MotiBeam wall", charset="UTF-8"'})
                return False
            return True

        def do_GET(self):
            if not self._allowed():
                return
            path, _, query = self.path.partition("?")
            stream.touch()
            if path == "/":
                self._send(200, PAGE.encode(), "text/html; charset=utf-8")
            elif path == "/status":
                with stream.lock:
                    s = {"connected": stream.connected, "seq": stream.seq,
                         "frame_t": stream.frame_t or None, "fps": stream.fps,
                         "error": stream.error}
                self._send(200, json.dumps(s).encode(), "application/json")
            elif path == "/frame":
                after = -1
                for kv in query.split("&"):
                    if kv.startswith("after="):
                        try:
                            after = int(kv[6:])
                        except ValueError:
                            pass
                with stream.cond:
                    if stream.seq <= after:
                        stream.cond.wait(timeout=2.0)
                    f, t, seq = stream.frame, stream.frame_t, stream.seq
                if f is None or seq <= after:
                    self._send(204)
                else:
                    self._send(200, f, "image/png", {"X-Seq": str(seq), "X-Frame-Time": "%.3f" % t})
            else:
                self._send(404, b"not found")

        do_HEAD = do_GET

        def _deny(self):
            self._send(405, b"read-only")

        do_POST = do_PUT = do_DELETE = do_PATCH = _deny

        def log_message(self, *a):   # no access log
            pass
    return H


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.168.1.203", 22))   # no packets sent; picks the LAN interface
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=DEFAULT_HOST)
    ap.add_argument("--fps", type=float, default=1.0, help="frames per second, 0.2-3 (default 1)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--bind", default="0.0.0.0", help="0.0.0.0 = LAN (iPhone); 127.0.0.1 = this Mac only")
    a = ap.parse_args()
    a.fps = max(0.2, min(3.0, a.fps))
    cert, key = os.path.join(CONF, "cert.pem"), os.path.join(CONF, "key.pem")
    with open(os.path.join(CONF, "password")) as f:
        password = f.read().strip()
    stream = Stream(a.host, a.fps)
    srv = http.server.ThreadingHTTPServer((a.bind, a.port), make_handler(stream, "motibeam", password))
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(cert, key)
    # Handshake in the handler thread, so one slow client cannot block accept().
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True, do_handshake_on_connect=False)
    srv.daemon_threads = True
    log("relay up: https://%s:%d/ (bind %s, %s fps)" % (lan_ip(), a.port, a.bind, a.fps))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stream.stop()
        log("relay down")


if __name__ == "__main__":
    sys.exit(main())
