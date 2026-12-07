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
        self._seen_ts = 0.0       # newest spool entry we have displayed
        self._active = None       # entry currently on the wall
        self._active_until = 0.0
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
            if not os.path.exists(SPOOL_FILE):
                return
            with open(SPOOL_FILE) as f:
                queue = json.load(f)
            if not queue:
                return
            newest = queue[-1]
            if float(newest.get("ts", 0)) > self._seen_ts:
                self._seen_ts = float(newest.get("ts", 0))
                self._active = newest
                self._active_until = now + int(newest.get("card_seconds", 12))
        except Exception:
            # Never let a malformed spool touch the render loop.
            return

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
        if not self._active or time.time() > self._active_until:
            self._active = None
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
