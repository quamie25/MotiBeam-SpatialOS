#!/usr/bin/env python3
"""
MotiBeam Notification Bridge -- ancs4linux -> wall-card spool.

ancs4linux-observer owns the Bluetooth side (bonding, ANCS subscription,
PreExisting filtering, resubscribe on reconnect). It publishes on the SYSTEM
bus:
    ancs4linux.Observer.ShowNotification(json: s)
    ancs4linux.Observer.DismissNotification(id: u)

This bridge is the only piece MotiBeam owns on the ingestion side. It:
  * applies the existing Notification Beam config
    (~/.config/motibeam/notification_beam.json: quiet hours, allow/block
    lists, privacy mode, preview length, card seconds),
  * drops duplicates (iOS "Modified" re-sends, observer restarts),
  * appends cards to the SAME spool the renderer already reads
    (/tmp/motibeam_notifications/queue.json, unchanged format + extra keys),
  * records removals in dismissed.json so the renderer can take a card down
    when the phone clears it (call answered/declined, message read),
  * writes status.json (observer present? last event?) for diagnostics.

It never touches Bluetooth and never touches the render loop. Either side
can restart independently.

Privacy: notification text is written only to the local spool in /tmp
(RAM-backed, cleared on reboot). The journal gets app name + ids only,
never titles or bodies.
"""

import hashlib
import json
import os
import re
import signal
import sys
import tempfile
import time
from datetime import datetime

import dbus
import dbus.mainloop.glib
from gi.repository import GLib

OBSERVER_NAME = "ancs4linux.Observer"
OBSERVER_IFACE = "ancs4linux.Observer"

SPOOL_DIR = os.environ.get("MOTIBEAM_SPOOL_DIR", "/tmp/motibeam_notifications")
SPOOL_FILE = os.path.join(SPOOL_DIR, "queue.json")
DISMISS_FILE = os.path.join(SPOOL_DIR, "dismissed.json")
STATUS_FILE = os.path.join(SPOOL_DIR, "status.json")
SPOOL_MAX = 20
DISMISS_MAX = 100

STATE_DIR = os.path.expanduser("~/.local/state/motibeam")
SEEN_FILE = os.path.join(STATE_DIR, "bridge_seen.json")
SEEN_TTL = 15 * 60  # identical content within 15 min = duplicate

CONFIG_PATH = os.path.expanduser("~/.config/motibeam/notification_beam.json")
DEFAULT_CONFIG = {
    "enabled": True,
    "quiet_hours": {"start": "22:00", "end": "07:00"},
    "calls_bypass_quiet_hours": False,
    "app_allowlist": [],
    "app_blocklist": ["software update", "system"],
    "privacy_mode": "full",
    "max_preview_chars": 120,
    "card_seconds": 12,
}

CALL_APPS = ("com.apple.mobilephone", "com.apple.facetime", "com.apple.incomingcallui")
APP_NAMES = {
    "com.apple.mobilesms": "Messages",
    "com.apple.mobilephone": "Phone",
    "com.apple.facetime": "FaceTime",
    "com.apple.mobilecal": "Calendar",
    "com.apple.mobilemail": "Mail",
    "com.apple.mobilemessenger": "Messages",
    "net.whatsapp.whatsapp": "WhatsApp",
    "com.apple.mobileslideshow": "Photos",
    "com.apple.reminders": "Reminders",
}


def log(*a):
    print("[bridge]", *a, flush=True)


# ------------------------------------------------------------------ files
def _atomic_write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _read_json_list(path):
    try:
        with open(path) as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []


# ------------------------------------------------------------------ config
def load_config():
    try:
        with open(CONFIG_PATH) as f:
            cfg = json.load(f)
        merged = dict(DEFAULT_CONFIG)
        merged.update(cfg)
        return merged
    except FileNotFoundError:
        try:
            os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
            with open(CONFIG_PATH, "w") as f:
                json.dump(DEFAULT_CONFIG, f, indent=2)
        except Exception:
            pass
        return dict(DEFAULT_CONFIG)
    except Exception as e:
        log("config error", e, "- using defaults")
        return dict(DEFAULT_CONFIG)


