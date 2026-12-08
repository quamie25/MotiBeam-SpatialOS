"""The three wall modes. Each is draw(canvas, state) with no side effects.

    ambient        calm clock, date, weather, quiet pending summary
    accessibility  the participant's mode: very large counts, call priority,
                   plain connection status, counts-only privacy by default,
                   no navigation and no keyboard hints
    spatial        MotiBeam Spatial OS home: six areas with vector icons and a
                   dedicated notification region that never covers them

All sizes are in 720p units (canvas.px scales them). Layouts switch on the
aspect ratio, so 16:9 and 4:3 projectors both get a layout without overlap.
"""
import time

from . import theme as T
from .icons import icon
from .model import PRIMARY, clock, clock_str

ACCENT = {"missed_call": T.AMBER, "voicemail": T.AMBER, "message": T.BLUE}
CARD = {
    "call": ("call", T.GREEN, "Incoming call", "Answer on your iPhone"),
    "message": ("message", T.BLUE, "New text message", "Read it on your iPhone"),
    "missed_call": ("missed_call", T.AMBER, "Missed call", "Call back from your iPhone"),
    "voicemail": ("voicemail", T.AMBER, "New voicemail", "Listen on your iPhone"),
}

SHORT = {"missed_call": "Missed", "message": "Texts", "voicemail": "Voicemail"}
TITLE_SHORT = {"call": "Incoming call", "message": "New text", "missed_call": "Missed call",
               "voicemail": "Voicemail"}

REALMS = (("circlebeam", "CircleBeam", "Family presence"),
          ("home", "Home", "Your home"),
          ("health", "Health &\nWellness", "Daily wellbeing"),
          ("education", "Education", "Learn every day"),
          ("productivity", "Productivity", "Daily focus"),
          ("marketplace", "Marketplace", "Local services"))


def _date(now, long=True):
    return time.strftime("%A, %B %-d" if long else "%a, %b %-d", time.localtime(now))


def _status_colour(st):
    if st.link_state == "synced":
        return T.GREEN
    return T.AMBER if st.link_state != "unknown" else T.TEXT_3


# =================================================================== AMBIENT
def ambient(c, st):
    c.fill()
    M = c.px(56)
    hh, ap = clock(st.now)
    # clock
    r = c.text(hh, 250, T.TEXT, "light", name="clock", bottomleft=(M + c.px(8), int(c.h * 0.60)))
    c.text(ap, 48, T.TEXT_2, "regular", name="ampm", topleft=(r.right + c.px(18), r.top + c.px(52)))
    c.text(_date(st.now), 46, T.TEXT_2, name="date", topleft=(M + c.px(16), r.bottom + c.px(6)))
    # weather (only when available)
    if st.weather:
        w = st.weather
        t = c.text(w["temp"], 56, T.TEXT, "light", name="temp", topright=(c.w - M, M))
        c.icon(icon(w["key"], c.px(60), T.TEXT_2), name="weather_icon",
               midright=(t.left - c.px(14), t.centery))
        c.text(w["label"], 30, T.TEXT_3, name="weather_label", topright=(c.w - M, t.bottom + c.px(4)))
    # quiet pending summary
    y = c.h - M
    x = M + c.px(16)
    chips = [(k, st.counts[k]) for k, _, _ in PRIMARY if st.counts[k]]
    for kind, n in chips:
        col = ACCENT[kind] if not st.offline else T.TEXT_2
        ic = c.icon(icon(kind, c.px(40), col), name="chip_icon_" + kind, bottomleft=(x, y))
        num = c.text(str(n), 40, col, "bold", name="chip_n_" + kind,
                     midleft=(ic.right + c.px(12), ic.centery))
        lab = c.text(st.count_label(kind), 32, T.TEXT_2, name="chip_l_" + kind,
                     midleft=(num.right + c.px(10), ic.centery))
        x = lab.right + c.px(44)
    if not chips and st.trusted:
        c.text("Nothing new", 32, T.TEXT_2, name="nothing_new", bottomleft=(x, y))
    # connection, bottom right, quiet
    f = T.font(c.px(28))
    tw = f.size(st.connection_line())[0]
    scol = T.AMBER if st.offline else T.TEXT_3
    if c.w - M - tw - c.px(40) > x:
        s = c.text(st.connection_line(), 28, scol, name="conn", bottomright=(c.w - M, y))
        c.dot((s.left - c.px(18), s.centery), c.px(7), _status_colour(st), name="conn_dot")
    else:   # no room beside the chips: put the status top left, quietly
        s = c.text(st.connection_line(), 28, scol, name="conn", topleft=(M + c.px(30), M))
        c.dot((M + c.px(9), s.centery), c.px(7), _status_colour(st), name="conn_dot")


