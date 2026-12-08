#!/usr/bin/env python3
"""
MotiBeam Notification Bridge -- ancs4linux -> wall-card spool.

ancs4linux-observer owns the Bluetooth side (bonding, ANCS subscription,
PreExisting filtering, resubscribe on reconnect). It publishes on the SYSTEM
bus:
    ancs4linux.Observer.ShowNotification(json: s)
    ancs4linux.Observer.DismissNotification(id: u)
    ancs4linux.Observer.SyncState(json: s)      (MotiBeam patch)

This bridge is the only piece MotiBeam owns on the ingestion side. It:
  * applies the existing Notification Beam config
    (~/.config/motibeam/notification_beam.json: quiet hours, allow/block
    lists, privacy mode, preview length, card seconds),
  * drops duplicates (iOS "Modified" re-sends, observer restarts),
  * appends cards to the SAME spool the renderer already reads
    (/tmp/motibeam_notifications/queue.json, unchanged format + extra keys),
  * records removals in dismissed.json so the renderer can take a card down
    when the phone clears it (call answered/declined, message read),
  * writes status.json (observer present? last event?) for diagnostics,
  * keeps the persistent dashboard's pending store (PendingStore): what is
    still in the iPhone's Notification Centre, resynced from the PreExisting
    replay after every reconnect, plus a link/sync state the wall can trust.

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
# Persistent dashboard state. Metadata only (kind, app, time, and the sender
# name only when the participant has opted into "names"). Never message text.
DASH_FILE = os.path.join(STATE_DIR, "dashboard_state.json")
DASH_MAX_ITEMS = 200
# Messaging apps: the only apps whose notifications count as "Pending
# messages". ANCS category 4 ("Social") also covers Facebook, Threads,
# Instagram etc.; those are "social" and hidden unless the config opts in
# (seen live 2026-12-08: social apps inflated the message count).
# Configurable as "messaging_apps" (bundle ids, case-insensitive).
MESSAGE_APPS = (
    "com.apple.mobilesms", "net.whatsapp.whatsapp", "com.facebook.messenger",
    "org.whispersystems.signal", "ph.telegra.telegraph",
)
ANCS_SOCIAL = 4
# ANCS categories the observer fetches details for during the reconnect
# replay (observer env MOTIBEAM_REPLAY_DETAIL_CATEGORIES, default 1,2,3,4).
# Other replayed items arrive only as per-category id lists in SyncState.
UNDETAILED_KIND = {2: "missed_call", 3: "voicemail", 4: "social"}
# Sync confidence: a replay this much smaller than what we held before is
# suspicious (iOS replay is best effort), so absent items survive one more
# replay before they are pruned and "All caught up" is withheld.
SYNC_DROP_MIN_PREV = 10
SYNC_DROP_FRACTION = 0.5
VERSION_FILE = "/opt/motibeam/VERSION"

ANCS_NS_UUID = "9fbf120d-6301-42d9-8c58-25e699a21dbd"
# ANCS CategoryID -> wall category
ANCS_CATEGORY = {1: "call", 2: "missed_call", 3: "voicemail"}
# iOS sends an undocumented category 12 for a call already in progress
# (seen live 2026-12-07 right after answering). It is not a ringing call and
# must not put a "call" card on the wall for the whole conversation.
ANCS_ACTIVE_CALL = 12
SEEN_TTL = 15 * 60  # identical content within 15 min = duplicate
# A replayed notification the Pi never saw, dated after the last confirmed
# sync and younger than this, arrived during a link gap: give it a card.
LATE_CARD_MAX_AGE_S = 30 * 60
LATE_CARDS_PER_SYNC = 3   # never flood the wall after a long gap

CONFIG_PATH = os.path.expanduser("~/.config/motibeam/notification_beam.json")
DEFAULT_CONFIG = {
    "enabled": True,
    "quiet_hours": {"start": "22:00", "end": "07:00"},
    "calls_bypass_quiet_hours": False,
    "app_allowlist": [],
    "app_blocklist": ["software update", "system"],
    # Pilot residential default (2026-12-08 review): counts only. "title"
    # (sender/title, no text) and "full" are explicit opt-ins; any other value,
    # a missing key or an unreadable config falls back to "count".
    "privacy_mode": "count",
    "max_preview_chars": 120,
    "card_seconds": 12,
    # Persistent dashboard (V0.2). Off until validated on the real phone.
    "dashboard_enabled": False,
    # "count" = counts only (default until the participant opts in),
    # "names" = counts + sender names + times. Never message text.
    "dashboard_privacy": "count",
    "dashboard_show_other_apps": False,
    # V0.2.2: wall cards for apps the dashboard hides (social / other).
    # False = the wall, the dashboard and late cards apply one rule.
    "wall_cards_for_hidden_apps": False,
    "dashboard_recent_minutes": 30,
    # Bundle ids counted as "Pending messages" (V0.2.1).
    "messaging_apps": list(MESSAGE_APPS),
    # Count other ANCS "Social" apps (Facebook, Threads...) as messages.
    "dashboard_social_as_messages": False,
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
def _private_dir(d):
    """Create d owner-only (0700); tighten it if it already exists."""
    os.makedirs(d, mode=0o700, exist_ok=True)
    try:
        if os.stat(d).st_mode & 0o077:
            os.chmod(d, 0o700)
    except OSError:
        pass


def _atomic_write_json(path, data):
    # mkstemp creates the temp file 0600 and os.replace keeps that mode.
    _private_dir(os.path.dirname(path))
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

    def forget(self, key):
        if self.items.pop(key, None) is not None:
            try:
                _atomic_write_json(self.path, self.items)
            except Exception as e:
                log("seen save failed:", e)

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
        _private_dir(STATE_DIR)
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


def pending_key(device, app_id, title, date):
    """Identity of a notification across reconnects. iOS renumbers UIDs on
    every connection and the replay fetches only a short title and no body,
    so match on app + title prefix + the phone timestamp (second resolution)."""
    t = (title or "")[:20].rstrip("…. ")
    raw = "%s|%s|%s|%s" % (device, app_id, t, date or "")
    return hashlib.sha1(raw.encode("utf-8", "replace")).hexdigest()


def content_key(device, app_id, title, body):
    raw = "%s|%s|%s|%s" % (device, app_id, title, body)
    return hashlib.sha1(raw.encode("utf-8", "replace")).hexdigest()


# ------------------------------------------------------------------ dashboard
def messaging_apps(cfg=None):
    apps = (cfg or {}).get("messaging_apps")
    if not isinstance(apps, (list, tuple)):
        apps = MESSAGE_APPS
    return {str(a).lower() for a in apps}


def pending_kind(category, ancs_cat, app_id, cfg=None):
    """Dashboard bucket, or None if it never belongs on the dashboard.
    Missed calls and voicemail come only from iOS's own classification
    (ANCS 2 / 3): a declined call is never inferred to be missed.
    "message" only for the configured messaging apps; other ANCS Social
    apps are "social" unless dashboard_social_as_messages is set."""
    if category in ("missed_call", "voicemail"):
        return category
    if category in ("call", "active_call"):
        return None
    if (app_id or "").lower() in messaging_apps(cfg):
        return "message"
    if ancs_cat == ANCS_SOCIAL:
        return "message" if (cfg or {}).get("dashboard_social_as_messages") else "social"
    return "other"


PRIVACY_MODES = ("count", "title", "full")
COUNT_LABELS = {"call": "Incoming call", "missed_call": "Missed call",
                "voicemail": "Voicemail", "message": "New message"}


def privacy_mode(cfg):
    """Wall-card privacy. Fails closed: unknown or missing means counts only."""
    mode = (cfg or {}).get("privacy_mode", "count")
    return mode if mode in PRIVACY_MODES else "count"


def kind_visible(kind, cfg):
    """Whether the dashboard shows this kind (V0.2.2). Late cards follow the
    dashboard: a catch-up card for something the panel hides (Facebook,
    Threads, mail) would spend the per-reconnect cap on noise."""
    if kind in ("message", "missed_call", "voicemail"):
        return True
    return bool((cfg or {}).get("dashboard_show_other_apps"))


def build_version():
    try:
        with open(VERSION_FILE) as f:
            return f.read().split()[0]
    except Exception:
        return "unknown"


class PendingStore:
    """What is still pending on the iPhone, as far as we can confirm.

    ANCS has no read/unread state. An item is pending while it exists in the
    iPhone's Notification Centre: added by NotificationAdded, removed by
    NotificationRemoved. Observer ids change on every subscribe, so after a
    reconnect the PreExisting replay is matched back to stored items by
    content hash. Items not replayed are pruned only when the observer
    reports the replay complete; otherwise they are kept and the link state
    says "uncertain", so the wall never claims "All caught up" on a guess.
    """

    LINK_STATES = ("unknown", "disconnected", "reconnecting", "syncing",
                   "synced", "uncertain")

    def __init__(self, path=None):
        self.path = path or DASH_FILE
        self.items = []
        self.syncing = False
        self.sync_t0 = None
        self.link = {"state": "unknown", "since": time.time(),
                     "last_sync": None, "last_sync_complete": None,
                     "confidence": "low"}
        # Replayed items the observer did not fetch details for:
        # {ancs category (str): set(observer ids)}. Session-scoped ids.
        self.undetailed = {}
        self.detail_categories = {1, 2, 3, 4}
        try:
            with open(self.path) as f:
                data = json.load(f)
            self.items = [i for i in data.get("items", []) if isinstance(i, dict)]
            self.link["last_sync"] = data.get("link", {}).get("last_sync")
            self.undetailed = {str(k): set(int(x) for x in v)
                               for k, v in (data.get("undetailed") or {}).items()}
        except Exception:
            pass

    # ---- link state
    def set_link(self, state, now=None):
        if state not in self.LINK_STATES or self.link["state"] == state:
            return False
        self.link["state"] = state
        self.link["since"] = now or time.time()
        if state in ("disconnected", "reconnecting"):
            self.syncing = False
        if state != "synced":
            self.link["confidence"] = "low"
        return True

    # ---- items
    def _find_id(self, nid):
        for it in self.items:
            if nid in it.get("ids", []):
                return it
        return None

    def add(self, nid, key, kind, app, sender, t, preexisting=False,
            app_id=None, ancs_cat=None, category=None):
        """Returns "known", "matched" or "added"."""
        if self._find_id(nid):
            return "known"  # iOS Modified re-send of the same notification
        if preexisting and self.syncing:
            for it in self.items:
                if not it.get("confirmed") and it.get("key") == key:
                    it["ids"] = [nid]
                    it["confirmed"] = True
                    it["absent"] = 0
                    it["kind"] = kind  # classification rules may have changed
                    it.update(app_id=app_id, ancs_cat=ancs_cat, category=category)
                    if sender and not it.get("sender"):
                        it["sender"] = sender
                    return "matched"
        self.items.append({
            "key": key, "ids": [nid], "kind": kind, "app": app,
            "app_id": app_id, "ancs_cat": ancs_cat, "category": category,
            "sender": sender, "t": t, "confirmed": True, "absent": 0,
            "preexisting": bool(preexisting),
        })
        if len(self.items) > DASH_MAX_ITEMS:
            self.items = self.items[-DASH_MAX_ITEMS:]
        return "added"

    def remove_id(self, nid):
        it = self._find_id(nid)
        if it is None:
            for cat, ids in self.undetailed.items():
                if nid in ids:
                    ids.discard(nid)
                    return {"kind": UNDETAILED_KIND.get(int(cat), "other"),
                            "undetailed": True}
            return None
        self.items.remove(it)
        return it

    def total(self):
        return len(self.items) + sum(len(v) for v in self.undetailed.values())

    # ---- reconnect replay
    def sync_started(self, now=None):
        now = now or time.time()
        self.syncing = True
        self.sync_t0 = now
        self.prev_total = self.total()
        self.prev_undetailed = self.undetailed
        self.undetailed = {}
        for it in self.items:
            it["ids"] = []          # previous session's ids are meaningless now
            it["confirmed"] = False
        self.set_link("syncing", now)

    def sync_complete(self, complete, now=None, replayed=None, forced=True,
                      undetailed=None, detail_categories=None):
        """Apply a finished replay. ANCS replay is best effort and ids are
        session-scoped, so confidence is graded:
          high   complete, forced resubscribe, no suspicious drop -> absent
                 items pruned now; "All caught up" allowed
          medium complete but not forced, or a suspicious drop -> absent
                 items pruned only after a second absence
          low    incomplete -> nothing pruned, link "uncertain"
        """
        now = now or time.time()
        self.syncing = False
        if detail_categories:
            self.detail_categories = {int(c) for c in detail_categories}
        if undetailed is not None:
            self.undetailed = {str(k): set(int(x) for x in v)
                               for k, v in undetailed.items()}
        prev = getattr(self, "prev_total", self.total())
        if replayed is None:
            replayed = self.total()
        last = getattr(self, "last_replayed", None)
        # A small replay is suspicious unless the previous replay was just as
        # small (a second consistent replay confirms the phone was cleared).
        drop = (prev >= SYNC_DROP_MIN_PREV and replayed < SYNC_DROP_FRACTION * prev
                and not (last is not None and replayed >= SYNC_DROP_FRACTION * last))
        if not complete:
            confidence = "low"
        elif forced and not drop:
            confidence = "high"
        else:
            confidence = "medium"
        pruned = kept = 0
        if complete:
            survivors = []
            for it in self.items:
                if it.get("confirmed"):
                    survivors.append(it)
                    continue
                cat = it.get("ancs_cat")
                if cat is not None and int(cat) not in self.detail_categories:
                    pruned += 1  # now counted from the undetailed id lists
                    continue
                if cat is None and it.get("kind") == "other":
                    pruned += 1  # legacy item from a pre-V0.2.1 store
                    continue
                it["absent"] = int(it.get("absent", 0)) + 1
                if confidence == "high" or it["absent"] >= 2:
                    pruned += 1
                else:
                    kept += 1
                    survivors.append(it)
            self.items = survivors
            self.last_replayed = replayed
            self.link["last_sync"] = now
            self.set_link("synced", now)
        else:
            kept = sum(1 for it in self.items if not it.get("confirmed"))
            if not self.undetailed:  # keep the previous lists rather than none
                self.undetailed = getattr(self, "prev_undetailed", {}) or {}
            self.set_link("uncertain", now)
        self.link["confidence"] = confidence
        self.link["last_sync_complete"] = bool(complete)
        return {"pruned": pruned, "unconfirmed_kept": kept,
                "pending": self.total(), "confidence": confidence,
                "prev_total": prev, "suspicious_drop": drop}

    def sync_aborted(self, now=None):
        """Link dropped mid-replay: keep everything, prune nothing."""
        now = now or time.time()
        self.syncing = False
        if not self.undetailed:
            self.undetailed = getattr(self, "prev_undetailed", {}) or {}
        if self.link["state"] not in ("disconnected", "reconnecting"):
            self.set_link("uncertain", now)
        self.link["confidence"] = "low"
        return {"pending": self.total(),
                "unconfirmed_kept": sum(1 for it in self.items if not it.get("confirmed"))}

    def reclassify(self, cfg):
        for it in self.items:
            if it.get("app_id") is not None or it.get("ancs_cat") is not None:
                k = pending_kind(it.get("category"), it.get("ancs_cat"), it.get("app_id"), cfg)
                if k:
                    it["kind"] = k

    def counts(self):
        c = {"missed_call": 0, "voicemail": 0, "message": 0, "social": 0, "other": 0}
        for it in self.items:
            c[it.get("kind", "other")] = c.get(it.get("kind", "other"), 0) + 1
        for cat, ids in self.undetailed.items():
            k = UNDETAILED_KIND.get(int(cat), "other")
            if int(cat) == 1:
                continue  # an incoming call is never pending
            c[k] = c.get(k, 0) + len(ids)
        return c

    def save(self, cfg, now=None):
        now = now or time.time()
        self.reclassify(cfg)
        names = cfg.get("dashboard_privacy", "count") == "names"
        items = []
        for it in self.items:
            o = dict(it)
            if not names:
                o["sender"] = None   # counts-only: never keep names on disk
                it["sender"] = None
            items.append(o)
        data = {
            "v": 1,
            "updated": now,
            "enabled": bool(cfg.get("dashboard_enabled", False)),
            "privacy": "names" if names else "count",
            "show_other": bool(cfg.get("dashboard_show_other_apps", False)),
            "recent_minutes": int(cfg.get("dashboard_recent_minutes", 30)),
            "link": dict(self.link),
            "counts": self.counts(),
            "items": items,
            "undetailed": {k: sorted(v) for k, v in self.undetailed.items() if v},
        }
        _atomic_write_json(self.path, data)
        return data


# ------------------------------------------------------------------ bridge
class Bridge:
    def __init__(self):
        self.seen = Seen()
        self.shown_ids = {}  # observer id -> content key currently on spool
        self.key_owner = {}  # observer id -> content key it holds in Seen
        self.shown_meta = {}  # observer id -> (category, shown_at) for removal timing
        self.bt_down_at = {}  # device tag -> time link went down (reconnect timing)
        self.store = PendingStore()
        self.status = {
            "observer_present": False,
            "started": time.time(),
            "last_event": None,
            "shown": 0,
            "duplicates": 0,
            "filtered": 0,
            "dismissed": 0,
        }

    def write_dashboard(self, cfg=None):
        try:
            self.store.save(cfg or load_config())
        except Exception as e:
            log("dashboard save failed:", e)
        self.status["link_state"] = self.store.link["state"]
        self.status["pending"] = self.store.counts()

    def link(self, state):
        if self.store.set_link(state):
            metric("link_state", state=state)
            log("link state ->", state)
            self.write_dashboard()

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

    def on_sync(self, payload):
        try:
            self.handle_sync(json.loads(str(payload)))
        except Exception as e:
            log("sync handler error:", type(e).__name__, e)
        self.write_status()

    def handle_sync(self, d, now=None):
        now = now or time.time()
        state = d.get("state")
        if state == "started":
            self.late_cards = 0
            self.store.sync_started(now)
            metric("sync_started", device=device_tag(d.get("device_handle", "")))
            log("replay sync started")
        elif state == "complete":
            complete = bool(d.get("complete"))
            # An empty replay while we hold pending items is only trusted when
            # the observer forced a real resubscribe (seen live: iOS skips the
            # replay on reconnect when its CCCD was still enabled).
            if complete and not d.get("replayed") and self.store.items \
                    and not d.get("forced"):
                complete = False
                metric("sync_empty_untrusted", pending=len(self.store.items))
            und = d.get("undetailed")
            r = self.store.sync_complete(
                complete, now, replayed=d.get("replayed"),
                forced=bool(d.get("forced")), undetailed=und,
                detail_categories=d.get("detail_categories"))
            metric("sync_complete", complete=complete, forced=d.get("forced"),
                   replayed=d.get("replayed"), detailed=d.get("detailed"),
                   replay_duplicates=d.get("replay_duplicates"),
                   undetailed=sum(len(v) for v in (und or {}).values()) if und is not None else None,
                   missing_details=d.get("missing_details"),
                   replay_s=d.get("duration_s"), fetch_s=d.get("fetch_s"),
                   requests=d.get("requests"),
                   took_s=round(now - (self.store.sync_t0 or now), 1), **r)
            log("replay sync complete=%s confidence=%s replayed=%s pruned=%s pending=%s" % (
                complete, r["confidence"], d.get("replayed"), r["pruned"], r["pending"]))
        elif state == "aborted":
            r = self.store.sync_aborted(now)
            metric("sync_aborted", reason=d.get("reason"), replayed=d.get("replayed"),
                   missing_details=d.get("missing_details"),
                   dropped_requests=d.get("dropped_requests"),
                   fetch_s=d.get("fetch_s"), requests=d.get("requests"),
                   took_s=round(now - (self.store.sync_t0 or now), 1), **r)
            log("replay sync aborted (%s) dropped=%s" % (d.get("reason"), d.get("dropped_requests")))
        self.write_dashboard()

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
        preexisting = bool(d.get("preexisting"))
        m = dict(id=nid, app=app, category=category, ancs_category=ancs_cat,
                 title_chars=len(title), body_chars=len(body),
                 latency_s=round(now - sent, 1) if sent else None,
                 pi_pipeline_ms=int((now - ns_rx) * 1000) if ns_rx else None)

        key = content_key(device, app_id, title, body)
        cfg = load_config()
        kind = pending_kind(category, ancs_cat, app_id, cfg)
        res = None
        last_sync = self.store.link.get("last_sync")
        if kind and cfg.get("enabled", True) and not app_filtered(cfg, app, app_id):
            sender = title if cfg.get("dashboard_privacy") == "names" else None
            # Keyed on the device NAME: the BlueZ object path follows the
            # phone's rotating private address and changed across a Pi reboot
            # (seen live 2026-12-08 06:50: all 20 items re-added).
            # V0.2.2: no device component. Both the BlueZ path (resolvable
            # private address until bluetoothd restarts) and the phone's name
            # (user-renamable, often identical across phones) changed or can
            # change under us. The pilot supports one bonded phone; a second
            # phone is detected and reported, not merged silently.
            pkey = pending_key("", app_id, title, d.get("date")) if d.get("date") else key
            self.note_device(device, now)
            res = self.store.add(nid, pkey, kind, app, sender, sent or now, preexisting,
                                 app_id=app_id.lower(), ancs_cat=ancs_cat, category=category)
            if res != "known":
                self.write_dashboard(cfg)
        late = False
        if preexisting:
            # Reconnect replay: already on the phone before this subscribe.
            # Normally dashboard-only. Exception: it arrived during the link
            # gap (newer than our last confirmed sync, never seen, recent).
            late = bool(res == "added" and sent and last_sync and sent > last_sync
                        and now - sent < LATE_CARD_MAX_AGE_S
                        and category not in ("call", "active_call")
                        and kind_visible(kind, cfg)
                        and getattr(self, "late_cards", 0) < LATE_CARDS_PER_SYNC)
            if late:
                self.late_cards = getattr(self, "late_cards", 0) + 1
            metric("replayed", id=nid, app=app, category=category,
                   ancs_category=ancs_cat, pending_kind=kind, late=late or None)
            if not late:
                return None
            m["late"] = True
        # A ringing call is always new: the same caller ringing again within
        # the dedupe window must still reach the wall (seen live 2026-12-07:
        # second test call dropped as duplicate). Only the per-id check applies.
        # Missed calls / voicemail likewise: iOS re-posts a grouped "Missed
        # Call" with a new uid and identical text when the same caller misses
        # again (seen live 2026-12-08 07:41: second missed call dropped).
        if is_call or category in ("missed_call", "voicemail"):
            dup = self.shown_ids.get(nid) == key
        else:
            dup = self.shown_ids.get(nid) == key or self.seen.check_and_add(key)
            if not dup:
                # Remember which notification owns this content key, so that
                # removing it from the phone frees the key: a later identical
                # text ("ok" twice) is a new message, not a duplicate (seen
                # live 2026-12-08 07:50: repeat test texts got no card).
                self.key_owner[nid] = key
                if len(self.key_owner) > 300:
                    for k in list(self.key_owner)[:-300]:
                        del self.key_owner[k]
        if dup:
            self.status["duplicates"] += 1
            log("duplicate dropped: id=%d app=%s" % (nid, app))
            metric("duplicate", **m)
            return None

        reason = None
        if not cfg.get("enabled", True):
            reason = "disabled"
        elif ancs_cat == ANCS_ACTIVE_CALL:
            reason = "active_call"
        elif in_quiet_hours(cfg) and not (is_call and cfg.get("calls_bypass_quiet_hours")):
            reason = "quiet_hours"
        elif app_filtered(cfg, app, app_id):
            reason = "app_filter"
        elif (kind is not None and not kind_visible(kind, cfg)
              and not cfg.get("wall_cards_for_hidden_apps", False)):
            # V0.2.2: live cards follow the dashboard too. Apps the panel
            # hides (social, news, mail, other) no longer flash on the wall;
            # they are still counted in the hidden buckets. 12-08 baseline
            # 08:11-10:05: all 12 live non-call cards came from such apps.
            reason = "hidden_kind"
        if reason:
            self.status["filtered"] += 1
            log("filtered (%s): app=%s" % (reason, app))
            metric("filtered", reason=reason, **m)
            return None

        mode = privacy_mode(cfg)
        limit = int(cfg.get("max_preview_chars", 120))
        if mode == "count":
            # Generic wording only: no sender, caller or text, for live, late
            # (recovered) and call cards alike.
            title, body = COUNT_LABELS.get(category, app), ""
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

    def note_device(self, handle, now=None):
        """Single-phone guard: record which device paths deliver ANCS. Two
        different paths within an hour means two phones (or an unresolved
        private address); report it so the evaluation can see it."""
        now = now or time.time()
        seen = getattr(self, "device_seen", {})
        seen[handle] = now
        self.device_seen = {h: t for h, t in seen.items() if now - t < 3600}
        if len(self.device_seen) > 1 and not getattr(self, "multi_reported", False):
            self.multi_reported = True
            metric("multiple_devices", devices=sorted(device_tag(h) for h in self.device_seen))
            log("WARNING: ANCS from more than one device path within an hour")

    def handle_dismiss(self, nid, now=None):
        now = now or time.time()
        self.status["last_event"] = now
        owned = self.key_owner.pop(nid, None)
        if owned is not None:
            self.seen.forget(owned)
        it = self.store.remove_id(nid)
        if it is not None:
            metric("pending_cleared", kind=it.get("kind"),
                   undetailed=it.get("undetailed"),
                   pending_s=round(now - float(it.get("t") or now), 1)
                   if not it.get("undetailed") else None)
            self.write_dashboard()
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
        if not present:
            self.link("disconnected")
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
                    if self.store.link["state"] in ("disconnected", "unknown"):
                        self.link("reconnecting")
                    metric("bt_connected", device=tag,
                           down_for_s=round(now - down, 1) if down else None)
                    log("phone link UP dev=%s" % tag)
                else:
                    self.bt_down_at[tag] = now
                    self.status["phone_connected"] = False
                    self.status["ancs_subscribed"] = False
                    self.link("disconnected")
                    metric("bt_disconnected", device=tag)
                    log("phone link DOWN dev=%s" % tag)
            elif iface == "org.bluez.Device1" and "ServicesResolved" in changed:
                # ATT bearer (what ANCS rides on). Can drop while Connected stays true.
                tag = device_tag(path)
                up = bool(changed["ServicesResolved"])
                self.status["att_up"] = up
                if not up:
                    self.status["ancs_subscribed"] = False
                    self.link("disconnected")
                elif self.store.link["state"] in ("disconnected", "unknown"):
                    self.link("reconnecting")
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


def bluez_snapshot(bus):
    """(phone connected, ANCS subscribed) straight from BlueZ."""
    objs = dbus.Interface(bus.get_object("org.bluez", "/"),
                          "org.freedesktop.DBus.ObjectManager").GetManagedObjects()
    connected = any(
        bool(i["org.bluez.Device1"].get("Connected"))
        and bool(i["org.bluez.Device1"].get("Paired"))
        and bool(i["org.bluez.Device1"].get("ServicesResolved"))
        for i in objs.values() if "org.bluez.Device1" in i)
    subscribed = any(
        str(i["org.bluez.GattCharacteristic1"].get("UUID", "")).lower() == ANCS_NS_UUID
        and bool(i["org.bluez.GattCharacteristic1"].get("Notifying"))
        for i in objs.values() if "org.bluez.GattCharacteristic1" in i)
    return connected, subscribed


def periodic_check(bridge, bus):
    """Every 10 s: reconcile with BlueZ in case a signal was missed. Also
    fixes phone_connected for a device that first appears already connected."""
    try:
        connected, subscribed = bluez_snapshot(bus)
        bridge.status["phone_connected"] = connected
        bridge.status["ancs_subscribed"] = subscribed
        # Config edits (dashboard on/off, privacy) apply without a restart.
        try:
            m = os.path.getmtime(CONFIG_PATH)
        except OSError:
            m = None
        if m != getattr(bridge, "_cfg_mtime", None):
            bridge._cfg_mtime = m
            bridge.write_dashboard()
        st = bridge.store.link
        if not (connected and subscribed):
            if st["state"] in ("synced", "syncing", "uncertain", "unknown"):
                bridge.link("disconnected")
        elif st["state"] in ("disconnected", "reconnecting", "unknown") \
                and time.time() - st["since"] > 60:
            # Subscribed but no replay seen (e.g. bridge restarted mid-session).
            bridge.link("uncertain")
        bridge.write_status()
    except Exception as e:
        log("periodic check failed:", e)
    return True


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
    bus.add_signal_receiver(bridge.on_sync, signal_name="SyncState",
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
    # Restarted while the phone stays subscribed: no replay will come until
    # the next reconnect, so pending state is unconfirmed until then.
    bridge.link("uncertain" if bridge.status.get("ancs_subscribed") else "disconnected")
    GLib.timeout_add_seconds(10, periodic_check, bridge, bus)
    bridge.status["build"] = build_version()
    metric("bridge_start", build=bridge.status["build"],
           observer_present=bridge.status["observer_present"],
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
