"""View model for the wall UI.

Built from the same inputs the live renderer uses today, so the prototypes
can be wired in without touching the notification pipeline:

* dashboard_state.json written by notification_bridge.py (metadata only:
  counts, link state, last sync, privacy setting);
* the card currently on the wall, as chosen by NotificationCards (spool);
* the optional weather string already fetched by spatial_os.py.

The connection wording and the "never claim All caught up unless the last
replay was high confidence" rule are reused from notification_cards.py so
every mode tells the participant exactly the same thing.
"""
import os
import sys
import time

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from notification_cards import STALE_AFTER_S, DashboardPanel  # noqa: E402

# The three things the participant cares about, in priority order.
PRIMARY = (("missed_call", "Missed call", "Missed calls"),
           ("message", "Message", "Messages"),
           ("voicemail", "Voicemail", "Voicemails"))


def clock(ts):
    return time.strftime("%I:%M", time.localtime(ts)).lstrip("0"), time.strftime("%p", time.localtime(ts))


def clock_str(ts):
    a, b = clock(ts)
    return a + " " + b


class WallState:
    def __init__(self, st, now=None, card=None, weather=None):
        st = st if isinstance(st, dict) else {}
        self.now = now or time.time()
        self.enabled = bool(st.get("enabled", True))
        # "count" (default) | "names" (sender shown) | "preview" (sender and a
        # short message preview). The bridge writes "count" or "names" today;
        # "preview" is a proposed opt-in for the participant's family to decide.
        self.privacy = st.get("privacy", "count")
        self.names = self.privacy in ("names", "preview")
        self.preview = self.privacy == "preview"
        self.recent_s = int(st.get("recent_minutes", 30)) * 60
        self.link = st.get("link") or {}
        self.link_state = self.link.get("state", "unknown")
        colour, self.status1, self.status2, self.trusted = DashboardPanel.status_lines(self.link, self.now)
        self.connected = self.link_state in ("synced", "uncertain")
        self.offline = self.link_state == "disconnected"
        self.stale = self.offline and self.now - (self.link.get("since") or self.now) > STALE_AFTER_S
        self.last_sync = self.link.get("last_sync")
        self.since = self.link.get("since")

        hidden = () if st.get("show_other") else DashboardPanel.HIDDEN_BY_DEFAULT
        items = [i for i in st.get("items", []) if isinstance(i, dict) and i.get("kind") not in hidden]
        counts = st.get("counts") if isinstance(st.get("counts"), dict) else {}
        self.counts, self.latest, self.recent, self.senders = {}, {}, {}, {}
        for kind, _, _ in PRIMARY:
            group = sorted((i for i in items if i.get("kind") == kind), key=lambda i: -float(i.get("t") or 0))
            c = counts.get(kind)
            self.counts[kind] = max(len(group), int(c)) if isinstance(c, (int, float)) else len(group)
            self.latest[kind] = float(group[0].get("t") or 0) if group else None
            self.recent[kind] = bool(group) and self.now - self.latest[kind] < self.recent_s
            self.senders[kind] = [i.get("sender") or "" for i in group] if self.names else []
        self.total = sum(self.counts.values())
        self.card = card                    # spool entry on the wall, or None
        self.weather = weather              # dict(temp="72°", key="clear", label="Clear") or None

    # ------------------------------------------------------------ wording
    def count_label(self, kind):
        for k, one, many in PRIMARY:
            if k == kind:
                return one if self.counts[kind] == 1 else many
        return kind

    def connection_line(self):
        """Short, plain status for older readers."""
        if self.link_state == "synced":
            return "iPhone connected"
        if self.offline:
            return "iPhone not connected"
        if self.link_state in ("syncing", "reconnecting"):
            return "Checking iPhone…"
        if self.link_state == "uncertain":
            return "iPhone connected"
        return "Checking iPhone…"

    def sync_line(self):
        if self.offline and self.since:
            return "Since " + clock_str(self.since)
        if self.last_sync:
            return "Updated " + clock_str(self.last_sync)
        return "Not updated yet"

    def card_kind(self):
        """call | message | missed_call | voicemail | None (spool categories)."""
        if not self.card:
            return None
        c = self.card.get("category")
        return c if c in ("call", "message", "missed_call", "voicemail") else None

    def card_name(self):
        """Sender only when the participant chose names; never message text."""
        return (self.card or {}).get("title") if self.names else None

    def card_preview(self):
        """Message preview only when explicitly opted in, and only for texts."""
        if self.preview and self.card_kind() == "message":
            return ((self.card or {}).get("body") or "").strip() or None
        return None