# ============================================================= ACCESSIBILITY
def _access_top(c, st, M):
    """Time and date left, connection right. Returns the bottom y."""
    top = c.px(30)
    t = c.text(clock_str(st.now), 72, T.TEXT, "bold", name="time", topleft=(M, top))
    c.text(_date(st.now), 38, T.TEXT_2, name="date", topleft=(M, t.bottom + c.px(14)))
    col = _status_colour(st)
    cl = st.connection_line()
    room = c.w - M - t.right - c.px(90)
    s1 = c.text(cl, c.fit_px(cl, 44, "bold", room, T.ACCESS_MIN_PX), col, "bold", maxw=room, name="conn",
                topright=(c.w - M, top + c.px(10)))
    c.dot((s1.left - c.px(26), s1.centery), c.px(13), col, name="conn_dot")
    c.text(st.sync_line(), 36, T.TEXT_2, name="sync", topright=(c.w - M, s1.bottom + c.px(22)))
    y = t.bottom + c.px(14) + c.px(38) + c.px(30)
    return max(y, c.px(150))


def _access_tiles(c, st, rect):
    """Three large count tiles (wide screens) or three rows (4:3)."""
    x0, y0, W, H = rect
    gap = c.px(24)
    wide = c.w / c.h >= 1.5
    for i, (kind, one, many) in enumerate(PRIMARY):
        n = st.counts[kind]
        live = n > 0
        acc = ACCENT[kind] if live and not st.offline else (T.TEXT_2 if live else T.TEXT_3)
        border = ACCENT[kind] if live and st.recent[kind] and not st.offline else T.LINE
        if wide:
            tw = (W - 2 * gap) // 3
            r = c.panel((x0 + i * (tw + gap), y0, tw, H), T.SURFACE, border, radius=22, width=3,
                        name="tile_" + kind)
            pad = c.px(26)
            ic = c.icon(icon(kind, c.px(64), acc), name="tile_icon_" + kind,
                        topleft=(r.left + pad, r.top + pad))
            if live and st.recent[kind] and not st.offline:
                # "Recent" (not "New"): the wall cannot know what was already
                # seen on the phone until acknowledgement tracking exists.
                _pill(c, "Recent", border, midright=(r.right - pad, ic.centery), name="recent_" + kind)
            label = st.count_label(kind)
            lp = c.fit_px(label, 46, "bold", r.width - 2 * pad, T.ACCESS_MIN_PX)
            sub = None
            if live and st.latest[kind] and not st.offline:
                sub = "Latest " + clock_str(st.latest[kind])
            fn, fl, fs = T.font(c.px(176), "bold"), T.font(c.px(lp), "bold"), T.font(c.px(34))
            area_top, area_bot = ic.bottom + c.px(10), r.bottom - pad
            if sub and area_bot - area_top < fn.get_ascent() + fl.get_height() + fs.get_height() + c.px(30):
                sub = None
            if sub:
                c.text(sub, 34, T.TEXT_2, name="latest_" + kind, midbottom=(r.centerx, area_bot))
                area_bot -= fs.get_height() + c.px(16)
            npx = 176
            while npx > 90 and fn.get_ascent() * 0.8 + fl.get_height() + c.px(34) > area_bot - area_top:
                npx -= 8
                fn = T.font(c.px(npx), "bold")
            group = int(fn.get_ascent() * 0.80) + c.px(34) + fl.get_ascent()
            gy = area_top + (area_bot - area_top - group) // 2
            num = c.text(str(n), npx, acc, "bold", name="count_" + kind,
                         midtop=(r.centerx, gy - int(fn.get_ascent() * 0.20)))
            c.text(label, lp, T.TEXT if live else T.TEXT_3, "bold", name="label_" + kind,
                   midtop=(r.centerx, gy + int(fn.get_ascent() * 0.80) + c.px(34) - int(fl.get_ascent() * 0.2)))
            del num
        else:
            th = (H - 2 * gap) // 3
            r = c.panel((x0, y0 + i * (th + gap), W, th), T.SURFACE, border, radius=20, width=3,
                        name="tile_" + kind)
            pad = c.px(24)
            ic = c.icon(icon(kind, c.px(60), acc), name="tile_icon_" + kind,
                        midleft=(r.left + pad, r.centery))
            num = c.text(str(n), 104, acc, "bold", name="count_" + kind,
                         midleft=(ic.right + c.px(28), r.centery))
            lab = c.text(st.count_label(kind), 48, T.TEXT if live else T.TEXT_3, "bold",
                         name="label_" + kind, midleft=(ic.right + c.px(150), r.centery))
            if live and st.latest[kind] and not st.offline:
                c.text("Latest " + clock_str(st.latest[kind]), 34, T.TEXT_2,
                       name="latest_" + kind, midright=(r.right - pad, r.centery))
            del lab


