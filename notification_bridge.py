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
# Delivery metrics: one JSON object per line. Metadata only -- never title or
# body text. Persistent (survives reboot) so pilot runs can be reviewed.
METRICS_FILE = os.path.join(STATE_DIR, "delivery_metrics.jsonl")
METRICS_MAX_BYTES = 5 * 1024 * 1024

ANCS_NS_UUID = "9fbf120d-6301-42d9-8c58-25e699a21dbd"
# ANCS CategoryID -> wall category
ANCS_CATEGORY = {1: "call", 2: "missed_call", 3: "voicemail"}
# iOS sends an undocumented category 12 for a call already in progress
# (seen live 2026-12-07 right after answering). It is not a ringing call and
# must not put a "call" card on the wall for the whole conversation.
ANCS_ACTIVE_CALL = 12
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


def metric(event, **fields):
    """Append one metadata-only record to the metrics log."""
    rec = {"t": round(time.time(), 3), "event": event}
    rec.update({k: v for k, v in fields.items() if v is not None})
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        if os.path.exists(METRICS_FILE) and os.path.getsize(METRICS_FILE) > METRICS_MAX_BYTES:
            os.replace(METRICS_FILE, METRICS_FILE + ".1")
        with open(METRICS_FILE, "a") as f:
            f.write(json.dumps(rec) + "\n")
    except Exception as e:
        log("metrics write failed:", e)
    return rec


def ancs_date_epoch(s):
    """ANCS Date attribute ('yyyyMMdd'T'HHmmSS', phone local time) -> epoch."""
    try:
        return time.mktime(time.strptime(s.strip()[:15], "%Y%m%dT%H%M%S"))
    except Exception:
        return None


def device_tag(path):
    """Short stable tag for a BlueZ device path (no raw MAC in metrics)."""
    return hashlib.sha1(str(path).encode()).hexdigest()[:8]


def content_key(device, app_id, title, body):
    raw = "%s|%s|%s|%s" % (device, app_id, title, body)
    return hashlib.sha1(raw.encode("utf-8", "replace")).hexdigest()


