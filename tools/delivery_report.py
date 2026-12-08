#!/usr/bin/env python3
"""Summarise Notification Beam delivery metrics (metadata only).

    python3 tools/delivery_report.py [--since EPOCH|--since-minutes N] [--file PATH]

Reads ~/.local/state/motibeam/delivery_metrics.jsonl written by
notification_bridge.py. Prints counts, delivery latency (iPhone receive ->
wall spool, 1 s resolution from the ANCS Date attribute), Pi pipeline time,
removals, and Bluetooth reconnect / ANCS resubscribe timings.
"""
import argparse, json, os, statistics, time

ap = argparse.ArgumentParser()
ap.add_argument("--file", default=os.path.expanduser("~/.local/state/motibeam/delivery_metrics.jsonl"))
ap.add_argument("--since", type=float, default=0)
ap.add_argument("--since-minutes", type=float)
a = ap.parse_args()
since = time.time() - a.since_minutes * 60 if a.since_minutes else a.since

recs = []
with open(a.file) as f:
    for line in f:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("t", 0) >= since:
            recs.append(r)

def ts(t): return time.strftime("%H:%M:%S", time.localtime(t))
def stats(xs):
    xs = [x for x in xs if x is not None]
    if not xs: return "n/a"
    return "n=%d median=%.1f max=%.1f min=%.1f" % (len(xs), statistics.median(xs), max(xs), min(xs))

by = {}
for r in recs: by.setdefault(r["event"], []).append(r)
print("Window: %s -> %s  (%d records)" % (ts(recs[0]["t"]) if recs else "-", ts(recs[-1]["t"]) if recs else "-", len(recs)))
print("\nCounts:", {k: len(v) for k, v in sorted(by.items())})
shown = by.get("shown", [])
print("\nDelivered to wall by category:", {c: sum(1 for r in shown if r.get("category") == c) for c in sorted({r.get("category") for r in shown})})
print("Delivery latency s (iPhone Date -> wall spool):", stats([r.get("latency_s") for r in shown]))
print("Pi pipeline ms (ANCS event -> wall spool):     ", stats([r.get("pi_pipeline_ms") for r in shown]))
print("Body length chars:", stats([r.get("body_chars") for r in shown]))
print("Removed after on-wall s:", stats([r.get("on_wall_s") for r in by.get("removed", [])]))
for r in by.get("filtered", []): print("  filtered %s id=%s app=%s reason=%s" % (ts(r["t"]), r.get("id"), r.get("app"), r.get("reason")))

print("\nTimeline (link / subscription / delivery):")
down = None
for r in recs:
    e = r["event"]
    extra = ""
    if e == "bt_disconnected": down = r["t"]
    if e == "ancs_subscribed" and down: extra = "  <- resubscribed %.1fs after link loss" % (r["t"] - down); down = None
    if e in ("shown", "duplicate", "filtered"):
        extra = " id=%s %s/%s latency=%ss pipeline=%sms body_chars=%s" % (r.get("id"), r.get("app"), r.get("category"), r.get("latency_s"), r.get("pi_pipeline_ms"), r.get("body_chars"))
    elif e.startswith("removed"):
        extra = " id=%s category=%s on_wall=%ss" % (r.get("id"), r.get("category"), r.get("on_wall_s"))
    elif e == "bt_connected" and r.get("down_for_s") is not None:
        extra = " (link was down %ss)" % r["down_for_s"]
    print("  %s %-18s%s" % (ts(r["t"]), e, extra))
