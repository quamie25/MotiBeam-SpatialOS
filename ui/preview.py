#!/usr/bin/env python3
"""Render the wall UI prototypes with synthetic data and build a gallery.

    python3 -m ui.preview                  # -> docs/ui_preview/
    python3 -m ui.preview --out /tmp/x     # elsewhere
    python3 -m ui.preview --window         # interactive window (keys below)

Runs headless (SDL dummy driver). Synthetic data only (ui/fixtures.py);
it never reads the Pi's dashboard or notification spool.
"""
import argparse
import html
import os
import sys

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame  # noqa: E402

from . import fixtures as F  # noqa: E402
from .checks import check  # noqa: E402
from .model import WallState  # noqa: E402
from .modes import render  # noqa: E402
from .theme import Canvas  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def draw(size, scenario):
    name, mode, dash, card, weather, title, kw = scenario
    surf = pygame.Surface(size)
    c = Canvas(surf)
    st = WallState(dash, now=F.NOW, card=card, weather=weather)
    render(c, st, mode, **kw)
    return surf, c, st


def build(out):
    os.makedirs(out, exist_ok=True)
    rows, problems = [], []
    for scen in F.SCENARIOS + F.OPTIONAL + F.EXTRA:
        for size in F.SIZES:
            surf, c, st = draw(size, scen)
            fn = "%s_%dx%d.png" % (scen[0], size[0], size[1])
            pygame.image.save(surf, os.path.join(out, fn))
            for p in check(c, scen[1], st):
                problems.append("%s: %s" % (fn, p))
            rows.append((scen, size, fn))
    _gallery(out, rows, problems)
    return problems


def _gallery(out, rows, problems):
    opt = [r for r in rows if r[0][0][0] in "89"]
    main = [r for r in rows if not r[0][0].startswith("x_") and r not in opt]
    extra = [r for r in rows if r[0][0].startswith("x_")]

    def figs(rs, size):
        return "\n".join(
            '<figure><a href="%s"><img src="%s" loading="lazy" alt="%s"></a><figcaption>%s</figcaption></figure>'
            % (fn, fn, html.escape(s[5]), html.escape("%s · %s mode" % (s[5], s[1])))
            for s, sz, fn in rs if sz == size)

    sections = ["<h2>The seven demonstration screens · 1280×720 (current projector)</h2>"
                '<div class="grid one">%s</div>' % figs(main, (1280, 720))]
    for size, label in (((1920, 1080), "1920×1080"), ((1024, 768), "1024×768 (4:3 layout)")):
        sections.append("<h2>Responsive · %s</h2><div class=\"grid\">%s</div>" % (label, figs(main, size)))
    sections.append("<h2>Optional privacy levels · off by default (counts only is the default)</h2>"
                    "<p>Synthetic name and text. Shown only if the participant and family opt in.</p>"
                    "<div class=\"grid one\">%s</div>" % figs(opt, (1280, 720)))
    sections.append("<h2>Edge cases (tests)</h2><div class=\"grid\">%s</div>" % figs(extra, (1280, 720)))
    status = ("<p class=ok>Layout checks passed: no overlapping elements, everything on screen, "
              "Accessibility text at or above the minimum size, no names in counts-only mode.</p>"
              if not problems else "<p class=bad>Layout problems:<br>%s</p>"
              % "<br>".join(html.escape(p) for p in problems))
    page = """<!doctype html><meta charset=utf-8><title>MotiBeam wall UI prototypes</title>
<style>
body{margin:0;background:#0b0d12;color:#e9ecf2;font:16px -apple-system,Helvetica,Arial,sans-serif}
header{padding:28px 36px 8px}h1{margin:0 0 6px;font-size:26px}h2{font-size:18px;margin:34px 36px 12px;color:#b8c0cf}
p{margin:4px 36px;color:#aab2c0;max-width:980px;line-height:1.5}.ok{color:#6fd39a}.bad{color:#ffb24a}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(420px,1fr));gap:22px;padding:0 36px}
.grid.one{grid-template-columns:repeat(auto-fill,minmax(620px,1fr))}
figure{margin:0}img{width:100%%;display:block;border-radius:10px;border:1px solid #262c38}
figcaption{padding:8px 2px;color:#aab2c0;font-size:14px}
</style>
<header><h1>MotiBeam wall UI · prototypes</h1>
<p>Rendered by the same pygame code that would run on the Pi (<code>ui/</code> on branch
<code>ui-next</code>), from synthetic data only. Not deployed. Click any image for full size.</p>
%s</header>
%s
""" % (status, "\n".join(sections))
    with open(os.path.join(out, "index.html"), "w") as f:
        f.write(page)