def _pill(c, s, colour, name="pill", **anchor):
    f = T.font(c.px(34), "bold")
    w, h = f.size(s)
    import pygame
    r = pygame.Rect(0, 0, w + c.px(28), h + c.px(10))
    for k, v in anchor.items():
        setattr(r, k, v)
    c.panel(r, colour, None, radius=14, name=name + "_bg")
    c.text(s, 34, T.BG, "bold", name=name, center=r.center)
    return r


def _count_row(c, st, rect, icon_px, num_px, label_px, min_px, prefix):
    """Icon + count + label for the three kinds on one line, spaced evenly.
    Long labels, then short ones, then smaller type; a label is never dropped."""
    x0, y0, W, H = rect
    cy = y0 + H // 2
    gi, gl = c.px(12), c.px(10)
    fn = T.font(c.px(num_px), "bold")
    for labels in ("long", "short"):
        px = label_px
        while True:
            fl = T.font(c.px(px))
            widths = []
            for kind, _, _ in PRIMARY:
                lab = st.count_label(kind) if labels == "long" else SHORT[kind]
                widths.append(c.px(icon_px) + gi + fn.size(str(st.counts[kind]))[0] + gl + fl.size(lab)[0])
            spare = W - sum(widths)
            if spare >= c.px(60) or px <= min_px:
                break
            px -= 2
        if spare >= c.px(60):
            break
    gap = spare // 3
    x = x0
    for (kind, _, _), w in zip(PRIMARY, widths):
        n = st.counts[kind]
        acc = ACCENT[kind] if n and not st.offline else T.TEXT_3
        lab = st.count_label(kind) if labels == "long" else SHORT[kind]
        ic = c.icon(icon(kind, c.px(icon_px), acc), name=prefix + "icon_" + kind, midleft=(x, cy))
        num = c.text(str(n), num_px, acc, "bold", name=prefix + "n_" + kind, midleft=(ic.right + gi, cy))
        c.text(lab, px, T.TEXT_2 if n else T.TEXT_3, name=prefix + "l_" + kind,
               midleft=(num.right + gl, cy))
        x += w + gap


def _access_strip(c, st, rect):
    """Compact counts strip shown under a notification card."""
    _count_row(c, st, rect, 48, 64, 38, T.ACCESS_MIN_PX, "strip_")


