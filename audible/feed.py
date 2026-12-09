"""Follow the bridge's metadata-only event log and drive the announcer.

The audible service does not change the notification bridge: it reads
~/.local/state/motibeam/delivery_metrics.jsonl, which the bridge already writes
(event name, notification id, category, link state; never names or text), and
turns those records into Announcer events:

    shown        -> notification(id, category)   (late/recovered: preexisting)
    removed      -> removed(id)
    link_state   -> link(connected | disconnected)
    sync_complete -> link(connected)   (reconnect completes through the replay)

Only new records are read (the log is opened at its end), so restarting the
service never replays old alerts. Rotation (the bridge renames the file to
.1 at 2 MB) is detected by inode or size and the new file is read from its start.
Malformed lines are skipped.
"""
import json
import os

KINDS = ("call", "message", "missed_call", "voicemail")
LINK = {"synced": "connected", "uncertain": "connected", "disconnected": "disconnected"}


class Follower:
    def __init__(self, path):
        self.path = path
        self.f = None
        self.ino = None
        self.buf = ""
        self._open(at_end=True)

    def _open(self, at_end):
        try:
            f = open(self.path)
        except OSError:
            self.f, self.ino = None, None
            return
        if self.f:
            self.f.close()
        self.f = f
        self.ino = os.fstat(f.fileno()).st_ino
        if at_end:
            f.seek(0, os.SEEK_END)
        self.buf = ""

    def records(self):
        """New complete records since the last call."""
        try:
            st = os.stat(self.path)
        except OSError:
            return []
        if self.f is None or st.st_ino != self.ino or st.st_size < self.f.tell():
            self._open(at_end=False)           # rotated or created: read from its start
        if self.f is None:
            return []
        self.buf += self.f.read()
        lines = self.buf.split("\n")
        self.buf = lines.pop()                 # keep a partial last line
        out = []
        for line in lines:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if isinstance(r, dict):
                out.append(r)
        return out


def dispatch(rec, speaker, now=None):
    """Translate one metrics record. Returns the event applied, or None."""
    ev = rec.get("event")
    if ev == "shown":
        kind = rec.get("category")
        if kind in KINDS and rec.get("id") is not None:
            # No sender is passed: the pilot speaks generic phrases only.
            speaker.notification(rec["id"], kind, None, preexisting=bool(rec.get("late")), now=now)
            return "notification"
    elif ev == "removed" and rec.get("id") is not None:
        speaker.removed(rec["id"], now=now)
        return "removed"
    elif ev == "sync_complete":
        # After a reconnect the bridge reaches "synced" through the replay
        # (sync_complete), without a link_state record: this is the moment
        # the phone is back. Found in the pilot simulation, 2026-12-08.
        when = now if now is not None else rec.get("t")
        speaker.link("connected", now=when if isinstance(when, (int, float)) else None)
        return "link"
    elif ev == "link_state" and rec.get("state") in LINK:
        # Time the absence from when the bridge saw it, not from when this
        # service read the line, so a slow or restarted reader is not late.
        when = now if now is not None else rec.get("t")
        speaker.link(LINK[rec["state"]], now=when if isinstance(when, (int, float)) else None)
        return "link"
    return None
