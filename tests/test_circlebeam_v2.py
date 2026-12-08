"""CircleBeam v2 signaling with isolated, simulated endpoints (localhost only).

    python3 -m unittest tests.test_circlebeam_v2 -v

Each simulated unit has its own temporary identity, contacts and config; all
traffic stays on 127.0.0.1. No audio device is touched: the media-consent hook
is a recorder standing in for the future microphone gate.
"""
import ast
import json
import os
import shutil
import socket
import ssl
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from circlebeam import protocol                       # noqa: E402
from circlebeam.agent import Agent, Refused           # noqa: E402
from circlebeam.contacts import ContactStore, PairingError  # noqa: E402
from circlebeam.identity import ensure_identity       # noqa: E402


class Unit:
    """One simulated MotiBeam unit."""

    def __init__(self, base, name, enabled=True, ring_timeout=1.0, call_rate_s=0.0):
        self.dir = os.path.join(base, name)
        os.makedirs(self.dir)
        self.cfg = os.path.join(self.dir, "notification_beam.json")
        with open(self.cfg, "w") as f:
            json.dump({"circlebeam_v2_enabled": enabled}, f)
        self.id = ensure_identity(os.path.join(self.dir, "identity"))
        self.contacts = ContactStore(os.path.join(self.dir, "contacts.json"))
        self.consent = []
        self.agent = Agent(self.id, self.contacts, "127.0.0.1", ring_timeout=ring_timeout,
                           on_media_consent=lambda active, cid: self.consent.append(active),
                           call_rate_s=call_rate_s)

    def start(self):
        return self.agent.start(config_path=self.cfg, env={})

    def approve(self, other):
        return self.contacts.approve(other.id.cert_pem, "contact", other.id.short_code)

    def wait(self, kind, timeout=3.0):
        end = time.time() + timeout
        while time.time() < end:
            try:
                ev = self.agent.events.get(timeout=0.05)
            except Exception:
                continue
            if ev[0] == kind:
                return ev
        raise AssertionError("no %s event" % kind)

    def drain(self):
        out = []
        while not self.agent.events.empty():
            out.append(self.agent.events.get())
        return out


def eventually(pred, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.02)
    return False


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.units = []

    def tearDown(self):
        for u in self.units:
            u.agent.stop()
        shutil.rmtree(self.tmp)

    def unit(self, name, **kw):
        u = Unit(self.tmp, name, **kw)
        self.units.append(u)
        return u

    def paired(self):
        a, b = self.unit("a"), self.unit("b")
        a.approve(b)
        b.approve(a)
        host, port = b.start()
        a.start()
        a.agent.connect(host, port, b.id.fingerprint)
        b.wait("peer_connected")
        a.wait("peer_connected")
        return a, b


class Identity(Base):
    def test_identity_private_and_distinct(self):
        a, b = self.unit("a"), self.unit("b")
        self.assertNotEqual(a.id.fingerprint, b.id.fingerprint)
        self.assertEqual(os.stat(a.id.key_path).st_mode & 0o777, 0o600)
        self.assertEqual(os.stat(os.path.dirname(a.id.key_path)).st_mode & 0o777, 0o700)
        again = ensure_identity(os.path.dirname(a.id.key_path))
        self.assertEqual(again.fingerprint, a.id.fingerprint)

    def test_revoked_contact_leaves_the_trust_store(self):
        a, b = self.unit("a"), self.unit("b")
        fp = a.approve(b)
        self.assertEqual(a.contacts.approved_pems(), [b.id.cert_pem])
        a.contacts.revoke(fp)
        self.assertEqual(a.contacts.approved_pems(), [])
        self.assertFalse(a.contacts.is_approved(fp))
        self.assertIsNone(a.contacts.cert_for(fp))
        reloaded = ContactStore(a.contacts.path)
        self.assertFalse(reloaded.is_approved(fp), "revocation persists")

    def test_approval_needs_the_confirmation_code(self):
        a, b = self.unit("a"), self.unit("b")
        with self.assertRaises(PairingError):
            a.contacts.approve(b.id.cert_pem, "x", "0000-0000-0000")
        self.assertFalse(a.contacts.is_approved(b.id.fingerprint))
        self.assertEqual(os.stat(a.contacts.path).st_mode & 0o777 if os.path.exists(a.contacts.path) else 0o600, 0o600)


