"""What to say, and when. Pure logic: no audio, no threads, time is passed in.

The bridge (or the demo) reports metadata-only events:

    notification(uid, kind, sender=None, preexisting=False, now)
    removed(uid, now)
    link(state, now)              # "connected" | "disconnected"
    sync_complete(counts, now)    # pending counts after a reconnect replay
    tick(now)                     # every second or so

and the player takes ready items with next_item(now). Message text is never
accepted, so it can never be spoken.

Rules (all configurable, defaults in DEFAULTS):

* Mode: silent (default) | tone | generic | personal. Personal needs
  audio_personal_opt_in AND the wall's own privacy set to names; otherwise it
  falls back to generic. Names only, never message text.
* Quiet hours: the bridge's quiet_hours; only incoming calls pass, and only if
  calls_bypass_quiet_hours.
* Kinds: call, message, missed_call, voicemail. Social and other alerts are not
  announced (the dashboard hides them too).
* No duplicates: each notification uid is announced once. Alerts of the same
  kind arriving close together are merged into one item ("3 new messages"):
  messages, missed calls and voicemail wait audio_gather_s (4 s) first.
* No resync flood: items marked preexisting (replayed after a reconnect) are
  never announced one by one. An optional single summary of counts may follow
  a real absence (audio_summary_after_reconnect, off by default).
* Calls first: a call goes ahead of everything, interrupts lower-priority
  speech and holds other items until it stops ringing. One optional repeat.
* Removal cancels: when an alert is removed (answered, read on the phone),
  its queued item is dropped, and if it is playing the player is told to stop.
* Unstable Bluetooth: connection loss is announced only after the link has
  been down continuously for audio_link_loss_delay_s, at most once per
  audio_link_min_gap_s; "connected again" only follows an announced loss.
"""
import time

DEFAULTS = {
    "audio_mode": "silent",               # silent | tone | generic | personal
    "audio_personal_opt_in": False,
    "audio_volume": 0.6,                  # 0.0 - 1.0
    "audio_speech_rate": 150,             # words per minute (slower than typical 175-200)
    "audio_tone_before_speech": True,
    "audio_events": {"call": True, "message": True, "missed_call": True,
                     "voicemail": True, "link": True},
    "audio_call_repeat_s": 15,            # 0 = announce a call once
    "audio_coalesce_s": 20,
    "audio_gather_s": 4,                  # wait this long so a burst becomes one announcement
    "audio_link_loss_delay_s": 120,
    "audio_link_min_gap_s": 1800,
    "audio_summary_after_reconnect": False,
    "audio_max_queue_age_s": 120,         # stale items are dropped, not spoken late
}

PRIORITY = {"call": 0, "link_lost": 1, "missed_call": 2, "voicemail": 2,
            "message": 3, "link_restored": 4, "summary": 5}
KINDS = ("call", "message", "missed_call", "voicemail")


def in_quiet_hours(cfg, now):
    """Same rule as notification_bridge.in_quiet_hours (HH:MM, may wrap midnight)."""
    qh = cfg.get("quiet_hours") or {}
    try:
        s = [int(x) for x in qh["start"].split(":")]
        e = [int(x) for x in qh["end"].split(":")]
    except (KeyError, ValueError, AttributeError):
        return False
    lt = time.localtime(now)
    m, sm, em = lt.tm_hour * 60 + lt.tm_min, s[0] * 60 + s[1], e[0] * 60 + e[1]
    if sm == em:
        return False
    return sm <= m < em if sm < em else (m >= sm or m < em)


def personal_allowed(cfg):
    return (cfg.get("audio_mode") == "personal" and bool(cfg.get("audio_personal_opt_in"))
            and cfg.get("dashboard_privacy") == "names")


class Item:
    __slots__ = ("kind", "uids", "names", "t", "n", "repeat_at", "counts")

    def __init__(self, kind, t, uid=None, name=None):
        self.kind, self.t, self.n = kind, t, 1
        self.uids = [uid] if uid is not None else []
        self.names = [name] if name else []
        self.repeat_at = None
        self.counts = None

    @property
    def priority(self):
        return PRIORITY[self.kind]

    def name(self):
        """A name only when every merged notification has the same one."""
        if self.names and len(self.names) == self.n and len(set(self.names)) == 1:
            return self.names[0]
        return None

    def __repr__(self):
        return "Item(%s n=%d uids=%s)" % (self.kind, self.n, self.uids)