def in_quiet_hours(cfg, now=None):
    try:
        qh = cfg.get("quiet_hours") or {}
        start, end = qh.get("start"), qh.get("end")
        if not start or not end:
            return False
        now = now or datetime.now()
        cur = now.hour * 60 + now.minute
        sh, sm = (int(x) for x in start.split(":"))
        eh, em = (int(x) for x in end.split(":"))
        s, e = sh * 60 + sm, eh * 60 + em
        return (s <= cur < e) if s <= e else (cur >= s or cur < e)
    except Exception:
        return False


def app_filtered(cfg, *names):
    allow = [a.lower() for a in cfg.get("app_allowlist") or []]
    block = [b.lower() for b in cfg.get("app_blocklist") or []]
    ns = [(n or "").lower() for n in names]
    if any(b in n for b in block for n in ns):
        return True
    if allow and not any(a in n for a in allow for n in ns):
        return True
    return False


def friendly_app(app_id, app_name):
    a = (app_id or "").lower()
    if a in APP_NAMES:
        return APP_NAMES[a]
    if app_name and app_name != "<not installed>":
        return app_name
    return app_id.split(".")[-1].title() if app_id else "Phone"


def _strip(t):
    return re.sub(r"<[^>]+>", "", t or "").replace("⁨", "").replace("⁩", "").strip()


# ------------------------------------------------------------------ dedupe
class Seen:
    """Content-hash memory with TTL, persisted across bridge restarts."""

    def __init__(self, path=SEEN_FILE, ttl=SEEN_TTL):
        self.path, self.ttl = path, ttl
        self.items = {}
        try:
            with open(path) as f:
                data = json.load(f)
            if isinstance(data, dict):
                self.items = {k: float(v) for k, v in data.items()}
        except Exception:
            pass
        self._prune()

    def _prune(self):
        cutoff = time.time() - self.ttl
        self.items = {k: v for k, v in self.items.items() if v >= cutoff}

    def check_and_add(self, key):
        self._prune()
        if key in self.items:
            return True
        self.items[key] = time.time()
        try:
            _atomic_write_json(self.path, self.items)
        except Exception as e:
            log("seen save failed:", e)
        return False


def content_key(device, app_id, title, body):
    raw = "%s|%s|%s|%s" % (device, app_id, title, body)
    return hashlib.sha1(raw.encode("utf-8", "replace")).hexdigest()