class MutualApproval(Base):
    def assert_no_link(self, a, b):
        host, port = b.agent.address
        try:
            a.agent.connect(host, port, b.id.fingerprint)
        except Refused:
            pass
        # TLS 1.3: the client handshake may finish before the server rejects;
        # the link must then close at once and never carry a message.
        self.assertTrue(eventually(lambda: b.id.fingerprint not in a.agent.conns, 2.0))
        self.assertNotIn(a.id.fingerprint, b.agent.conns)
        self.assertTrue(eventually(lambda: b.agent.rejected >= 1))
        self.assertFalse(any(e[0] in ("incoming_call", "nudge", "peer_connected") for e in b.drain()))

    def test_one_sided_approval_is_refused(self):
        a, b = self.unit("a"), self.unit("b")
        a.approve(b)                 # only A approved B
        b.start()
        a.start()
        self.assert_no_link(a, b)

    def test_unknown_device_is_refused(self):
        a, b, c = self.unit("a"), self.unit("b"), self.unit("c")
        a.approve(b)
        b.approve(a)
        c.approve(b)                 # C trusts B, but B never approved C
        b.start()
        c.start()
        self.assert_no_link(c, b)

    def test_plain_tcp_is_refused(self):
        a, b = self.unit("a"), self.unit("b")
        b.approve(a)
        host, port = b.start()
        s = socket.create_connection((host, port))
        s.sendall(protocol.make("CALL_REQUEST", call_id=protocol.new_id()))
        s.settimeout(3)
        try:
            data = s.recv(100)
        except OSError:
            data = b""
        s.close()
        self.assertTrue(eventually(lambda: b.agent.rejected >= 1))
        self.assertFalse(any(e[0] == "incoming_call" for e in b.drain()))
        self.assertNotIn(b"CALL", data)

    def test_tls_client_without_certificate_is_refused(self):
        a, b = self.unit("a"), self.unit("b")
        b.approve(a)
        host, port = b.start()
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE           # an anonymous client, no certificate
        raw = socket.create_connection((host, port))
        try:
            t = ctx.wrap_socket(raw)
            t.sendall(protocol.make("NUDGE"))
            t.settimeout(2)
            t.recv(10)
        except (ssl.SSLError, OSError):
            pass
        raw.close()
        self.assertTrue(eventually(lambda: b.agent.rejected >= 1))
        self.assertEqual(b.agent.conns, {})
        self.assertFalse(any(e[0] in ("nudge", "peer_connected") for e in b.drain()))

    def test_cannot_call_a_non_contact(self):
        a = self.unit("a")
        a.start()
        with self.assertRaises(Refused):
            a.agent.connect("127.0.0.1", 9, "f" * 64)

    def test_mutual_approval_connects(self):
        a, b = self.paired()
        self.assertIn(b.id.fingerprint, a.agent.conns)
        self.assertIn(a.id.fingerprint, b.agent.conns)