# ------------------------------------------------------------------ bridge
class Bridge:
    def __init__(self):
        self.seen = Seen()
        self.shown_ids = {}  # observer id -> content key currently on spool
        self.shown_meta = {}  # observer id -> (category, shown_at) for removal timing
        self.bt_down_at = {}  # device tag -> time link went down (reconnect timing)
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
        ancs_cat = int(d.get("category", -1))
        if ancs_cat in ANCS_CATEGORY:
            category = ANCS_CATEGORY[ancs_cat]
        elif ancs_cat == ANCS_ACTIVE_CALL:
            category = "active_call"
        elif app_id.lower() in CALL_APPS:
            category = "call"
        else:
            category = "message"
        is_call = category == "call"

        sent = ancs_date_epoch(str(d.get("date") or ""))
        ns_rx = float(d.get("ns_received") or 0) or None
        m = dict(id=nid, app=app, category=category, ancs_category=ancs_cat,
                 title_chars=len(title), body_chars=len(body),
                 latency_s=round(now - sent, 1) if sent else None,
                 pi_pipeline_ms=int((now - ns_rx) * 1000) if ns_rx else None)

        key = content_key(device, app_id, title, body)
        # A ringing call is always new: the same caller ringing again within
        # the dedupe window must still reach the wall (seen live 2026-12-07:
        # second test call dropped as duplicate). Only the per-id check applies.
        if is_call:
            dup = self.shown_ids.get(nid) == key
        else:
            dup = self.shown_ids.get(nid) == key or self.seen.check_and_add(key)
        if dup:
            self.status["duplicates"] += 1
            log("duplicate dropped: id=%d app=%s" % (nid, app))
            metric("duplicate", **m)
            return None

        cfg = load_config()
        reason = None
        if not cfg.get("enabled", True):
            reason = "disabled"
        elif ancs_cat == ANCS_ACTIVE_CALL:
            reason = "active_call"
        elif in_quiet_hours(cfg) and not (is_call and cfg.get("calls_bypass_quiet_hours")):
            reason = "quiet_hours"
        elif app_filtered(cfg, app, app_id):
            reason = "app_filter"
        if reason:
            self.status["filtered"] += 1
            log("filtered (%s): app=%s" % (reason, app))
            metric("filtered", reason=reason, **m)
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
            "category": category,
            "source": "ancs4linux",
        }
        if sent:
            entry["phone_ts"] = sent
        q = _read_json_list(SPOOL_FILE)
        q.append(entry)
        _atomic_write_json(SPOOL_FILE, q[-SPOOL_MAX:])
        self.shown_ids[nid] = key
        if len(self.shown_ids) > 200:
            for k in list(self.shown_ids)[:-200]:
                del self.shown_ids[k]
        self.shown_meta[nid] = (category, now)
        if len(self.shown_meta) > 200:
            for k in list(self.shown_meta)[:-200]:
                del self.shown_meta[k]
        self.status["shown"] += 1
        log(">> WALL: id=%d app=%s category=%s latency=%ss" % (nid, app, category, m["latency_s"]))
        metric("shown", **m)
        return entry

    def handle_dismiss(self, nid, now=None):
        now = now or time.time()
        self.status["last_event"] = now
        if nid not in self.shown_ids:
            metric("removed_unshown", id=nid)  # pre-existing / filtered
            return False
        self.shown_ids.pop(nid, None)
        cat, shown_at = self.shown_meta.pop(nid, (None, None))
        metric("removed", id=nid, category=cat,
               on_wall_s=round(now - shown_at, 1) if shown_at else None)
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
        metric("observer_up" if present else "observer_down")
        self.write_status()

    # ---- BlueZ link + ANCS subscription evidence (read-only observation)
    def on_bluez_props(self, iface, changed, invalidated, path=None):
        try:
            now = time.time()
            if iface == "org.bluez.Device1" and "ServicesResolved" in changed and "Connected" in changed:
                self.on_bluez_props(iface, {"Connected": changed["Connected"]}, invalidated, path)
                self.on_bluez_props(iface, {"ServicesResolved": changed["ServicesResolved"]}, invalidated, path)
                return
            if iface == "org.bluez.Device1" and "Connected" in changed:
                tag = device_tag(path)
                if bool(changed["Connected"]):
                    down = self.bt_down_at.pop(tag, None)
                    self.status["phone_connected"] = True
                    metric("bt_connected", device=tag,
                           down_for_s=round(now - down, 1) if down else None)
                    log("phone link UP dev=%s" % tag)
                else:
                    self.bt_down_at[tag] = now
                    self.status["phone_connected"] = False
                    self.status["ancs_subscribed"] = False
                    metric("bt_disconnected", device=tag)
                    log("phone link DOWN dev=%s" % tag)
            elif iface == "org.bluez.Device1" and "ServicesResolved" in changed:
                # ATT bearer (what ANCS rides on). Can drop while Connected stays true.
                tag = device_tag(path)
                up = bool(changed["ServicesResolved"])
                self.status["att_up"] = up
                if not up:
                    self.status["ancs_subscribed"] = False
                metric("att_up" if up else "att_down", device=tag)
                log("ATT/GATT link %s dev=%s" % ("UP" if up else "DOWN", tag))
            elif iface == "org.bluez.GattCharacteristic1" and "Notifying" in changed:
                ch = dbus.Interface(dbus.SystemBus().get_object("org.bluez", path),
                                    "org.freedesktop.DBus.Properties")
                uuid = str(ch.Get("org.bluez.GattCharacteristic1", "UUID")).lower()
                if uuid != ANCS_NS_UUID:
                    return
                tag = device_tag(str(path).split("/service")[0])
                on = bool(changed["Notifying"])
                self.status["ancs_subscribed"] = on
                if on:
                    self.status["ancs_subscribed_at"] = now
                metric("ancs_subscribed" if on else "ancs_unsubscribed", device=tag)
                log("ANCS subscription %s dev=%s" % ("ON" if on else "OFF", tag))
            else:
                return
            self.write_status()
        except Exception as e:
            log("bluez watch error:", e)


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
    bus.add_signal_receiver(bridge.on_bluez_props, signal_name="PropertiesChanged",
                            dbus_interface="org.freedesktop.DBus.Properties",
                            bus_name="org.bluez", path_keyword="path")
    try:
        bridge.status["observer_present"] = bool(bus.name_has_owner(OBSERVER_NAME))
    except Exception:
        pass
    # Snapshot current link / subscription state at startup.
    try:
        objs = dbus.Interface(bus.get_object("org.bluez", "/"),
                              "org.freedesktop.DBus.ObjectManager").GetManagedObjects()
        bridge.status["phone_connected"] = any(
            bool(i["org.bluez.Device1"].get("Connected")) and bool(i["org.bluez.Device1"].get("Paired"))
            for i in objs.values() if "org.bluez.Device1" in i)
        bridge.status["ancs_subscribed"] = any(
            str(i["org.bluez.GattCharacteristic1"].get("UUID", "")).lower() == ANCS_NS_UUID
            and bool(i["org.bluez.GattCharacteristic1"].get("Notifying"))
            for i in objs.values() if "org.bluez.GattCharacteristic1" in i)
    except Exception as e:
        log("bluez snapshot failed:", e)
    metric("bridge_start", observer_present=bridge.status["observer_present"],
           phone_connected=bridge.status.get("phone_connected"),
           ancs_subscribed=bridge.status.get("ancs_subscribed"))
    log("READY. observer present=%s. spool=%s" % (bridge.status["observer_present"], SPOOL_FILE))
    bridge.write_status()

    loop = GLib.MainLoop()
    for s in (signal.SIGTERM, signal.SIGINT):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, s, lambda *a: (loop.quit(), False)[1])
    loop.run()
    log("stopped")


if __name__ == "__main__":
    sys.exit(main())
