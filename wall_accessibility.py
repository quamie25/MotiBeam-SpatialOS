#!/usr/bin/env python3
"""MotiBeam wall, accessibility interface (Pilot 01 candidate).

The approved three-tile Accessibility screen from ui-next (ui/modes.py), run as
its own full-screen program instead of the development dashboard. spatial_os.py
is not modified: the installer chooses the program
(install_pilot.sh --interface accessibility -> MOTIBEAM_WALL_PROGRAM).

Inputs are the same files the development wall reads, read-only:
  * the wall-card spool, via NotificationCards' queue logic (calls first,
    dismissals honoured, expired cards never replayed);
  * ~/.local/state/motibeam/dashboard_state.json (metadata only).
Names appear only if the dashboard privacy is "names"; message previews only
with the future "preview" opt-in. The pilot ships with counts only.

No microphone, no network, no audio. Never crashes on malformed input: a render
error draws a plain clock and is retried on the next tick.
"""
import json
import os
import signal
import sys
import time

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import pygame  # noqa: E402

import notification_cards as nc  # noqa: E402
from ui.model import WallState  # noqa: E402
from ui.modes import render  # noqa: E402
from ui.theme import Canvas  # noqa: E402

TICK_S = 0.25


class CardQueue(nc.NotificationCards):
    """NotificationCards' spool polling and ordering, without its drawing."""

    def current(self):
        self._poll()
        self._advance()
        return self._active


def read_dashboard(path=None):
    try:
        with open(path or nc.DASH_FILE) as f:
            st = json.load(f)
        return st if isinstance(st, dict) else {}
    except Exception:
        return {}


def frame(surface, queue, now=None, dash_path=None):
    """Draw one frame. Returns a signature of what was drawn (for redraw skipping)."""
    now = now or time.time()
    card = queue.current() if queue else None
    st = WallState(read_dashboard(dash_path), now=now, card=card)
    render(Canvas(surface), st, "accessibility")
    return st


def fallback(surface, font):
    surface.fill((0, 0, 0))
    s = font.render(time.strftime("%I:%M %p").lstrip("0"), True, (230, 230, 230))
    surface.blit(s, s.get_rect(center=surface.get_rect().center))


def main():
    pygame.init()
    flags = pygame.FULLSCREEN if os.environ.get("MOTIBEAM_WINDOWED") != "1" else 0
    screen = pygame.display.set_mode((0, 0) if flags else (1280, 720), flags)
    pygame.display.set_caption("MotiBeam")
    pygame.mouse.set_visible(False)
    clock_font = pygame.font.SysFont(None, 160)
    queue = CardQueue()
    running = [True]
    signal.signal(signal.SIGTERM, lambda *_: running.__setitem__(0, False))
    last_sig, last_err = None, 0.0
    print("[wall] accessibility interface %dx%d" % screen.get_size(), flush=True)
    while running[0]:
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                running[0] = False
            elif ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE and os.environ.get("MOTIBEAM_DEV") == "1":
                running[0] = False
        now = time.time()
        try:
            card = queue.current()
            dash_m = os.path.getmtime(nc.DASH_FILE) if os.path.exists(nc.DASH_FILE) else 0
            sig = (int(now // 60), dash_m, id(card), card.get("id") if card else None)
            if sig != last_sig:
                st = WallState(read_dashboard(), now=now, card=card)
                render(Canvas(screen), st, "accessibility")
                pygame.display.flip()
                last_sig = sig
        except Exception as e:
            if now - last_err > 60:
                print("[wall] render error:", type(e).__name__, flush=True)
                last_err = now
            fallback(screen, clock_font)
            pygame.display.flip()
            last_sig = None
        time.sleep(TICK_S)
    pygame.quit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