class Calls(Base):
    def test_accept_then_end(self):
        a, b = self.paired()
        cid = a.agent.place_call(b.id.fingerprint)
        ev = b.wait("incoming_call")
        self.assertEqual(ev[2], cid)
        self.assertEqual(b.consent, [], "no media consent before the callee accepts")
        self.assertEqual(a.consent, [], "no media consent for the caller before the callee accepts")
        b.agent.accept_call()
        a.wait("call_connected")
        self.assertEqual(b.consent, [True])
        self.assertTrue(eventually(lambda: a.consent == [True]))
        a.agent.end_call()
        b.wait("call_ended")
        self.assertTrue(eventually(lambda: b.consent == [True, False] and a.consent == [True, False]))
        self.assertIsNone(a.agent.call)
        self.assertIsNone(b.agent.call)

    def test_decline(self):
        a, b = self.paired()
        a.agent.place_call(b.id.fingerprint)
        b.wait("incoming_call")
        b.agent.decline_call()
        a.wait("call_declined")
        self.assertEqual(a.consent + b.consent, [])
        self.assertIsNone(a.agent.call)

    def test_no_auto_answer_ring_timeout(self):
        a, b = self.paired()
        a.agent.place_call(b.id.fingerprint)
        b.wait("incoming_call")
        b.wait("call_ended", timeout=4)          # ring_timeout = 1 s
        self.assertTrue(eventually(lambda: a.agent.call is None and b.agent.call is None, 4))
        self.assertEqual(a.consent + b.consent, [], "an unanswered call never grants media consent")

    def test_busy(self):
        a, b = self.paired()
        c = self.unit("c")
        c.approve(b)
        b.approve(c)
        c.start()
        c.agent.connect(*b.agent.address, b.id.fingerprint)
        b.wait("peer_connected")
        a.agent.place_call(b.id.fingerprint)
        b.wait("incoming_call")
        c.agent.place_call(b.id.fingerprint)
        c.wait("call_ended")
        self.assertEqual(b.agent.call["peer"], a.id.fingerprint)

    def test_nudge(self):
        a, b = self.paired()
        a.agent.nudge(b.id.fingerprint)
        ev = b.wait("nudge")
        self.assertEqual(ev[1], a.id.fingerprint)

    def test_peer_drop_ends_call_and_consent(self):
        a, b = self.paired()
        a.agent.place_call(b.id.fingerprint)
        b.wait("incoming_call")
        b.agent.accept_call()
        a.wait("call_connected")
        a.agent.stop()
        self.assertTrue(eventually(lambda: b.agent.call is None and b.consent == [True, False], 4))


class Revocation(Base):
    def test_revoke_closes_and_refuses(self):
        a, b = self.paired()
        b.agent.revoke(a.id.fingerprint)
        self.assertTrue(eventually(lambda: b.id.fingerprint not in a.agent.conns))
        host, port = b.agent.address
        try:
            a.agent.connect(host, port, b.id.fingerprint)
        except Refused:
            pass
        self.assertTrue(eventually(lambda: b.id.fingerprint not in a.agent.conns, 2.0))
        self.assertNotIn(a.id.fingerprint, b.agent.conns)


class RevocationRace(Base):
    def test_revocation_during_handshake_is_caught_after_tls(self):
        """The trust store is built when a connection arrives. If the contact is
        revoked between that moment and the end of the handshake, TLS still
        succeeds with the stale store; the post-handshake approval check must
        then refuse the link (second layer)."""
        a, b = self.unit("a"), self.unit("b")
        a.approve(b)
        fp_a = b.approve(a)
        stale = b.contacts.approved_pems()           # snapshot includes A
        host, port = b.start()
        a.start()
        b.contacts.revoke(fp_a)                       # revoked mid-handshake
        b.contacts.approved_pems = lambda: stale      # the server still uses the old snapshot
        try:
            a.agent.connect(host, port, b.id.fingerprint)
        except Refused:
            pass
        self.assertTrue(eventually(lambda: b.agent.rejected >= 1))
        self.assertNotIn(fp_a, b.agent.conns)
        self.assertTrue(eventually(lambda: b.id.fingerprint not in a.agent.conns, 2.0))
        self.assertFalse(any(e[0] == "peer_connected" for e in b.drain()))


