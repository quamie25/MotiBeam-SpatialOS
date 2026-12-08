"""
Notification Beam -- wall-card render hook for MotiBeamOS.

Decoupled by design: a separate process (ancs_listen.py) parses the iPhone's
ANCS stream over Bluetooth and spools each notification to a JSON file. This
renderer only ever READS that spool. The two halves share nothing else, so
either can restart without the other, and a malformed spool can never reach
-- let alone crash -- the render loop.

Integration into spatial_os.py is two guarded calls (see the install notes):
    once in __init__:   self.notification_cards = NotificationCards()
    once per frame:     self.notification_cards.draw(self.screen)   # before flip

Fonts use cached pygame.font.SysFont(None, ...) exactly like spatial_os's
get_font() -- built once and stored, never per-frame (the Pi 4 ARM per-frame
SysFont crash is avoided the same way the rest of the app avoids it).

V0.2 adds the persistent dashboard (DashboardPanel), drawn in the right-hand
column whenever no transient card is up and dashboard_enabled is true. It
reads ~/.local/state/motibeam/dashboard_state.json, written by the bridge
(metadata only, never message text) and re-renders only when that file
changes or the minute ticks.
"""

import json
import os
import time

import pygame

SPOOL_FILE = "/tmp/motibeam_notifications/queue.json"
DISMISS_FILE = "/tmp/motibeam_notifications/dismissed.json"
MAX_PENDING = 10            # cards waiting behind the one on the wall
MIN_CARD_SECONDS = 6
POLL_SECONDS = 0.5          # how often we re-read the spool

CARD_MARGIN = 28            # px from screen edge
# spatial_os draws time/date/weather top-right from y=65 to about y=140 at
# 720p. Cards and the dashboard start below it (fixes the clock overlap).
TOP_CLEAR_FRAC = 150 / 720
BOTTOM_CLEAR_FRAC = 605 / 720   # ticker strip starts at about y=615
DASH_FILE = os.path.expanduser("~/.local/state/motibeam/dashboard_state.json")
DASH_POLL_SECONDS = 1.0
DASH_WIDTH = 470
STALE_AFTER_S = 30 * 60
CARD_WIDTH = 520
CARD_PAD = 20

# House palette
NAVY = (13, 27, 46)
GOLD = (154, 123, 47)
GREEN = (45, 170, 95)       # incoming-call accent
WHITE = (240, 240, 240)
GREY = (176, 183, 195)
PANEL_BG = (8, 10, 18)      # near-black: >= 7:1 contrast with WHITE
AMBER = (255, 176, 64)      # missed calls / voicemail accent
MUTED = (120, 126, 138)     # stale counts
OK_GREEN = (90, 200, 120)


def _fmt_clock(ts):
    return time.strftime("%I:%M %p", time.localtime(ts)).lstrip("0")


