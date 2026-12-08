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
CARD_WIDTH = 520
CARD_PAD = 20

# House palette
NAVY = (13, 27, 46)
GOLD = (154, 123, 47)
GREEN = (45, 170, 95)       # incoming-call accent
WHITE = (240, 240, 240)
GREY = (176, 183, 195)


class NotificationCards:
    def __init__(self):
        self._last_poll = 0.0
        self._seen_ts = 0.0       # newest spool entry we have taken in
        self._active = None       # entry currently on the wall
        self._active_until = 0.0
        self._pending = []        # arrived while another card was up
        self._dismissed = set()   # ids the phone has cleared
        self._fonts_cache = {}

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
        y = CARD_MARGIN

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