class Schema(unittest.TestCase):
    def test_rejects_free_text_and_unknown(self):
        good = json.loads(protocol.make("NUDGE"))
        for extra in ({"text": "hello"}, {"name": "x"}, {"answer": "fine"}, {"wellness": 3}):
            m = dict(good, **extra)
            with self.assertRaises(protocol.ProtocolError):
                protocol.validate_shape(m)
        for t in ("WELLNESS_RESPONSE", "EDUCATION_ANSWER", "PRESENCE_CALL", "MESSAGE"):
            with self.assertRaises(protocol.ProtocolError):
                protocol.validate_shape(dict(good, type=t))

    def test_replay_and_clock(self):
        rx = protocol.Receiver()
        line = protocol.make("NUDGE").rstrip(b"\n")
        rx.parse(line)
        with self.assertRaises(protocol.ProtocolError):
            rx.parse(line)
        old = protocol.make("NUDGE", now=time.time() - 3600).rstrip(b"\n")
        with self.assertRaises(protocol.ProtocolError):
            rx.parse(old)
        with self.assertRaises(protocol.ProtocolError):
            rx.parse(b"x" * (protocol.MAX_LINE + 1))


class EndToEndProtocol(Base):
    def test_disallowed_field_closes_link(self):
        a, b = self.paired()
        c = a.agent.conns[b.id.fingerprint]
        bad = json.loads(protocol.make("NUDGE"))
        bad["text"] = "private words"
        c.send((json.dumps(bad) + "\n").encode())
        b.wait("peer_protocol_error")
        self.assertTrue(eventually(lambda: a.id.fingerprint not in b.agent.conns))
        self.assertFalse(any(e[0] == "nudge" for e in b.drain()))

    def test_replayed_message_closes_link(self):
        a, b = self.paired()
        c = a.agent.conns[b.id.fingerprint]
        m = protocol.make("NUDGE")
        c.send(m)
        b.wait("nudge")
        c.send(m)
        b.wait("peer_protocol_error")


class Switch(Base):
    def test_off_by_default_and_env_can_only_switch_off(self):
        u = self.unit("a", enabled=False)
        with self.assertRaises(Refused):
            u.agent.start(config_path=u.cfg, env={})
        v = self.unit("b", enabled=True)
        with self.assertRaises(Refused):
            v.agent.start(config_path=v.cfg, env={"MOTIBEAM_CIRCLEBEAM_V2_ENABLED": "false"})
        w = self.unit("c", enabled=True)
        missing = os.path.join(self.tmp, "nope.json")
        with self.assertRaises(Refused):
            w.agent.start(config_path=missing, env={})

    def test_refuses_all_interfaces(self):
        u = self.unit("a")
        u.agent.bind_host = "0.0.0.0"
        with self.assertRaises(Refused):
            u.start()


class Static(unittest.TestCase):
    PKG = os.path.join(ROOT, "circlebeam")
    BANNED = {"sounddevice", "pyaudio", "vosk", "speech_recognition", "whisper", "alsaaudio", "cv2",
              "picamera2", "pygame", "subprocess_audio"}

    def test_no_audio_or_camera_imports(self):
        for fn in os.listdir(self.PKG):
            if not fn.endswith(".py"):
                continue
            tree = ast.parse(open(os.path.join(self.PKG, fn)).read())
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.Import):
                    names = [a.name.split(".")[0] for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    names = [node.module.split(".")[0]]
                self.assertFalse(set(names) & self.BANNED, "%s imports %s" % (fn, names))
            src = open(os.path.join(self.PKG, fn)).read()
            for word in ("arecord", "pw-record", "parecord", "5555", "/dev/snd", "/dev/video"):
                self.assertNotIn(word, src, "%s mentions %s" % (fn, word))

    def test_tls_required(self):
        src = open(os.path.join(self.PKG, "agent.py")).read()
        self.assertIn("ssl.CERT_REQUIRED", src)
        self.assertIn("TLSVersion.TLSv1_2", src)
        self.assertNotIn("CERT_NONE", src)


if __name__ == "__main__":
    unittest.main()
