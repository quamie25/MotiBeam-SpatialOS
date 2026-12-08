"""CircleBeam v2 agent: mutual-TLS signaling and the call state machine.

- Every connection is TLS (1.2+) with BOTH certificates verified against this
  unit's approved contacts, rebuilt per connection so a revocation applies at
  once. Plain TCP, unknown or revoked devices fail the handshake and produce no
  user-visible event.
- No audio code. A call only changes state. `on_media_consent(True, call_id)`
  fires when a call connects after a deliberate local action (the callee pressed
  Accept; the caller placed the call); `on_media_consent(False, call_id)` fires
  on every end. This is the hook a future microphone gate attaches to.
- No auto-answer: an incoming call rings until accept_call()/decline_call() or
  the ring timeout.
- Refuses to start unless the circlebeam_v2_enabled switch is on, and refuses
  to listen on all interfaces unless explicitly allowed.
"""
import os
import queue
import socket
import ssl
import threading
import time

from . import protocol
from .identity import fingerprint_of

_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV_VAR = "MOTIBEAM_CIRCLEBEAM_V2_ENABLED"
SWITCH_KEY = "circlebeam_v2_enabled"


def v2_enabled(config_path=None, env=None):
    import importlib.util
    spec = importlib.util.spec_from_file_location("_mb_voice_input_switch", os.path.join(_REPO, "voice_input.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.switch_enabled(SWITCH_KEY, ENV_VAR, config_path=config_path, env=env)


class Refused(Exception):
    pass


class _Conn:
    def __init__(self, agent, tls, fp):
        self.agent, self.tls, self.fp = agent, tls, fp
        self.rx = protocol.Receiver()
        self.wlock = threading.Lock()
        self.closed = False
        self.msg_times = []

    def send(self, data):
        with self.wlock:
            if self.closed:
                return False
            try:
                self.tls.sendall(data)
                return True
            except OSError:
                self.close()
                return False

    def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            self.tls.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.tls.close()
        except OSError:
            pass
        self.agent._conn_closed(self)

    def run(self):
        f = self.tls.makefile("rb")
        try:
            while not self.closed:
                line = f.readline(protocol.MAX_LINE + 1)
                if not line:
                    break
                now = time.time()
                self.msg_times = [t for t in self.msg_times if now - t < 60] + [now]
                if len(self.msg_times) > self.agent.max_msgs_per_min:
                    self.agent._event("peer_rate_limited", self.fp)
                    break
                try:
                    m = self.rx.parse(line.rstrip(b"\n"))
                except protocol.ProtocolError as e:
                    self.agent._event("peer_protocol_error", self.fp, str(e))
                    break
                self.agent._handle(self, m)
        except (OSError, ValueError):
            pass
        finally:
            self.close()


class Agent:
    def __init__(self, identity, contacts, bind_host, bind_port=0, ring_timeout=30.0,
                 on_media_consent=None, allow_all_interfaces=False, call_rate_s=10.0,
                 max_msgs_per_min=30):
        self.identity, self.contacts = identity, contacts
        self.bind_host, self.bind_port = bind_host, bind_port
        self.ring_timeout = ring_timeout
        self.on_media_consent = on_media_consent or (lambda active, call_id: None)
        self.allow_all_interfaces = allow_all_interfaces
        self.call_rate_s = call_rate_s
        self.max_msgs_per_min = max_msgs_per_min
        self.events = queue.Queue()
        self.lock = threading.RLock()
        self.conns = {}                  # fp -> _Conn
        self.call = None                 # dict(state, peer, call_id)
        self.last_incoming_call = {}
        self.rejected = 0
        self._srv = None
        self._stop = threading.Event()

    # ---------------------------------------------------------------- lifecycle
    def start(self, config_path=None, env=None):
        on, why = v2_enabled(config_path, env)
        if not on:
            raise Refused("CircleBeam v2 is switched off (%s)" % why)
        if self.bind_host in ("", "0.0.0.0", "::") and not self.allow_all_interfaces:
            raise Refused("refusing to listen on all interfaces; give the LAN address")
        s = socket.socket(socket.AF_INET6 if ":" in self.bind_host else socket.AF_INET)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((self.bind_host, self.bind_port))
        s.listen(8)
        s.settimeout(0.2)
        self._srv = s
        threading.Thread(target=self._accept_loop, name="circlebeam-accept", daemon=True).start()
        return self.address

    @property
    def address(self):
        return self._srv.getsockname()[:2] if self._srv else None

    def stop(self):
        self._stop.set()
        with self.lock:
            conns = list(self.conns.values())
        for c in conns:
            c.close()
        if self._srv:
            self._srv.close()

    # ---------------------------------------------------------------- TLS
    def _context(self, server, pinned_pems):
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER if server else ssl.PROTOCOL_TLS_CLIENT)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_REQUIRED
        ctx.load_cert_chain(self.identity.cert_path, self.identity.key_path)
        ctx.load_verify_locations(cadata="\n".join(pinned_pems))
        return ctx

    def _accept_loop(self):
        while not self._stop.is_set():
            try:
                raw, _ = self._srv.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            threading.Thread(target=self._serve, args=(raw,), daemon=True).start()

    def _serve(self, raw):
        raw.settimeout(5)
        pems = self.contacts.approved_pems()
        if not pems:
            self._reject(raw)
            return
        try:
            tls = self._context(True, pems).wrap_socket(raw, server_side=True)
        except (ssl.SSLError, OSError):
            self._reject(raw)
            return
        fp = fingerprint_of(ssl.DER_cert_to_PEM_cert(tls.getpeercert(binary_form=True)))
        if not self.contacts.is_approved(fp):
            self._reject(tls)
            return
        self._register(tls, fp)

    def _reject(self, sock):
        with self.lock:
            self.rejected += 1
        try:
            sock.close()
        except OSError:
            pass

    def connect(self, host, port, peer_fp):
        """Open (or reuse) the authenticated link to an approved contact."""
        with self.lock:
            c = self.conns.get(peer_fp)
            if c and not c.closed:
                return c
        pem = self.contacts.cert_for(peer_fp)
        if not pem:
            raise Refused("not an approved contact")
        raw = socket.create_connection((host, port), timeout=5)
        try:
            tls = self._context(False, [pem]).wrap_socket(raw)
        except (ssl.SSLError, OSError) as e:
            raw.close()
            raise Refused("peer refused or failed authentication (%s)" % type(e).__name__)
        fp = fingerprint_of(ssl.DER_cert_to_PEM_cert(tls.getpeercert(binary_form=True)))
        if fp != peer_fp:
            tls.close()
            raise Refused("peer certificate does not match the pinned contact")
        # With TLS 1.3 the server checks our certificate after the client
        # handshake completes: if it has not approved us, the link closes at once.
        return self._register(tls, fp)

    def _register(self, tls, fp):
        tls.settimeout(None)
        c = _Conn(self, tls, fp)
        with self.lock:
            old = self.conns.get(fp)
            self.conns[fp] = c
        if old:
            old.close()
        threading.Thread(target=c.run, name="circlebeam-conn", daemon=True).start()
        self._event("peer_connected", fp)
        return c

    def _conn_closed(self, c):
        with self.lock:
            if self.conns.get(c.fp) is c:
                del self.conns[c.fp]
            call = self.call
        if call and call["peer"] == c.fp:
            self._end_local(call["call_id"], "error", notify=False)
        self._event("peer_disconnected", c.fp)

    # ---------------------------------------------------------------- events
    def _event(self, kind, fp=None, detail=None):
        self.events.put((kind, fp, detail))

    def _send(self, fp, mtype, **fields):
        with self.lock:
            c = self.conns.get(fp)
        return bool(c) and c.send(protocol.make(mtype, **fields))

    # ---------------------------------------------------------------- user actions
    def place_call(self, peer_fp):
        with self.lock:
            if self.call:
                raise Refused("a call is already in progress")
            if peer_fp not in self.conns:
                raise Refused("not connected")
            cid = protocol.new_id()
            self.call = {"state": "outgoing", "peer": peer_fp, "call_id": cid}
        self._send(peer_fp, "CALL_REQUEST", call_id=cid)
        self._arm_ring_timer(cid)
        return cid

    def accept_call(self):
        with self.lock:
            call = self.call
            if not call or call["state"] != "incoming":
                raise Refused("no incoming call")
            call["state"] = "connected"
        self._send(call["peer"], "ACCEPT", call_id=call["call_id"])
        self._event("call_connected", call["peer"], call["call_id"])
        self.on_media_consent(True, call["call_id"])

    def decline_call(self):
        with self.lock:
            call = self.call
            if not call or call["state"] != "incoming":
                raise Refused("no incoming call")
            self.call = None
        self._send(call["peer"], "DECLINE", call_id=call["call_id"])
        self._event("call_declined", call["peer"], call["call_id"])

    def end_call(self):
        with self.lock:
            call = self.call
        if call:
            self._end_local(call["call_id"], "hangup", notify=True)

    def nudge(self, peer_fp):
        if not self._send(peer_fp, "NUDGE"):
            raise Refused("not connected")

    def revoke(self, peer_fp):
        self.contacts.revoke(peer_fp)
        with self.lock:
            c = self.conns.get(peer_fp)
        if c:
            c.close()
        self._event("contact_revoked", peer_fp)

    # ---------------------------------------------------------------- internals
    def _arm_ring_timer(self, cid):
        t = threading.Timer(self.ring_timeout, self._ring_timeout, args=(cid,))
        t.daemon = True
        t.start()

    def _ring_timeout(self, cid):
        with self.lock:
            call = self.call
            ringing = call and call["call_id"] == cid and call["state"] in ("incoming", "outgoing")
        if ringing:
            self._end_local(cid, "timeout", notify=True)

    def _end_local(self, cid, reason, notify):
        with self.lock:
            call = self.call
            if not call or call["call_id"] != cid:
                return
            self.call = None
        if notify:
            self._send(call["peer"], "END", call_id=cid, reason=reason)
        if call["state"] == "connected":
            self.on_media_consent(False, cid)
        self._event("call_ended", call["peer"], reason)

    def _handle(self, conn, m):
        t, fp = m["type"], conn.fp
        if t == "PING":
            conn.send(protocol.make("PONG"))
        elif t == "NUDGE":
            self._event("nudge", fp)
        elif t == "CALL_REQUEST":
            now = time.time()
            with self.lock:
                too_soon = now - self.last_incoming_call.get(fp, 0) < self.call_rate_s
                self.last_incoming_call[fp] = now
                busy = self.call is not None
                if not (too_soon or busy):
                    self.call = {"state": "incoming", "peer": fp, "call_id": m["call_id"]}
            if too_soon or busy:
                conn.send(protocol.make("END", call_id=m["call_id"], reason="busy"))
                self._event("call_rejected_busy" if busy else "call_rate_limited", fp)
                return
            self._event("incoming_call", fp, m["call_id"])
            self._arm_ring_timer(m["call_id"])
        elif t in ("ACCEPT", "DECLINE", "END"):
            with self.lock:
                call = self.call
                mine = call and call["peer"] == fp and call["call_id"] == m["call_id"]
            if not mine:
                return
            if t == "ACCEPT" and call["state"] == "outgoing":
                with self.lock:
                    call["state"] = "connected"
                self._event("call_connected", fp, call["call_id"])
                self.on_media_consent(True, call["call_id"])   # caller's consent: placing the call
            elif t == "DECLINE" and call["state"] == "outgoing":
                with self.lock:
                    self.call = None
                self._event("call_declined", fp, call["call_id"])
            elif t == "END":
                self._end_local(call["call_id"], m.get("reason", "hangup"), notify=False)