def _access_card(c, st, rect, kind):
    ic_name, col, title, hint = CARD[kind]
    bg = (12, 36, 24) if kind == "call" else T.SURFACE
    r = c.panel(rect, bg, col, radius=26, width=5 if kind == "call" else 4, name="card")
    pad = c.px(48)
    big = r.height > c.px(330)
    isz = c.px(210 if kind == "call" and big else (150 if big else 120))
    ic = c.icon(icon(ic_name, isz, col), name="card_icon", midleft=(r.left + pad, r.centery))
    tx = ic.right + c.px(40)
    avail = r.right - pad - tx
    who = st.card_name()
    preview = st.card_preview()
    tsz = 124 if kind == "call" and big and not who else (96 if big and not preview else 84)
    tp = c.fit_px(title, tsz, "bold", avail, 48)
    lines = [(title, tp, T.TEXT, "bold")]
    if kind == "missed_call" and st.card and st.card.get("ts"):
        lines.append(("at " + clock_str(st.card["ts"]), 52, T.TEXT, "regular"))
    if who:
        wp = 80 if kind == "call" else 60
        lines.append((who, c.fit_px(who, wp, "bold", avail, 40), col, "bold"))
    if preview:
        for ln in T.wrap(preview, T.font(c.px(44)), avail, 2):
            lines.append((ln, 44, T.TEXT, "regular"))
    else:
        hp = 54 if kind == "call" else 46
        lines.append((hint, c.fit_px(hint, hp, "regular", avail, T.ACCESS_MIN_PX), T.TEXT_2, "regular"))
    heights = [T.font(c.px(p), w).get_ascent() for _, p, _, w in lines]
    gap = c.px(22)
    total = sum(heights) + gap * (len(lines) - 1)
    y = r.centery - total // 2
    for (s, p, colr, w), h in zip(lines, heights):
        c.text(s, p, colr, w, maxw=avail, name="card_" + s[:12], topleft=(tx, y - int(h * 0.12)))
        y += h + gap


def accessibility(c, st):
    c.fill()
    M = c.px(44)
    top = _access_top(c, st, M)
    y = top + c.px(10)
    kind = st.card_kind()
    if kind == "call":
        # A call takes the whole main area: nothing competes with it.
        _access_card(c, st, (M, y, c.w - 2 * M, c.h - y - M), "call")
        return
    if st.offline:
        # Solid amber, dark text, its own icon: impossible to miss, and the
        # counts below are dimmed so nobody acts on stale numbers.
        r = c.panel((M, y, c.w - 2 * M, c.px(136)), T.AMBER, None, radius=20, name="offline_banner")
        ic = c.icon(icon("phone_off", c.px(86), T.BG, stroke=2.2), name="offline_icon",
                    midleft=(r.left + c.px(30), r.centery))
        room = r.right - c.px(30) - (ic.right + c.px(28))
        for l1, l2 in (("Check Bluetooth on your iPhone", "The counts below may be out of date"),
                       ("Check Bluetooth on iPhone", "Counts may be out of date")):
            p1 = c.fit_px(l1, 50, "bold", room, 40)
            p2 = c.fit_px(l2, 38, "regular", room, T.ACCESS_MIN_PX)
            if T.font(c.px(p1), "bold").size(l1)[0] <= room and T.font(c.px(p2)).size(l2)[0] <= room:
                break
        f1, f2 = T.font(c.px(p1), "bold"), T.font(c.px(p2))
        g = c.px(16)
        top = r.centery - (f1.get_ascent() + g + f2.get_ascent()) // 2
        c.text(l1, p1, T.BG, "bold", maxw=room, name="offline_msg",
               topleft=(ic.right + c.px(28), top - int(f1.get_ascent() * 0.12)))
        c.text(l2, p2, T.BG, maxw=room, name="offline_msg2",
               topleft=(ic.right + c.px(28), top + f1.get_ascent() + g - int(f2.get_ascent() * 0.12)))
        y = r.bottom + c.px(20)
    if kind:
        strip_h = c.px(110)
        _access_card(c, st, (M, y, c.w - 2 * M, c.h - y - M - strip_h - c.px(20)), kind)
        _access_strip(c, st, (M, c.h - M - strip_h, c.w - 2 * M, strip_h))
        return
    _access_tiles(c, st, (M, y, c.w - 2 * M, c.h - y - M))