class Announcer:
    def __init__(self, cfg=None):
        self.cfg = dict(DEFAULTS)
        self.cfg.update(cfg or {})
        self.queue = []
        self.announced = {}            # uid -> time (bounded)
        self.ringing = {}              # uid -> Item for calls still ringing
        self.playing = None            # Item being played (set by the player)
        self.stop_requested = False    # player polls this
        self.stop_reason = None
        self.call_ended = None
        self.link_state = None
        self.down_since = None
        self.loss_announced = False
        self.loss_decided = False
        self.last_loss_announce = None
        self.absent_long = False
        self.log = []                  # (t, decision) metadata only, for tests/demo

    # -------------------------------------------------------------- helpers
    def set_config(self, cfg):
        self.cfg = dict(DEFAULTS)
        self.cfg.update(cfg or {})

    def _note(self, now, what):
        self.log.append((round(now, 2), what))
        del self.log[:-500]

    def _enabled(self, event):
        ev = self.cfg.get("audio_events") or {}
        return self.cfg.get("audio_mode", "silent") != "silent" and ev.get(event, True)

    def _quiet(self, kind, now):
        if not in_quiet_hours(self.cfg, now):
            return False
        return not (kind == "call" and self.cfg.get("calls_bypass_quiet_hours"))

    def _push(self, item):
        self.queue.append(item)
        if item.kind == "call" and self.playing is not None and self.playing.kind != "call":
            self.stop_requested = True          # interrupt lower-priority speech
            self.stop_reason = "call"

    # -------------------------------------------------------------- events
    def notification(self, uid, kind, sender=None, preexisting=False, now=None):
        now = time.time() if now is None else now
        if kind not in KINDS:
            return self._note(now, "skip uid=%s kind=%s (not announced)" % (uid, kind))
        if preexisting:
            return self._note(now, "skip uid=%s replayed (resync)" % uid)
        if uid in self.announced:
            return self._note(now, "skip uid=%s duplicate" % uid)
        self.announced[uid] = now
        if len(self.announced) > 500:
            for k in list(self.announced)[:-500]:
                del self.announced[k]
        evname = "link" if kind.startswith("link") else kind
        if not self._enabled(evname):
            return self._note(now, "skip uid=%s mode/event off" % uid)
        if self._quiet(kind, now):
            return self._note(now, "skip uid=%s quiet hours" % uid)
        name = sender if personal_allowed(self.cfg) else None
        if kind == "call":
            it = Item("call", now, uid, name)
            if self.cfg.get("audio_call_repeat_s"):
                it.repeat_at = now + float(self.cfg["audio_call_repeat_s"])
            self.ringing[uid] = it
            self._push(it)
            return self._note(now, "queue call uid=%s" % uid)
        for it in self.queue:      # merge with a queued item of the same kind
            if it.kind == kind and it is not self.playing and now - it.t <= self.cfg["audio_coalesce_s"]:
                it.uids.append(uid)
                it.n += 1
                if name:
                    it.names.append(name)
                return self._note(now, "merge uid=%s into %s" % (uid, it))
        self._push(Item(kind, now, uid, name))
        self._note(now, "queue %s uid=%s" % (kind, uid))

    def removed(self, uid, now=None):
        now = time.time() if now is None else now
        if self.ringing.pop(uid, None) is not None:
            self.call_ended = now      # a missed call usually follows within a second
        for it in list(self.queue):
            if uid in it.uids:
                i = it.uids.index(uid)
                it.uids.pop(i)
                it.n -= 1
                if i < len(it.names):
                    it.names.pop(i)
                if it.n <= 0:
                    self.queue.remove(it)
                self._note(now, "cancel uid=%s (removed)" % uid)
        if self.playing is not None and uid in self.playing.uids:
            self.stop_requested = True
            self.stop_reason = "removed"
            self._note(now, "stop playing uid=%s (removed)" % uid)

    def link(self, state, now=None):
        now = time.time() if now is None else now
        prev, self.link_state = self.link_state, state
        if state == "disconnected" and prev != "disconnected":
            self.down_since = now
            self.absent_long = False
            self.loss_decided = False
        elif state == "connected" and prev == "disconnected":
            down = now - (self.down_since or now)
            self.absent_long = down >= self.cfg["audio_link_loss_delay_s"]
            self.down_since = None
            self.queue = [it for it in self.queue if it.kind != "link_lost"]
            if self.loss_announced:
                self.loss_announced = False
                if self._enabled("link") and not self._quiet("link_restored", now):
                    self._push(Item("link_restored", now))
                    self._note(now, "queue link_restored")
            else:
                self._note(now, "reconnected after %.0f s, nothing announced" % down)

    def sync_complete(self, counts, now=None):
        now = time.time() if now is None else now
        if not (self.absent_long and self.cfg.get("audio_summary_after_reconnect")):
            return
        self.absent_long = False
        if not self._enabled("link") or self._quiet("summary", now):
            return
        c = {k: int(counts.get(k) or 0) for k in ("missed_call", "voicemail", "message")}
        if any(c.values()):
            it = Item("summary", now)
            it.counts = c
            self._push(it)
            self._note(now, "queue summary %s" % c)

    def tick(self, now=None):
        now = time.time() if now is None else now
        if (self.link_state == "disconnected" and self.down_since is not None
                and not self.loss_decided
                and now - self.down_since >= self.cfg["audio_link_loss_delay_s"]):
            self.loss_decided = True            # decided once per absence
            gap_ok = (self.last_loss_announce is None
                      or now - self.last_loss_announce >= self.cfg["audio_link_min_gap_s"])
            if gap_ok and self._enabled("link") and not self._quiet("link_lost", now):
                self.loss_announced = True
                self.last_loss_announce = now
                self._push(Item("link_lost", now))
                self._note(now, "queue link_lost")
            else:
                self._note(now, "link_lost suppressed (%s)" % ("recent" if not gap_ok else "off/quiet"))

    # -------------------------------------------------------------- player side
    def next_item(self, now=None):
        """Highest-priority ready item, or None. Calls hold everything else."""
        now = time.time() if now is None else now
        self.tick(now)
        maxage = self.cfg["audio_max_queue_age_s"]
        for it in list(self.queue):
            if it.kind not in ("call", "link_lost") and now - it.t > maxage:
                self.queue.remove(it)
                self._note(now, "drop stale %s" % it)
        if self.ringing:
            for it in self.queue:
                if it.kind == "call":
                    self.queue.remove(it)
                    return it
            for it in self.ringing.values():   # repeat while still ringing
                if it.repeat_at is not None and now >= it.repeat_at:
                    it.repeat_at = None
                    return it
            return None
        gather = float(self.cfg.get("audio_gather_s", 0))
        if self.call_ended is not None and now - self.call_ended < gather:
            return None                # let a following "missed call" go first
        ready = [x for x in self.queue
                 if x.kind not in ("message", "missed_call", "voicemail") or now - x.t >= gather]
        if not ready:
            return None
        it = min(ready, key=lambda x: (x.priority, x.t))
        self.queue.remove(it)
        return it

    def finished(self, it, now=None):
        """Player is done with it. An item cut off by a call (not removed) is
        put back, to be spoken after the call."""
        now = time.time() if now is None else now
        if self.stop_requested and self.stop_reason == "call" and it.kind != "call" and it.n > 0:
            it.t = now
            self.queue.append(it)
            self._note(now, "requeue %s after call" % it)
        self.playing = None
        self.stop_requested = False
        self.stop_reason = None

    def text(self, it):
        from . import phrases
        if it.kind == "summary":
            return phrases.summary(it.counts)
        return phrases.phrase(it.kind, it.n, it.name())

    def mode(self):
        m = self.cfg.get("audio_mode", "silent")
        if m == "personal" and not personal_allowed(self.cfg):
            return "generic"
        return m
