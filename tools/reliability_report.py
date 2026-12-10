#!/usr/bin/env python3
"""Unattended reliability report for Notification Beam (metadata only).

    python3 tools/reliability_report.py --hours 24 [--out docs/RELIABILITY_<date>.md]
    python3 tools/reliability_report.py --since "2026-12-07 21:11" --until "2026-12-08 12:00"

Inputs: ~/.local/state/motibeam/health.jsonl (5-min snapshots),
~/.local/state/motibeam/delivery_metrics.jsonl (events), and journal error
counts for the observer. Prints Markdown. Never reads notification text.
"""
import argparse
import json
import os
import statistics
import subprocess
import time
from collections import Counter

STATE = os.path.expanduser("~/.local/state/motibeam")


def parse_when(v):
    if v is None:
        return None
    try:
        return float(v)
    except ValueError:
        return time.mktime(time.strptime(v, "%Y-%m-%d %H:%M"))


def load(path, since, until=None):
    out = []
    for p in (path + ".1", path):
        try:
            with open(p) as f:
                for line in f:
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    if r.get("t", 0) >= since and (until is None or r.get("t", 0) < until):
                        out.append(r)
        except OSError:
            pass
    return sorted(out, key=lambda r: r["t"])


def dist(xs):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return "n=0"
    p90 = xs[min(len(xs) - 1, int(round(0.9 * (len(xs) - 1))))]
    return "n=%d median=%s p90=%s max=%s" % (len(xs), round(statistics.median(xs), 2), round(p90, 2),
                                              round(xs[-1], 2))


def hm(t):
    return time.strftime("%a %H:%M", time.localtime(t))


def journal_count(unit, since, pattern, until=None):
    try:
        cmd = ["journalctl", "-u", unit, "--since", "@%d" % since, "-o", "cat", "--no-pager"]
        if until:
            cmd += ["--until", "@%d" % until]
        if os.geteuid() != 0:
            cmd = ["sudo", "-n"] + cmd  # system unit logs need root or systemd-journal
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=60).stdout
        return sum(1 for line in out.splitlines() if pattern in line)
    except Exception:
        return None


