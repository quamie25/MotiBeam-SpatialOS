"""Original MotiBeam line icons, drawn as vectors (no emoji, no icon fonts).

One family: 24-unit grid, round joins, stroke 1.9 units, single colour.
Drawn 4x oversize and smooth-scaled down for clean edges on the Pi.
Cached per (name, size, colour).
"""
import math

import pygame

SS = 4                      # supersampling factor
_cache = {}


class _Pen:
    def __init__(self, surf, size, colour, stroke=1.9):
        self.s = surf
        self.u = size * SS / 24.0           # one grid unit in pixels
        self.c = colour
        self.w = max(2, int(stroke * self.u))

    def p(self, x, y):
        return (x * self.u, y * self.u)

    def line(self, *pts, closed=False):
        P = [self.p(*q) for q in pts]
        if closed:
            P.append(P[0])
        for a, b in zip(P, P[1:]):
            pygame.draw.line(self.s, self.c, a, b, self.w)
        for q in P:                                    # round joins and caps
            pygame.draw.circle(self.s, self.c, q, self.w / 2)

    def arc(self, cx, cy, r, a0, a1, steps=48):
        pts = [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / steps)),
                cy - r * math.sin(math.radians(a0 + (a1 - a0) * i / steps))) for i in range(steps + 1)]
        self.line(*pts)

    def circle(self, cx, cy, r, filled=False):
        if filled:
            pygame.draw.circle(self.s, self.c, self.p(cx, cy), r * self.u)
        else:
            pygame.draw.circle(self.s, self.c, self.p(cx, cy), r * self.u + self.w / 2, self.w)

    def rrect(self, x, y, w, h, r, filled=False):
        R = pygame.Rect(int(x * self.u - (0 if filled else self.w / 2)),
                        int(y * self.u - (0 if filled else self.w / 2)),
                        int(w * self.u + (0 if filled else self.w)),
                        int(h * self.u + (0 if filled else self.w)))
        pygame.draw.rect(self.s, self.c, R, 0 if filled else self.w, border_radius=int(r * self.u))

    def poly(self, *pts):
        pygame.draw.polygon(self.s, self.c, [self.p(*q) for q in pts])


# ------------------------------------------------------------------ glyphs
def _handset(P, ox=0.0, oy=0.0):
    # A receiver seen from the side: an arched handle with ear and mouth pieces.
    P.arc(12 + ox, 16 + oy, 8.4, 22, 158)
    P.rrect(1.6 + ox, 13.0 + oy, 5.8, 4.4, 1.8, filled=True)
    P.rrect(16.6 + ox, 13.0 + oy, 5.8, 4.4, 1.8, filled=True)


def g_call(P):
    _handset(P, 0, 4)
    P.arc(12, 9.6, 3.0, 40, 140)               # signal arcs: ringing
    P.arc(12, 9.6, 6.4, 48, 132)


def g_missed_call(P):
    _handset(P, 0, 4)
    P.line((5.5, 3), (11, 8.5), (17.5, 2.5))   # a "down-up" missed arrow
    P.line((14.2, 2.5), (17.5, 2.5), (17.5, 5.8))


def g_message(P):
    P.rrect(2.5, 3.5, 19, 13.5, 4.0)
    P.line((7.5, 17), (6.5, 21.2), (12, 17))
    P.circle(8, 10.2, 1.2, filled=True)
    P.circle(12, 10.2, 1.2, filled=True)
    P.circle(16, 10.2, 1.2, filled=True)


def g_voicemail(P):
    P.circle(6.5, 12, 4.0)
    P.circle(17.5, 12, 4.0)
    P.line((6.5, 16.2), (17.5, 16.2))


def g_phone(P):
    P.rrect(6.5, 2.5, 11, 19, 2.6)
    P.line((10.5, 18.3), (13.5, 18.3))


def g_phone_off(P):
    g_phone(P)
    P.line((3.5, 3.5), (20.5, 20.5))


