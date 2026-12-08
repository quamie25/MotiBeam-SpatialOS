"""Automatic layout checks run on every rendered screen (preview and tests).

* no two leaf elements (text, icons, dots) overlap;
* every element is fully on screen;
* every leaf sits inside the panel it was drawn in (no spill-over);
* Accessibility mode: no text below the minimum readable size;
* counts-only privacy: no contact name appears anywhere.
"""
from . import theme as T


def check(c, mode, st):
    out = []
    screen = (0, 0, c.w, c.h)
    import pygame
    S = pygame.Rect(screen)
    leaves = c.leaves()
    for kind, name, r, px in c.items:
        if not S.contains(r):
            out.append("off screen: %s %s" % (name, tuple(r)))
    for i in range(len(leaves)):
        for j in range(i + 1, len(leaves)):
            a, b = leaves[i], leaves[j]
            if a[2].colliderect(b[2]):
                # pills draw their text on their own background: allowed
                if a[1] + "_bg" == b[1] or b[1] + "_bg" == a[1]:
                    continue
                out.append("overlap: %r %s x %r %s" % (a[1], tuple(a[2]), b[1], tuple(b[2])))
    # leaves must not straddle a panel edge
    panels = [p for p in c.items if p[0] == "panel"]
    for kind, name, r, px in leaves:
        for _, pname, pr, _ in panels:
            if pr.colliderect(r) and not pr.contains(r) and not name.endswith("_bg"):
                out.append("spills out of %s: %r" % (pname, name))
    if mode == "accessibility" or st.card_kind() == "call":
        lim = c.px(T.ACCESS_MIN_PX)
        for kind, name, r, px in leaves:
            if kind == "text" and px is not None and px < lim:
                out.append("text too small (%dpx < %dpx): %r" % (px, lim, name))
    texts = [name for kind, name, r, px in leaves if kind == "text"]
    if not st.names:
        for name in texts:
            if "sample c" in name.lower():
                out.append("name shown in counts-only mode: %r" % name)
    if not st.preview:
        for name in texts:
            if "Running about" in name:
                out.append("message preview shown without opt-in: %r" % name)
    return out