# ------------------------------------------------------------------ bridge
class Bridge:
    def __init__(self):
        self.seen = Seen()
        self.shown_ids = {}  # observer id -> content key currently on spool
        self.status = {
            "observer_present": False,
            "started": time.time(),
            "last_event": None,
            "shown": 0,
            "duplicates": 0,
            "filtered": 0,
            "dismissed": 0,
        }

    def write_status(self):
        self.status["updated"] = time.time()
        try:
            _atomic_write_json(STATUS_FILE, self.status)
        except Exception:
            pass

    # ---- signal handlers
    def on_show(self, payload):
        try:
            data = json.loads(str(payload))
        except Exception as e:
            log("bad ShowNotification payload:", e)
            return
        try:
            self.handle_show(data)
        except Exception as e:
            log("show handler error:", type(e).__name__, e)
        self.write_status()

    def on_dismiss(self, nid):
        try:
            self.handle_dismiss(int(nid))
        except Exception as e:
            log("dismiss handler error:", e)
        self.write_status()

    def handle_show(self, d, now=None):
        now = now or time.time()
        self.status["last_event"] = now
        nid = int(d.get("id", 0))
        app_id = str(d.get("app_id") or "")
        app = friendly_app(app_id, str(d.get("app_name") or ""))
        title = _strip(d.get("title"))
        body = _strip(d.get("body"))
        device = str(d.get("device_handle") or "")
        is_call = app_id.lower() in CALL_APPS

        key = content_key(device, app_id, title, body)
        if self.shown_ids.get(nid) == key or self.seen.check_and_add(key):
            self.status["duplicates"] += 1
            log("duplicate dropped: id=%d app=%s" % (nid, app))
            return None

        cfg = load_config()
        if not cfg.get("enabled", True):
            self.status["filtered"] += 1
            return None
        if in_quiet_hours(cfg) and not (is_call and cfg.get("calls_bypass_quiet_hours")):
            self.status["filtered"] += 1
            log("quiet hours - suppressed: app=%s" % app)
            return None
        if app_filtered(cfg, app, app_id):
            self.status["filtered"] += 1
            log("filtered app: %s" % app)
            return None

        mode = cfg.get("privacy_mode", "full")
        limit = int(cfg.get("max_preview_chars", 120))
        if mode == "count":
            title, body = app, "1 notification"
        elif mode == "title":
            body = ""
        if len(body) > limit:
            body = body[: max(0, limit - 3)] + "..."

        entry = {
            "ts": now,
            "id": nid,
            "app": app,
            "app_id": app_id,
            "title": title or app,
            "body": body,
            "card_seconds": int(cfg.get("card_seconds", 12)),
            "category": "call" if is_call else "message",
            "source": "ancs4linux",
        }
        q = _read_json_list(SPOOL_FILE)
        q.append(entry)
        _atomic_write_json(SPOOL_FILE, q[-SPOOL_MAX:])
        self.shown_ids[nid] = key
        if len(self.shown_ids) > 200:
            for k in list(self.shown_ids)[:-200]:
                del self.shown_ids[k]
        self.status["shown"] += 1
        log(">> WALL: id=%d app=%s category=%s" % (nid, app, entry["category"]))
        return entry

    def handle_dismiss(self, nid, now=None):
        now = now or time.time()
        self.status["last_event"] = now
        if nid not in self.shown_ids:
            return False  # never reached the wall (pre-existing / filtered)
        self.shown_ids.pop(nid, None)
        d = _read_json_list(DISMISS_FILE)
        d.append({"id": nid, "ts": now})
        _atomic_write_json(DISMISS_FILE, d[-DISMISS_MAX:])
        self.status["dismissed"] += 1
        log("<< removed: id=%d" % nid)
        return True

    def on_owner_changed(self, name, old, new):
        if name != OBSERVER_NAME:
            return
        present = bool(new)
        self.status["observer_present"] = present
        log("ancs4linux observer", "UP" if present else "DOWN")
        self.write_status()


def main():
    dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
    bus = dbus.SystemBus()
    bridge = Bridge()
    load_config()

    # Match on interface+member, not on a unique sender name: survives
    # observer restarts without re-subscribing.
    bus.add_signal_receiver(bridge.on_show, signal_name="ShowNotification",
                            dbus_interface=OBSERVER_IFACE)
    bus.add_signal_receiver(bridge.on_dismiss, signal_name="DismissNotification",
                            dbus_interface=OBSERVER_IFACE)
    bus.add_signal_receiver(bridge.on_owner_changed, signal_name="NameOwnerChanged",
                            dbus_interface="org.freedesktop.DBus",
                            arg0=OBSERVER_NAME)
    try:
        bridge.status["observer_present"] = bool(bus.name_has_owner(OBSERVER_NAME))
    except Exception:
        pass
    log("READY. observer present=%s. spool=%s" % (bridge.status["observer_present"], SPOOL_FILE))
    bridge.write_status()

    loop = GLib.MainLoop()
    for s in (signal.SIGTERM, signal.SIGINT):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, s, lambda *a: (loop.quit(), False)[1])
    loop.run()
    log("stopped")


if __name__ == "__main__":
    sys.exit(main())