def _ago(ts, now):
    """Plain relative time for older readers."""
    d = max(0, now - ts)
    if d < 90:
        return "just now"
    if d < 3600:
        return "%d min ago" % (d // 60)
    lt, ln = time.localtime(ts), time.localtime(now)
    if lt.tm_yday == ln.tm_yday and lt.tm_year == ln.tm_year:
        return _fmt_clock(ts)
    if (ln.tm_yday - lt.tm_yday == 1 and lt.tm_year == ln.tm_year):
        return "yesterday"
    return time.strftime("%a %d %b", time.localtime(ts))


class DashboardPanel:
    """Persistent pending summary. Draws nothing when disabled or unreadable."""

    KINDS = (("missed_call", "Missed call", "Missed calls", AMBER),
             ("voicemail", "Voicemail", "Voicemails", AMBER),
             ("message", "Pending message", "Pending messages", GOLD),
             ("social", "Social alert", "Social alerts", GREY),
             ("other", "Other alert", "Other alerts", GREY))
    HIDDEN_BY_DEFAULT = ("social", "other")

    def __init__(self, font):
        self._font = font
        self._mtime = None
        self._last_poll = 0.0
        self._state = None
        self._surf = None
        self._sig = None

    def _poll(self, now):
        if now - self._last_poll < DASH_POLL_SECONDS:
            return
        self._last_poll = now
        try:
            m = os.path.getmtime(DASH_FILE)
            if m == self._mtime:
                return
            with open(DASH_FILE) as f:
                st = json.load(f)
            if isinstance(st, dict):
                self._state, self._mtime = st, m
        except Exception:
            pass   # keep the last good state; never touch the render loop

    @staticmethod
    def status_lines(link, now):
        """(colour, line1, line2, trusted). trusted=False forbids 'All caught up'."""
        state = (link or {}).get("state", "unknown")
        since = (link or {}).get("since") or now
        last = (link or {}).get("last_sync")
        last_s = ("Last sync " + _fmt_clock(last)) if last else "Not synced yet"
        if state == "synced":
            # "All caught up" needs a high-confidence replay (complete, forced
            # resubscribe, no suspicious drop). ANCS replay is best effort.
            high = (link or {}).get("confidence") == "high"
            return OK_GREEN, "Phone connected", "Synced " + _fmt_clock(last or since), high
        if state in ("syncing", "reconnecting"):
            return AMBER, "Checking phone...", last_s, False
        if state == "disconnected":
            return AMBER, "Phone not connected", "since " + _fmt_clock(since), False
        if state == "uncertain":
            return AMBER, "Phone connected", last_s, False
        return MUTED, "Checking phone...", last_s, False

    def build(self, st, sh, now):
        k = sh / 720.0
        F = lambda n, b=False: self._font(int(n * k), b)  # noqa: E731
        f_count, f_label, f_name, f_tag, f_status = F(104, True), F(60, True), F(60), F(44, True), F(52)
        width = int(DASH_WIDTH * k)
        pad = int(22 * k)
        inner = width - 2 * pad
        names = st.get("privacy") == "names"
        recent_s = int(st.get("recent_minutes", 30)) * 60
        link = st.get("link") or {}
        colour, s1, s2, trusted = self.status_lines(link, now)
        stale = link.get("state") == "disconnected" and now - (link.get("since") or now) > STALE_AFTER_S
        items = [i for i in st.get("items", []) if isinstance(i, dict)]
        hidden = () if st.get("show_other") else self.HIDDEN_BY_DEFAULT
        items = [i for i in items if i.get("kind") not in hidden]
        # Numbers come from the bridge's counts: replayed items of other
        # categories are counted without per-item records.
        counts = st.get("counts") if isinstance(st.get("counts"), dict) else {}
        def count_of(kind):
            n = sum(1 for i in items if i.get("kind") == kind)
            c = counts.get(kind)
            return max(n, int(c)) if isinstance(c, (int, float)) else n

        blocks = []   # list of (surface, x, gap_after)

        def fit(text, font, maxw):
            text = text or ""
            if font.size(text)[0] <= maxw:
                return text
            while text and font.size(text + "...")[0] > maxw:
                text = text[:-1]
            return (text.rstrip() + "...") if text else ""

        present = [kd for kd in self.KINDS if kd[0] not in hidden and count_of(kd[0]) > 0]
        def make_blocks(per_kind):
            blocks = []
            for kd in present:
                self._kind_blocks(blocks, kd, items, per_kind, names, stale, recent_s, now,
                                  inner, k, fit, f_count, f_label, f_name, f_tag,
                                  count_of(kd[0]))
            return blocks

        st1 = f_status.render(fit(s1, f_status, inner - int(30 * k)), True, WHITE)
        st2 = f_status.render(fit(s2, f_status, inner), True, GREY)
        max_h = int(sh * (BOTTOM_CLEAR_FRAC - TOP_CLEAR_FRAC))
        fixed = 2 * pad + st1.get_height() + st2.get_height() + int(10 * k)
        # Counts always win: drop name lines until everything fits one screen.
        for per_kind in ((2, 1, 0) if names else (0,)):
            blocks = make_blocks(per_kind)
            if fixed + sum((b.get_height() if b else 0) + g for b, g in blocks) <= max_h:
                break

        if not any(b[0] for b in blocks):
            if trusted:
                blocks = [(f_label.render("All caught up", True, OK_GREEN), int(10 * k))]
            else:
                blocks = []   # never claim "All caught up" when unsure
        blocks.append((None, int(6 * k)))

        h = pad + sum((b.get_height() if b else 0) + g for b, g in blocks)
        h += st1.get_height() + st2.get_height() + int(4 * k) + pad
        panel = pygame.Surface((width, min(h, max_h)), pygame.SRCALPHA)
        pygame.draw.rect(panel, (*PANEL_BG, 255), panel.get_rect(), border_radius=int(16 * k))
        pygame.draw.rect(panel, (*colour, 255), panel.get_rect(), width=max(2, int(3 * k)),
                         border_radius=int(16 * k))
        y = pad
        bottom_reserved = st1.get_height() + st2.get_height() + int(4 * k) + pad
        for b, g in blocks:
            if b is not None:
                if y + b.get_height() > panel.get_height() - bottom_reserved:
                    break   # never overflow into the status lines
                panel.blit(b, (pad, y))
                y += b.get_height()
            y += g
        sy = panel.get_height() - bottom_reserved + int(0 * k)
        r = max(6, int(9 * k))
        pygame.draw.circle(panel, colour, (pad + r, sy + st1.get_height() // 2), r)
        panel.blit(st1, (pad + 2 * r + int(10 * k), sy))
        panel.blit(st2, (pad, sy + st1.get_height() + int(4 * k)))
        return panel

    @staticmethod
    def _wrap_label(text, font, maxw, colour, fit):
        """One line if it fits, else two lines split at a space, else '...'."""
        if font.size(text)[0] <= maxw:
            return font.render(text, True, colour)
        words = text.split(" ")
        for cut in range(len(words) - 1, 0, -1):
            a, b = " ".join(words[:cut]), " ".join(words[cut:])
            if font.size(a)[0] <= maxw and font.size(b)[0] <= maxw:
                la, lb = font.render(a, True, colour), font.render(b, True, colour)
                surf = pygame.Surface((max(la.get_width(), lb.get_width()),
                                       la.get_height() + lb.get_height()), pygame.SRCALPHA)
                surf.blit(la, (0, 0))
                surf.blit(lb, (0, la.get_height()))
                return surf
        return font.render(fit(text, font, maxw), True, colour)

    def _kind_blocks(self, blocks, kd, items, per_kind, names, stale, recent_s, now,
                     inner, k, fit, f_count, f_label, f_name, f_tag, total=None):
        kind, one, many, accent = kd
        group = sorted((i for i in items if i.get("kind") == kind),
                       key=lambda i: -float(i.get("t") or 0))
        n = len(group) if total is None else total
        acc = MUTED if stale else accent
        num = f_count.render(str(n), True, acc)
        lx = num.get_width() + int(16 * k)
        lab = self._wrap_label(one if n == 1 else many, f_label, inner - lx,
                               MUTED if stale else WHITE, fit)
        pill = None
        if any(now - float(i.get("t") or 0) < recent_s for i in group):
            tag = f_tag.render("Recent", True, PANEL_BG)
            pill = pygame.Surface((tag.get_width() + int(18 * k), tag.get_height() + int(6 * k)),
                                  pygame.SRCALPHA)
            pygame.draw.rect(pill, (*acc, 255), pill.get_rect(), border_radius=int(10 * k))
            pill.blit(tag, (int(9 * k), int(3 * k)))
        row_h = max(num.get_height(), lab.get_height())
        row = pygame.Surface((inner, row_h), pygame.SRCALPHA)
        row.blit(num, (0, row_h // 2 - num.get_height() // 2))
        row.blit(lab, (lx, row_h // 2 - lab.get_height() // 2))
        inline = pill is not None and lx + lab.get_width() + int(12 * k) + pill.get_width() <= inner
        if inline:
            row.blit(pill, (lx + lab.get_width() + int(12 * k), row_h // 2 - pill.get_height() // 2))
        blocks.append((row, int(2 * k)))
        if pill is not None and not inline:
            wrap = pygame.Surface((inner, pill.get_height()), pygame.SRCALPHA)
            wrap.blit(pill, (lx, 0))
            blocks.append((wrap, int(4 * k)))
        if names and per_kind:
            for i in group[:per_kind]:
                when = f_name.render(_ago(float(i.get("t") or now), now), True, GREY)
                who = fit(i.get("sender") or i.get("app") or "", f_name,
                          inner - when.get_width() - int(18 * k))
                line = pygame.Surface((inner, when.get_height()), pygame.SRCALPHA)
                line.blit(f_name.render(who, True, MUTED if stale else WHITE), (0, 0))
                line.blit(when, (inner - when.get_width(), 0))
                blocks.append((line, int(2 * k)))
            if n > per_kind:
                blocks.append((f_name.render("+%d more" % (n - per_kind), True, GREY), int(2 * k)))
        blocks.append((None, int(12 * k)))

    def draw(self, screen):
        now = time.time()
        self._poll(now)
        st = self._state
        if not st or not st.get("enabled"):
            return
        sw, sh = screen.get_width(), screen.get_height()
        sig = (self._mtime, int(now // 60), sw, sh)
        if sig != self._sig:
            try:
                self._surf = self.build(st, sh, now)
                self._sig = sig
            except Exception as e:
                print("[notif] dashboard build failed:", type(e).__name__, flush=True)
                self._surf, self._sig = None, sig
        if self._surf is not None:
            x = sw - self._surf.get_width() - int(CARD_MARGIN * sh / 720.0)
            screen.blit(self._surf, (x, int(sh * TOP_CLEAR_FRAC)))


class NotificationCards:
    def __init__(self):
        self._last_poll = 0.0
        self._seen_ts = 0.0       # newest spool entry we have taken in
        self._active = None       # entry currently on the wall
        self._active_until = 0.0
        self._pending = []        # arrived while another card was up
        self._dismissed = set()   # ids the phone has cleared
        self._fonts_cache = {}
        self._dashboard = DashboardPanel(self._font)

    def _font(self, size, bold=False):
        key = (size, bold)
        f = self._fonts_cache.get(key)
        if f is None:
            f = pygame.font.SysFont(None, size, bold=bold)
            self._fonts_cache[key] = f
        return f

    def _poll(self):
        now = time.time()
        if now - self._last_poll < POLL_SECONDS:
            return
        self._last_poll = now
        try:
            if os.path.exists(DISMISS_FILE):
                with open(DISMISS_FILE) as f:
                    self._dismissed = {d.get("id") for d in json.load(f)
                                       if isinstance(d, dict)}
        except Exception:
            pass
        try:
            if not os.path.exists(SPOOL_FILE):
                return
            with open(SPOOL_FILE) as f:
                queue = json.load(f)
            if not isinstance(queue, list):
                return
            for entry in queue:
                ts = float(entry.get("ts", 0))
                if ts <= self._seen_ts:
                    continue
                self._seen_ts = ts
                # Skip cards that expired before we saw them (renderer
                # restart) so a crash-restart never replays old alerts.
                if now - ts > int(entry.get("card_seconds", 12)) + 30:
                    continue
                if entry.get("category") == "call":
                    self._pending.insert(0, entry)   # calls jump the line
                else:
                    self._pending.append(entry)
            self._pending = self._pending[-MAX_PENDING:]
        except Exception:
            # Never let a malformed spool touch the render loop.
            return

    def _advance(self):
        now = time.time()
        if self._active is not None:
            aid = self._active.get("id")
            if aid is not None and aid in self._dismissed:
                self._active = None            # phone cleared it
            elif now > self._active_until:
                self._active = None
            elif (self._pending and self._pending[0].get("category") == "call"
                  and self._active.get("category") != "call"):
                self._pending.append(self._active)   # a call preempts
                self._active = None
        while self._active is None and self._pending:
            nxt = self._pending.pop(0)
            if nxt.get("id") is not None and nxt.get("id") in self._dismissed:
                continue
            secs = int(nxt.get("card_seconds", 12))
            if self._pending and nxt.get("category") != "call":
                secs = max(MIN_CARD_SECONDS, secs // 2)   # backlog: keep moving
            self._active = nxt
            self._active_until = now + secs
            # Display evidence for latency measurement: id + category only.
            print("[notif] displayed id=%s category=%s wall_lag_ms=%d" % (
                nxt.get("id"), nxt.get("category"),
                int((now - float(nxt.get("ts", now))) * 1000)), flush=True)

    @staticmethod
    def _wrap(text, font, max_w, max_lines=3):
        words, lines, cur = (text or "").split(), [], ""
        for w in words:
            trial = (cur + " " + w).strip()
            if font.size(trial)[0] <= max_w:
                cur = trial
            else:
                if cur:
                    lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        return lines[:max_lines]  # a wall card is a glance, not a page

    def draw(self, screen):
        """Call once per frame, late in the draw order. No-op when nothing to show."""
        self._poll()
        self._advance()
        if not self._active:
            try:
                self._dashboard.draw(screen)
            except Exception:
                pass   # dashboard must never break the wall
            return

        entry = self._active
        is_call = (entry.get("category") == "call") or \
                  (str(entry.get("app", "")).lower() == "phone")
        accent = GREEN if is_call else GOLD

        font_app = self._font(30, bold=True)
        font_title = self._font(44, bold=True)
        font_body = self._font(36)
        inner_w = CARD_WIDTH - 2 * CARD_PAD

        label = (entry.get("app", "Phone") or "Phone").upper()
        app_s = font_app.render(label, True, accent)
        title_lines = self._wrap(entry.get("title", ""), font_title, inner_w)
        body_lines = self._wrap(entry.get("body", ""), font_body, inner_w)

        h = CARD_PAD + app_s.get_height() + 8
        h += sum(font_title.size(t)[1] + 2 for t in title_lines)
        if body_lines:
            h += 8 + sum(font_body.size(b)[1] + 2 for b in body_lines)
        h += CARD_PAD

        sw = screen.get_width()
        x = sw - CARD_WIDTH - CARD_MARGIN
        y = int(screen.get_height() * TOP_CLEAR_FRAC)   # below the clock

        card = pygame.Surface((CARD_WIDTH, h), pygame.SRCALPHA)
        pygame.draw.rect(card, (*NAVY, 238), card.get_rect(), border_radius=16)
        pygame.draw.rect(card, (*accent, 255), card.get_rect(), width=3, border_radius=16)

        cy = CARD_PAD
        card.blit(app_s, (CARD_PAD, cy))
        cy += app_s.get_height() + 8
        for t in title_lines:
            s = font_title.render(t, True, WHITE)
            card.blit(s, (CARD_PAD, cy))
            cy += s.get_height() + 2
        if body_lines:
            cy += 8
            for b in body_lines:
                s = font_body.render(b, True, GREY)
                card.blit(s, (CARD_PAD, cy))
                cy += s.get_height() + 2

        screen.blit(card, (x, y))