def g_circlebeam(P):
    P.circle(12, 12, 8.8)
    P.circle(12, 12, 2.2, filled=True)
    for a in (90, 210, 330):
        x, y = 12 + 8.8 * math.cos(math.radians(a)), 12 - 8.8 * math.sin(math.radians(a))
        P.circle(x, y, 2.0, filled=True)


def g_home(P):
    P.line((3, 11.5), (12, 3.5), (21, 11.5))
    P.line((5.5, 9.5), (5.5, 20.5), (18.5, 20.5), (18.5, 9.5))
    P.line((10, 20.5), (10, 14.5), (14, 14.5), (14, 20.5))


def g_health(P):
    pts = []
    for i in range(0, 361, 6):
        t = math.radians(i)
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        pts.append((12 + x * 0.56, 11.2 - y * 0.56))
    P.line(*pts)
    P.line((5.2, 12.2), (9, 12.2), (10.6, 9.4), (13, 15.2), (14.6, 12.2), (18.8, 12.2))


def g_education(P):
    P.line((12, 6.5), (12, 20))
    P.line((12, 6.5), (7.5, 4.8), (2.5, 5.2), (2.5, 18.6), (7.5, 18.2), (12, 20))
    P.line((12, 6.5), (16.5, 4.8), (21.5, 5.2), (21.5, 18.6), (16.5, 18.2), (12, 20))


def g_productivity(P):
    P.rrect(3, 3, 18, 18, 4.5)
    P.line((7.5, 12.4), (10.8, 15.6), (16.8, 8.6))


def g_marketplace(P):
    P.line((4, 8), (20, 8), (19, 21), (5, 21), closed=True)
    P.arc(12, 8, 4.2, 0, 180)


def g_beam(P):
    # MotiBeam mark: a source with two beam arcs.
    P.circle(6, 12, 3.0, filled=True)
    P.arc(6, 12, 8.0, -42, 42)
    P.arc(6, 12, 14.0, -36, 36)


def g_sun(P):
    P.circle(12, 12, 4.4)
    for a in range(0, 360, 45):
        c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
        P.line((12 + 7.4 * c, 12 - 7.4 * s), (12 + 9.8 * c, 12 - 9.8 * s))


def g_cloud(P):
    P.arc(8.2, 14.6, 4.4, 90, 270)
    P.arc(12.6, 11.4, 5.6, 20, 160)
    P.arc(17.2, 14.8, 4.0, -90, 70)
    P.line((8.2, 19.0), (17.2, 18.8))


def g_partly(P):
    P.circle(9, 8.5, 3.2)
    for a in (90, 135, 180, 225, 45):
        c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
        P.line((9 + 5.4 * c, 8.5 - 5.4 * s), (9 + 7.2 * c, 8.5 - 7.2 * s))
    P.arc(11, 16.2, 3.6, 90, 270)
    P.arc(14.6, 13.6, 4.4, 10, 170)
    P.arc(18.4, 16.4, 3.2, -90, 70)
    P.line((11, 19.8), (18.4, 19.6))


GLYPHS = {
    "call": g_call, "missed_call": g_missed_call, "message": g_message,
    "voicemail": g_voicemail, "phone": g_phone, "phone_off": g_phone_off,
    "circlebeam": g_circlebeam, "home": g_home, "health": g_health,
    "education": g_education, "productivity": g_productivity,
    "marketplace": g_marketplace, "beam": g_beam, "clear": g_sun,
    "cloudy": g_cloud, "partly_cloudy": g_partly,
}


def icon(name, size, colour, stroke=1.9):
    size = max(8, int(size))
    key = (name, size, colour, stroke)
    s = _cache.get(key)
    if s is None:
        big = pygame.Surface((size * SS, size * SS), pygame.SRCALPHA)
        GLYPHS[name](_Pen(big, size, colour, stroke))
        s = pygame.transform.smoothscale(big, (size, size))
        _cache[key] = s
    return s
