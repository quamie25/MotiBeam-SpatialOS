#!/usr/bin/env python3
"""Notification Beam health snapshot (metadata only). Run every 5 min by
motibeam-notif-health.timer; appends one JSON line to
~/.local/state/motibeam/health.jsonl. Never reads notification text."""
import json
import os
import subprocess
import time

STATE = os.path.expanduser("~/.local/state/motibeam")
OUT = os.path.join(STATE, "health.jsonl")
DASH = os.path.join(STATE, "dashboard_state.json")
STATUS = "/tmp/motibeam_notifications/status.json"
UNITS = ("ancs4linux-observer", "ancs4linux-advertising",
         "motibeam-notification-bridge", "motibeam", "bluetooth")


def sh(*cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:
        return ""


def unit(u):
    props = dict(line.split("=", 1) for line in sh(
        "systemctl", "show", u, "-p", "ActiveState", "-p", "NRestarts",
        "-p", "MainPID", "-p", "ActiveEnterTimestampMonotonic").splitlines() if "=" in line)
    rss = None
    pid = props.get("MainPID", "0")
    if pid not in ("", "0"):
        try:
            with open("/proc/%s/status" % pid) as f:
                for line in f:
                    if line.startswith("VmRSS:"):
                        rss = int(line.split()[1]) // 1024
        except OSError:
            pass
    return {"active": props.get("ActiveState"), "restarts": int(props.get("NRestarts", 0) or 0),
            "rss_mb": rss}


def main():
    rec = {"t": round(time.time(), 1), "units": {u: unit(u) for u in UNITS}}
    try:
        with open("/sys/class/thermal/thermal_zone0/temp") as f:
            rec["cpu_c"] = round(int(f.read()) / 1000, 1)
    except OSError:
        pass
    try:
        rec["load1"] = os.getloadavg()[0]
    except OSError:
        pass
    try:
        st = json.load(open(STATUS))
        rec["phone_connected"] = st.get("phone_connected")
        rec["ancs_subscribed"] = st.get("ancs_subscribed")
    except Exception:
        pass
    try:
        d = json.load(open(DASH))
        rec["link_state"] = d.get("link", {}).get("state")
        rec["last_sync"] = d.get("link", {}).get("last_sync")
        rec["pending"] = d.get("counts")
        rec["dashboard_enabled"] = d.get("enabled")
    except Exception:
        pass
    rec["le_link"] = "LE" in sh("hcitool", "con")
    os.makedirs(STATE, mode=0o700, exist_ok=True)
    with open(OUT, "a") as f:
        f.write(json.dumps(rec) + "\n")
    os.chmod(OUT, 0o600)


if __name__ == "__main__":
    main()
