"""MotiBeam wall UI: design tokens, fonts and a layout-checked canvas.

Everything is sized from the screen height (k = height / 720), so the same
code serves the 1280x720 projector, 1920x1080 and 1024x768.

Design rules (see docs/UI_DESIGN.md):
* Dark, near-black backgrounds: on a projector black is "no light", which
  keeps the wall calm and maximises contrast.
* One warm accent (beam gold) for identity, plus meaning colours only where
  they carry meaning (green = call / connected, amber = needs attention).
* Text on the Accessibility screen is never smaller than ACCESS_MIN_PX.
* No animation; nothing moves unless the information changed.
"""
import os

import pygame

# ---------------------------------------------------------------- colours
BG = (6, 8, 12)
SURFACE = (17, 21, 29)
SURFACE_2 = (25, 30, 40)
LINE = (46, 54, 68)
TEXT = (245, 246, 250)
TEXT_2 = (176, 184, 198)
TEXT_3 = (118, 126, 140)

GOLD = (232, 190, 96)        # MotiBeam accent ("beam gold")
BLUE = (110, 178, 255)       # secondary accent
GREEN = (72, 208, 128)       # call / connected
AMBER = (255, 178, 72)       # needs attention: missed call, voicemail, offline
RED = (240, 90, 90)

REALM_ACCENT = {
    "circlebeam": GOLD,
    "home": (120, 200, 160),
    "health": (130, 210, 190),
    "education": BLUE,
    "productivity": (186, 160, 255),
    "marketplace": (240, 160, 120),
}

ACCESS_MIN_PX = 34           # at 720 p; scaled with the screen height

# ---------------------------------------------------------------- fonts
_HERE = os.path.dirname(os.path.abspath(__file__))
_FONT_DIRS = ("/usr/share/fonts/truetype/dejavu", os.path.join(_HERE, "fonts"))
_FONT_FILES = {"regular": "DejaVuSans.ttf", "bold": "DejaVuSans-Bold.ttf",
               "light": "DejaVuSans-ExtraLight.ttf"}
_cache = {}


def _font_path(weight):
    for d in _FONT_DIRS:
        p = os.path.join(d, _FONT_FILES[weight])
        if os.path.exists(p):
            return p
    return None


def font(px, weight="regular"):
    """Cached font (never built per frame: the Pi 4 per-frame SysFont crash)."""
    px = max(8, int(px))
    key = (px, weight)
    f = _cache.get(key)
    if f is None:
        path = _font_path(weight)
        f = pygame.font.Font(path, px) if path else pygame.font.SysFont(None, int(px * 1.3),
                                                                         bold=weight == "bold")
        _cache[key] = f
    return f


def fit(text, f, maxw):
    text = text or ""
    if f.size(text)[0] <= maxw:
        return text
    while text and f.size(text + "…")[0] > maxw:
        text = text[:-1]
    return text.rstrip() + "…" if text else ""


def wrap(text, f, maxw, max_lines=2):
    """Greedy word wrap; the last line gets an ellipsis if text remains."""
    words, lines = (text or "").split(), []
    while words and len(lines) < max_lines:
        line = words.pop(0)
        while words and f.size(line + " " + words[0])[0] <= maxw:
            line += " " + words.pop(0)
        lines.append(fit(line, f, maxw))
    if words and lines:
        lines[-1] = fit(lines[-1] + " " + " ".join(words), f, maxw)
        if not lines[-1].endswith("…"):
            lines[-1] = fit(lines[-1] + "…", f, maxw)
    return lines


# ---------------------------------------------------------------- canvas
class Canvas:
    """Wraps the screen surface and records every element drawn.

    Leaf elements (text, icons, dots) are recorded so tests can prove that no
    two of them overlap and that all of them are on screen. Panels are
    containers and may hold leaves.
    """

    def __init__(self, surface):
        self.s = surface
        self.w, self.h = surface.get_size()
        self.k = self.h / 720.0
        self.items = []          # (kind, name, rect, min_px)

    def px(self, n):
        return int(round(n * self.k))

    def fill(self, colour=BG):
        self.s.fill(colour)

    def panel(self, rect, colour=SURFACE, border=None, radius=18, width=2, name="panel"):
        r = pygame.Rect(rect)
        pygame.draw.rect(self.s, colour, r, border_radius=self.px(radius))
        if border:
            pygame.draw.rect(self.s, border, r, width=max(1, self.px(width)),
                             border_radius=self.px(radius))
        self.items.append(("panel", name, r, None))
        return r

    def text(self, s, px, colour=TEXT, weight="regular", maxw=None, name=None, **anchor):
        """Draw text; anchor like pygame.Rect attributes, e.g. midleft=(x, y)."""
        f = font(self.px(px), weight)
        if maxw:
            s = fit(s, f, maxw)
        surf = f.render(s, True, colour)
        r = surf.get_rect(**anchor) if anchor else surf.get_rect()
        self.s.blit(surf, r)
        # record the ink box, not the line box (fonts carry empty leading)
        ink = _ink_rect(f, s, r)
        self.items.append(("text", name or s, ink, self.px(px)))
        return r

    def fit_px(self, s, px, weight, maxw, min_px):
        """Largest size <= px (720p units) at which s fits maxw, not below min_px."""
        while px > min_px and font(self.px(px), weight).size(s)[0] > maxw:
            px -= 2
        return max(px, min_px)

    def icon(self, surf, name="icon", **anchor):
        r = surf.get_rect(**anchor)
        self.s.blit(surf, r)
        self.items.append(("icon", name, r, None))
        return r

    def dot(self, centre, radius, colour, name="dot"):
        pygame.draw.circle(self.s, colour, centre, radius)
        r = pygame.Rect(0, 0, 2 * radius, 2 * radius)
        r.center = centre
        self.items.append(("icon", name, r, None))
        return r

    def leaves(self):
        return [i for i in self.items if i[0] != "panel"]


def _ink_rect(f, s, r):
    asc = f.get_ascent()
    # Use the cap/digit height for the top and the baseline (or descender if
    # present) for the bottom.
    has_desc = any(c in s for c in "gjpqy,()")
    top = r.top + int(asc * 0.18)
    bottom = r.top + asc + (int(-f.get_descent() * 0.9) if has_desc else int(asc * 0.02))
    return pygame.Rect(r.left, top, r.width, max(1, bottom - top))