def _audio(mode):
    """Optional audible demo (V0.2.3 prototype): same keys, synthetic events."""
    if not mode:
        return None
    from audible.backends import MacBackend
    from audible.player import Speaker
    cfg = {"audio_mode": mode, "audio_personal_opt_in": True, "dashboard_privacy": "names",
           "audio_link_loss_delay_s": 3, "audio_call_repeat_s": 0, "audio_gather_s": 1}
    sp = Speaker(MacBackend(), cfg).start()
    sp.link("connected")
    return sp


def window(size, audio=None):
    """Interactive check on a Mac: 1/2/3 modes, C call, T text, M missed,
    D disconnected, N normal, arrows move the Spatial selection, Esc quits.
    With --audio tone|generic|personal the same keys also play the announcement
    (disconnection is announced after 3 s here instead of 2 minutes)."""
    screen = pygame.display.set_mode(size)
    mode, scen, sel = "accessibility", F.SCENARIOS[1], 0
    sp, uid = _audio(audio), [1000]

    def say(key):
        if sp is None:
            return
        uid[0] += 1
        if key == pygame.K_c:
            sp.notification(uid[0], "call", "Sample Caller")
            sp.ringing_uid = uid[0]
        elif key == pygame.K_t:
            sp.notification(uid[0], "message", "Sample Contact")
        elif key == pygame.K_m:
            sp.removed(getattr(sp, "ringing_uid", None))
            sp.notification(uid[0], "missed_call", "Sample Caller")
        elif key == pygame.K_d:
            sp.link("disconnected")
        elif key == pygame.K_n:
            sp.removed(getattr(sp, "ringing_uid", None))
            sp.link("connected")
    keymap = {pygame.K_c: 2, pygame.K_t: 3, pygame.K_m: 4, pygame.K_d: 5, pygame.K_n: 1}
    while True:
        for e in pygame.event.get():
            if e.type == pygame.QUIT or (e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE):
                if sp is not None:
                    sp.close()
                return
            if e.type == pygame.KEYDOWN:
                if e.key in (pygame.K_1, pygame.K_2, pygame.K_3):
                    mode = ("ambient", "accessibility", "spatial")[e.key - pygame.K_1]
                elif e.key in keymap:
                    scen = F.SCENARIOS[keymap[e.key]]
                    say(e.key)
                elif e.key in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_UP, pygame.K_DOWN):
                    d = {pygame.K_LEFT: -1, pygame.K_RIGHT: 1, pygame.K_UP: -3, pygame.K_DOWN: 3}[e.key]
                    sel = (sel + d) % 6
        c = Canvas(screen)
        st = WallState(scen[2], now=F.NOW, card=scen[3], weather=scen[4])
        render(c, st, mode, **({"selected": sel} if mode == "spatial" else {}))
        pygame.display.flip()
        pygame.time.wait(50)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "ui_preview"))
    ap.add_argument("--window", action="store_true")
    ap.add_argument("--size", default="1280x720")
    ap.add_argument("--audio", choices=["tone", "generic", "personal"],
                    help="optional audible demo with the window (synthetic names)")
    a = ap.parse_args()
    if not a.window:
        os.environ["SDL_VIDEODRIVER"] = "dummy"
    pygame.init()
    if a.window:
        window(tuple(int(v) for v in a.size.split("x")), a.audio)
        return 0
    pygame.display.set_mode((1, 1))
    problems = build(a.out)
    print("wrote %s" % os.path.join(a.out, "index.html"))
    for p in problems:
        print("PROBLEM", p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