# =================================================================== SPATIAL
def _spatial_header(c, st, M):
    top = c.px(30)
    msz = c.px(52)
    cy = top + msz // 2
    t = c.text(clock_str(st.now), 40, T.TEXT, "bold", name="time", midright=(c.w - M, cy))
    left = t.left
    d = c.text(_date(st.now, long=False), 30, T.TEXT_2, name="date", midright=(left - c.px(28), cy))
    left = d.left
    mark = c.icon(icon("beam", msz, T.GOLD), name="logo", topleft=(M, top))
    b = c.text("MotiBeam", 40, T.TEXT, "bold", name="wordmark", midleft=(mark.right + c.px(14), cy))
    f2 = T.font(c.px(40), "light")
    wm2 = b.right + c.px(12) + f2.size("Spatial OS")[0]
    wx = None
    if st.weather:
        need = T.font(c.px(30)).size(st.weather["temp"])[0] + c.px(38 + 10 + 28)
        if left - need > (wm2 if wm2 + c.px(40) < left - need else b.right) + c.px(40):
            wx = left
    if wm2 + c.px(40) < (left - (c.px(120) if wx else 0)):
        c.text("Spatial OS", 40, T.TEXT_2, "light", name="wordmark2", midleft=(b.right + c.px(12), cy))
    if wx:
        w = c.text(st.weather["temp"], 30, T.TEXT_2, name="temp", midright=(wx - c.px(28), cy))
        c.icon(icon(st.weather["key"], c.px(38), T.TEXT_2), name="weather_icon",
               midright=(w.left - c.px(10), cy))
    return mark.bottom + c.px(26)