def wall_lags(since, until=None):
    """id -> wall_lag_ms from the renderer's '[notif] displayed' journal lines
    (id and category only; no text)."""
    out = {}
    try:
        cmd = ["journalctl", "-u", "motibeam", "--since", "@%d" % since, "-o", "cat", "--no-pager"]
        if until:
            cmd += ["--until", "@%d" % until]
        if os.geteuid() != 0:
            cmd = ["sudo", "-n"] + cmd
        txt = subprocess.run(cmd, capture_output=True, text=True, timeout=60).stdout
        for line in txt.splitlines():
            if "[notif] displayed id=" in line and "wall_lag_ms=" in line:
                try:
                    nid = int(line.split("id=", 1)[1].split()[0])
                    out[nid] = int(line.rsplit("wall_lag_ms=", 1)[1].split()[0])
                except ValueError:
                    pass
    except Exception:
        pass
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=float, default=24)
    ap.add_argument("--since", help="epoch or 'YYYY-MM-DD HH:MM' (overrides --hours)")
    ap.add_argument("--until", help="epoch or 'YYYY-MM-DD HH:MM' (default now)")
    ap.add_argument("--out")
    ap.add_argument("--annotations", default=os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "..", "docs", "test_annotations.json"),
        help="JSON list of deliberate test windows {start, end, what} (local 'YYYY-MM-DD HH:MM:SS')")
    a = ap.parse_args()
    until = parse_when(a.until)
    now = until or time.time()
    since = parse_when(a.since) or now - a.hours * 3600
    a.hours = (now - since) / 3600
    H = load(os.path.join(STATE, "health.jsonl"), since, until)
    M = load(os.path.join(STATE, "delivery_metrics.jsonl"), since, until)
    ev = Counter(r["event"] for r in M)
    L = []
    w = L.append
    w("# Notification Beam reliability report")
    w("")
    w("Window: %s -> %s (%.1f h requested). Generated %s. Metadata only." % (
        hm(H[0]["t"]) if H else hm(since), hm(now), a.hours, time.strftime("%Y-%m-%d %H:%M")))
    w("")
    builds = [(r["t"], r.get("build") or "pre-V0.2.1 (no marker)") for r in M if r["event"] == "bridge_start"]
    w("Bridge starts (build): %s" % (", ".join("%s %s" % (hm(t), b) for t, b in builds) or "none in window"))
    w("")

    # ---------------- coverage
    gaps = [(H[i - 1]["t"], H[i]["t"]) for i in range(1, len(H)) if H[i]["t"] - H[i - 1]["t"] > 600]
    w("## Monitoring coverage")
    w("- Health samples: %d (expected about %d at 5-min interval)." % (len(H), int(a.hours * 12)))
    w("- Gaps over 10 min (Pi off / timer not running): %s" % (
        ", ".join("%s-%s" % (hm(x), hm(y)) for x, y in gaps) if gaps else "none"))
    w("")

    # ---------------- services
    w("## Services")
    w("| Unit | Samples active | Restarts in window | Max RSS MB |")
    w("|---|---|---|---|")
    units = sorted({u for h in H for u in h.get("units", {})})
    for u in units:
        s = [h["units"][u] for h in H if u in h.get("units", {})]
        act = sum(1 for x in s if x.get("active") == "active")
        rs = [x.get("restarts", 0) for x in s]
        rss = [x.get("rss_mb") for x in s if x.get("rss_mb") is not None]
        w("| %s | %d/%d (%.1f%%) | %s | %s |" % (u, act, len(s), 100.0 * act / max(1, len(s)),
                                               (max(rs) - min(rs)) if rs else "-", max(rss) if rss else "-"))
    w("")
    w("Observer journal: %s tracebacks, %s forced reconnects (ATT watchdog), %s Control Point write errors." % (
        journal_count("ancs4linux-observer", since, "Traceback", until),
        journal_count("ancs4linux-observer", since, "forcing reconnect", until),
        journal_count("ancs4linux-observer", since, "Control Point write", until)))
    w("")

    # ---------------- availability (time-weighted from events)
    try:
        ann = json.load(open(a.annotations))
    except Exception:
        ann = []
    def _t(v):
        return time.mktime(time.strptime(v, "%Y-%m-%d %H:%M:%S")) if v else now
    # "proximity" entries label where the phone was (near / away / uncertain);
    # they are not deliberate interruptions.
    # "note_only" entries record context (e.g. work on another unit), not interruptions.
    windows = [(_t(x["start"]), _t(x["end"]), x.get("what", "")) for x in ann
               if "proximity" not in x and not x.get("note_only")]
    proximity = [(_t(x["start"]), _t(x["end"]), x["proximity"]) for x in ann if "proximity" in x]

    def deliberate(t):
        return any(s0 <= t <= s1 for s0, s1, _ in windows)

    first = H[0] if H else {}
    conn = bool(first.get("phone_connected"))
    sub = conn and bool(first.get("ancs_subscribed"))
    t_prev, up_conn, up_sub = since, 0.0, 0.0
    for r in M + [{"t": now, "event": "_end"}]:
        dt = r["t"] - t_prev
        up_conn += dt if conn else 0
        up_sub += dt if sub else 0
        t_prev = r["t"]
        e = r["event"]
        if e == "bt_connected":
            conn = True
        elif e == "bt_disconnected":
            conn, sub = False, False
        elif e == "ancs_subscribed":
            sub = conn
        elif e == "ancs_unsubscribed":
            sub = False
    span = max(1.0, now - since)
    dl = [r for r in M if r["event"] == "bt_disconnected"]
    dl_del = [r for r in dl if deliberate(r["t"])]
    conns = [r for r in M if r["event"] == "bt_connected"]
    w("## Availability (time-weighted from link events)")
    w("- Bluetooth connection available: %.1f%% of the window." % (100.0 * up_conn / span))
    w("- ANCS subscription available (connected and subscribed): %.1f%%." % (100.0 * up_sub / span))
    w("- Disconnects: %d total = %d deliberate (test windows) + %d spontaneous." % (
        len(dl), len(dl_del), len(dl) - len(dl_del)))
    w("- Down time before reconnect, spontaneous only (s): %s" % dist(
        [r.get("down_for_s") for r in conns if not deliberate(r["t"] - (r.get("down_for_s") or 0))]))
    w("- Down time before reconnect, deliberate only (s): %s" % dist(
        [r.get("down_for_s") for r in conns if deliberate(r["t"] - (r.get("down_for_s") or 0))]))
    if proximity:
        def where(t):
            for p0, p1, lab in proximity:
                if p0 <= t <= p1:
                    return lab
            return "unlabelled"
        spont = [r for r in dl if not deliberate(r["t"])]
        for lab in ("near", "away", "uncertain", "unlabelled"):
            secs = sum(max(0, min(p1, now) - max(p0, since)) for p0, p1, l in proximity if l == lab) \
                if lab != "unlabelled" else None
            n_d = sum(1 for r in spont if where(r["t"]) == lab)
            if secs or n_d:
                w("- Phone %s%s: %d spontaneous disconnect(s)." % (
                    lab, "" if secs is None else " for %.1f h of the window" % (secs / 3600.0), n_d))
        w("- Only disconnects while the phone was known to be near can be attributed to the device.")
    # Disconnect reasons from tools/hci_link_logger.py (V0.2.2, optional).
    HL = [r for r in load(os.path.join(STATE, "hci_link.jsonl"), since - 60, until)
          if r.get("event") == "disconnect"]
    if HL:
        def reason(t):
            c = [r for r in HL if abs(r["t"] - t) <= 5]
            return min(c, key=lambda r: abs(r["t"] - t))["reason_name"] if c else "not captured"
        w("- Disconnect reasons, spontaneous: %s; deliberate: %s" % (
            dict(Counter(reason(r["t"]) for r in dl if r not in dl_del)),
            dict(Counter(reason(r["t"]) for r in dl_del))))
    else:
        w("- Disconnect reasons: not captured (HCI link logger not running in this window).")
    # Failed connection attempts: a connect that drops again within 15 s
    # without ANCS ever subscribing (the phone tried and gave up).
    failed, open_c = 0, None
    for r in M:
        e = r["event"]
        if e == "bt_connected":
            open_c = r["t"]
        elif e == "ancs_subscribed":
            open_c = None
        elif e == "bt_disconnected" and open_c is not None:
            failed += r["t"] - open_c <= 15
            open_c = None
    w("- Failed connection attempts (connected, dropped within 15 s, never subscribed): %d." % failed)
    spont = [r.get("down_for_s") or 0 for r in conns
             if not deliberate(r["t"] - (r.get("down_for_s") or 0))]
    w("- Spontaneous absences: %d under 1 min, %d 1-10 min, %d over 10 min "
      "(target: median under 1 min, none over 10 min)." % (
          sum(1 for d in spont if d < 60), sum(1 for d in spont if 60 <= d <= 600),
          sum(1 for d in spont if d > 600)))
    # Effective controller advertising, from the HCI commands the kernel sent
    # (tools/hci_link_logger.py): verifies the interval actually in use.
    AV = [r for r in load(os.path.join(STATE, "hci_link.jsonl"), since - 3600, until)
          if r.get("event") in ("adv_params", "adv_enable", "adv_cmd_result")]
    if AV:
        iv = Counter("%g-%g ms (%d-%d slots)" % (r["min_ms"], r["max_ms"], r["min_slots"], r["max_slots"])
                     for r in AV if r["event"] == "adv_params" and r["t"] >= since)
        on, t_on = 0.0, None
        for r in AV:
            if r["event"] != "adv_enable":
                continue
            if r["enabled"] and t_on is None:
                t_on = max(r["t"], since)
            elif not r["enabled"] and t_on is not None:
                on += max(0.0, r["t"] - t_on)
                t_on = None
        if t_on is not None:
            on += now - t_on
        res = [r for r in AV if r["event"] == "adv_cmd_result" and r["t"] >= since]
        w("- Advertising intervals commanded to the controller: %s. Advertising enabled %.1f%% of the window." % (
            dict(iv) or "none set in window", 100.0 * on / span))
        w("- Controller responses to advertising commands: %d accepted, %d rejected %s. "
          "(Commanded and accepted, not measured over the air: see tools/adv_timing_scan.swift.)" % (
              sum(1 for r in res if r.get("ok")), sum(1 for r in res if not r.get("ok")),
              dict(Counter("%s:0x%02x" % (r["cmd"], r["status"]) for r in res if not r.get("ok")))))
    else:
        w("- Advertising parameters: not captured (HCI link logger not running in this window).")
    if windows:
        inwin = [x for x in windows if x[1] >= since and x[0] <= now]
        w("- Deliberate test windows in range: %s" % (
            "; ".join("%s-%s %s" % (hm(x0), time.strftime("%H:%M", time.localtime(x1)), what)
                      for x0, x1, what in inwin) or "none"))
    w("")

    # ---------------- link
    w("## Phone link")
    ok = [h for h in H if h.get("phone_connected") and h.get("ancs_subscribed")]
    w("- Samples with phone connected and ANCS subscribed: %d/%d (%.1f%%)." % (
        len(ok), len(H), 100.0 * len(ok) / max(1, len(H))))
    states = Counter(h.get("link_state") for h in H)
    w("- Dashboard link state across samples: %s" % dict(states))
    downs = [r.get("down_for_s") for r in M if r["event"] == "bt_connected"]
    w("- Disconnects: %d. Reconnects: %d. Time down before reconnect (s): %s" % (
        ev["bt_disconnected"], ev["bt_connected"], dist(downs)))
    # connect -> subscribed latency
    lat, last_conn = [], None
    for r in M:
        if r["event"] == "bt_connected":
            last_conn = r["t"]
        elif r["event"] == "ancs_subscribed" and last_conn:
            lat.append(r["t"] - last_conn)
            last_conn = None
    w("- Notification readiness, reconnect -> ANCS subscribed (s): %s" % dist(lat))
    full, last_conn = [], None
    for r in M:
        if r["event"] == "bt_connected":
            last_conn = r["t"]
        elif r["event"] == "sync_complete" and last_conn:
            full.append(r["t"] - last_conn)
            last_conn = None
    w("- Full dashboard sync, reconnect -> sync complete (s): %s" % dist(full))
    w("- ATT down events: %d. Observer down/up: %d/%d." % (ev["att_down"], ev["observer_down"], ev["observer_up"]))
    w("")

    # ---------------- sync
    S = [r for r in M if r["event"] == "sync_complete"]
    w("## Reconnect replay (pending resync)")
    A = [r for r in M if r["event"] == "sync_aborted"]
    w("- Syncs started/completed/aborted: %d/%d/%d. Complete (all details fetched): %d. Incomplete: %d." % (
        ev["sync_started"], len(S), len(A), sum(1 for r in S if r.get("complete")),
        sum(1 for r in S if not r.get("complete"))))
    # Outcome of each sync attempt: starts < 5 s apart are one attempt (the
    # observer re-subscribed in a burst); an attempt cut off by a service
    # restart (deploy / reboot) is counted separately, not as a failure.
    attempts, cur = [], None
    for r in M:
        e = r["event"]
        if e == "sync_started":
            if cur and cur["outcome"] is None and r["t"] - cur["last"] < 5:
                cur["last"] = r["t"]
                continue
            if cur and cur["outcome"] is None:
                cur["outcome"] = "superseded"
            cur = {"t": r["t"], "last": r["t"], "outcome": None}
            attempts.append(cur)
        elif cur and cur["outcome"] is None:
            if e == "sync_complete":
                cur["outcome"] = "complete" if r.get("complete") else "incomplete"
            elif e == "sync_aborted":
                cur["outcome"] = "aborted"
            elif e in ("observer_down", "bridge_start"):
                cur["outcome"] = "service_restart"
            elif e == "bt_disconnected":
                cur["outcome"] = "link_drop"
    oc = Counter(a["outcome"] or "in_progress" for a in attempts)
    counted = sum(v for k, v in oc.items() if k not in ("service_restart", "in_progress"))
    w("- Sync attempts by outcome (interrupted vs completed): %s" % dict(oc))
    w("- Resync success rate (complete / attempts not cut by a service restart): %s" % (
        "%d/%d = %.0f%%" % (oc["complete"], counted, 100.0 * oc["complete"] / counted) if counted else "n/a"))
    w("- Confidence: %s" % dict(Counter(r.get("confidence", "n/a (pre-V0.2.1)") for r in S)))
    w("- Control Point requests sent per sync: %s" % dist(
        [(r.get("requests") or {}).get("sent") for r in S]))
    w("- Replayed items fetched in detail per sync: %s" % dist([r.get("detailed") for r in S]))
    w("- Aborted syncs: requests dropped on disconnect: %s" % dist([r.get("dropped_requests") for r in A]))
    w("- Replay size: %s" % dist([r.get("replayed") for r in S]))
    w("- Subscribe -> synced (s): %s" % dist([r.get("took_s") for r in S]))
    req = Counter()
    for r in S:
        req.update(r.get("requests") or {})
    w("- Control Point requests: %s. Items pruned as cleared while away: %d." % (
        dict(req), sum(r.get("pruned", 0) for r in S)))
    w("")

    # ---------------- delivery
    shown = [r for r in M if r["event"] == "shown"]
    w("## Deliveries")
    w("- Cards shown: %d (%s). Duplicates dropped: %d. Replayed (dashboard only): %d." % (
        len(shown), dict(Counter(r.get("category") for r in shown)), ev["duplicate"], ev["replayed"]))
    w("- Filtered: %s" % dict(Counter(r.get("reason") for r in M if r["event"] == "filtered")))
    lag = wall_lags(since, until)
    live = [r for r in shown if not r.get("late")]
    w("- iPhone -> Pi latency, live cards (s; phone timestamp has 1 s resolution): %s" % dist(
        [r.get("latency_s") for r in live]))
    w("- Late cards (recovered after a gap), phone -> Pi (s): %s" % dist(
        [r.get("latency_s") for r in shown if r.get("late")]))
    w("- Pi processing, observer receive -> bridge done (ms): %s" % dist(
        [r.get("pi_pipeline_ms") for r in shown]))
    w("- Wall display lag, bridge -> card on screen (ms): %s" % dist(
        [lag.get(r.get("id")) for r in shown]))
    w("- Pi total, observer receive -> on screen (ms): %s" % dist(
        [r["pi_pipeline_ms"] + lag[r["id"]] for r in shown
         if r.get("pi_pipeline_ms") is not None and r.get("id") in lag]))
    w("- End-to-end, iPhone timestamp -> on screen, live cards (s): %s" % dist(
        [round(r["latency_s"] + lag[r["id"]] / 1000.0, 2) for r in live
         if r.get("latency_s") is not None and r.get("id") in lag]))
    w("- Cards with display evidence: %d/%d." % (sum(1 for r in shown if r.get("id") in lag), len(shown)))
    w("- Removals synced from phone: %d (cards) / %d (pending items)." % (ev["removed"], ev["pending_cleared"]))
    w("")

    # ---------------- pending + device
    w("## Dashboard pending counts")
    P = [h for h in H if h.get("pending")]
    if P:
        w("- Start: %s  End: %s" % (P[0]["pending"], P[-1]["pending"]))
    lastsync = [h.get("last_sync") for h in H if h.get("last_sync")]
    if lastsync:
        w("- Longest gap since last full sync seen in a sample: %.0f min." % (
            max(h["t"] - h["last_sync"] for h in H if h.get("last_sync")) / 60))
    w("")
    w("## Device")
    w("- CPU temperature C: %s" % dist([h.get("cpu_c") for h in H]))
    w("- Load (1 min): %s" % dist([h.get("load1") for h in H]))
    w("")

    # ---------------- remote viewer sessions (tools/remote_viewer)
    # The viewer's capture loop logs monitor_start/monitor_stop on the Pi. CPU,
    # temperature and link figures taken while it ran are not a clean baseline,
    # so the periods are listed here and link drops inside them are flagged.
    V = load(os.path.join(STATE, "monitoring.jsonl"), since - 86400, until)
    periods, depth, t0, fps = [], 0, None, set()
    for r in V:
        if r["event"] == "monitor_start":
            if depth == 0:
                t0, fps = r["t"], set()
            depth += 1
            fps.add(r.get("fps"))
        elif r["event"] == "monitor_stop" and depth > 0:
            depth -= 1
            if depth == 0:
                periods.append((t0, r["t"], fps))
    if depth > 0:
        periods.append((t0, now, fps | {"running"}))
    periods = [(x, y, f) for x, y, f in periods if y >= since and x <= now]

    def viewing(t):
        return any(x <= t <= y for x, y, _ in periods)

    w("## Remote viewer (screen monitoring) periods")
    if not periods:
        w("- None in window: performance and link figures are unaffected by the viewer.")
    else:
        tot = sum(min(y, now) - max(x, since) for x, y, _ in periods)
        w("- %d period(s), %.1f min in total (%.2f%% of the window)." % (
            len(periods), tot / 60, 100.0 * tot / span))
        w("- Periods (fps): %s" % "; ".join(
            "%s-%s (%s)" % (time.strftime("%a %H:%M:%S", time.localtime(x)), time.strftime("%H:%M:%S", time.localtime(y)),
                            ",".join(str(v) for v in sorted(f, key=str)))
            for x, y, f in periods))
        hit = [r for r in dl if viewing(r["t"])]
        w("- Disconnects while the viewer was running: %d%s" % (
            len(hit), (" (" + ", ".join(time.strftime("%H:%M:%S", time.localtime(r["t"])) for r in hit) + ")") if hit else ""))
        w("- Health samples taken while the viewer was running: %d/%d." % (
            sum(1 for h in H if viewing(h["t"])), len(H)))
    w("")
    text = "\n".join(L) + "\n"
    if a.out:
        with open(a.out, "w") as f:
            f.write(text)
    print(text)


if __name__ == "__main__":
    main()