def _realm_grid(c, rect, selected, cols=3):
    x0, y0, W, H = rect
    gap = c.px(22)
    rows = (len(REALMS) + cols - 1) // cols
    tw, th = (W - (cols - 1) * gap) // cols, (H - (rows - 1) * gap) // rows
    for i, (key, title, sub) in enumerate(REALMS):
        r = (x0 + (i % cols) * (tw + gap), y0 + (i // cols) * (th + gap), tw, th)
        sel = i == selected
        p = c.panel(r, T.SURFACE_2 if sel else T.SURFACE, T.GOLD if sel else T.LINE,
                    radius=22, width=3 if sel else 2, name="realm_" + key)
        acc = T.REALM_ACCENT[key]
        pad = c.px(18)
        isz = c.px(78) if th > c.px(220) else c.px(56)
        lines = title.split("\n")
        tp = min(c.fit_px(l, 34, "bold", p.width - 2 * pad, 22) for l in lines)
        ft, fs = T.font(c.px(tp), "bold"), T.font(c.px(26))
        g1, g2, lh = c.px(18), c.px(12), int(ft.get_ascent() * 1.12)
        th_ = ft.get_ascent() + lh * (len(lines) - 1)
        show_sub = isz + g1 + th_ + g2 + fs.get_ascent() <= p.height - 2 * pad
        fits_two = isz + g1 + th_ <= p.height - 2 * pad
        if not show_sub and len(lines) > 1 and not fits_two:   # one smaller line
            lines = [" ".join(lines)]
            tp = c.fit_px(lines[0], 34, "bold", p.width - 2 * pad, 20)
            ft = T.font(c.px(tp), "bold")
            th_ = ft.get_ascent()
            show_sub = isz + g1 + th_ + g2 + fs.get_ascent() <= p.height - 2 * pad
        total = isz + g1 + th_ + ((g2 + fs.get_ascent()) if show_sub else 0)
        y = p.top + (p.height - total) // 2
        ic = c.icon(icon(key, isz, acc), name="realm_icon_" + key, midtop=(p.centerx, y))
        ty = ic.bottom + g1
        for j, line in enumerate(lines):
            c.text(line, tp, T.TEXT, "bold", name="realm_t_%s_%d" % (key, j),
                   midtop=(p.centerx, ty + j * lh - int(ft.get_ascent() * 0.2)))
        if show_sub:
            c.text(sub, 26, T.TEXT_2, maxw=p.width - 2 * pad, name="realm_s_" + key,
                   midtop=(p.centerx, ty + th_ + g2 - int(fs.get_ascent() * 0.15)))


def _notif_region(c, st, rect, vertical=True):
    import pygame
    r = c.panel(rect, T.SURFACE, T.AMBER if st.offline else T.LINE, radius=22,
                width=3 if st.offline else 2, name="notif_region")
    pad = c.px(24)
    col = _status_colour(st)
    if vertical:
        h = c.text("Notifications", 30, T.TEXT_2, "bold", name="notif_title", topleft=(r.left + pad, r.top + pad))
        y = h.bottom + c.px(22)
        kind = st.card_kind()
        if kind:
            ic_name, kcol, _, _ = CARD[kind]
            title, hint = TITLE_SHORT[kind], "On your iPhone"
            cr = c.panel((r.left + pad, y, r.width - 2 * pad, c.px(150)), T.SURFACE_2, kcol, radius=16,
                         width=3, name="notif_card")
            ic = c.icon(icon(ic_name, c.px(56), kcol), name="notif_card_icon",
                        topleft=(cr.left + c.px(18), cr.top + c.px(20)))
            avail = cr.right - c.px(18) - (ic.right + c.px(16))
            tt = c.text(title, c.fit_px(title, 32, "bold", avail, 20), T.TEXT, "bold", name="notif_card_t",
                        midleft=(ic.right + c.px(16), ic.centery))
            del tt
            c.text(st.card_name() or hint, 26, T.TEXT_2, maxw=cr.width - c.px(36), name="notif_card_h",
                   topleft=(cr.left + c.px(18), ic.bottom + c.px(20)))
            y = cr.bottom + c.px(24)
        for kind, _, _ in PRIMARY:
            n = st.counts[kind]
            acc = ACCENT[kind] if n and not st.offline else T.TEXT_3
            ic = c.icon(icon(kind, c.px(40), acc), name="n_icon_" + kind, topleft=(r.left + pad, y))
            num = c.text(str(n), 44, acc, "bold", name="n_count_" + kind,
                         midleft=(ic.right + c.px(16), ic.centery))
            c.text(st.count_label(kind), 28, T.TEXT_2 if n else T.TEXT_3, name="n_label_" + kind,
                   midleft=(ic.right + c.px(80), ic.centery))
            del num
            y = ic.bottom + c.px(22)
        s2 = c.text(st.sync_line(), 24, T.TEXT_3, name="n_sync", bottomleft=(r.left + pad, r.bottom - pad))
        cl = st.connection_line()
        s1 = c.text(cl, c.fit_px(cl, 28, "bold", r.width - 2 * pad - c.px(26), 18), col, "bold",
                    name="n_conn", bottomleft=(r.left + pad + c.px(26), s2.top - c.px(14)))
        c.dot((r.left + pad + c.px(8), s1.centery), c.px(8), col, name="n_dot")
    else:
        cl = st.connection_line()
        row1 = r.top + pad + c.px(14)
        s1 = c.text(cl, 28, col, "bold", name="n_conn", midleft=(r.left + pad + c.px(26), row1))
        c.dot((r.left + pad + c.px(8), s1.centery), c.px(8), col, name="n_dot")
        c.text(st.sync_line(), 26, T.TEXT_3, name="n_sync", midleft=(s1.right + c.px(24), row1))
        top2 = row1 + c.px(20)
        _count_row(c, st, (r.left + pad, top2, r.width - 2 * pad, r.bottom - pad - top2), 40, 44, 28, 20, "n_")
    del pygame


def spatial(c, st, selected=0):
    c.fill()
    M = c.px(44)
    y = _spatial_header(c, st, M)
    if c.w / c.h >= 1.5:
        side = int(c.w * 0.25)
        _realm_grid(c, (M, y, c.w - 2 * M - side - c.px(24), c.h - y - M), selected)
        _notif_region(c, st, (c.w - M - side, y, side, c.h - y - M), vertical=True)
    else:
        strip = c.px(140)
        _realm_grid(c, (M, y, c.w - 2 * M, c.h - y - M - strip - c.px(22)), selected)
        _notif_region(c, st, (M, c.h - M - strip, c.w - 2 * M, strip), vertical=False)


MODES = {"ambient": ambient, "accessibility": accessibility, "spatial": spatial}


def render(c, st, mode, **kw):
    """Call first: a ringing phone always wins in every mode."""
    if st.card_kind() == "call" and mode != "accessibility":
        mode = "accessibility"
    MODES[mode](c, st, **kw)
