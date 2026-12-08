#!/usr/bin/env python3
"""Automatic rollback guard for the reconnect-advertising experiment.

Runs once a minute (motibeam-adv-guard.timer, as root). It does nothing
unless the experiment drop-in selects MOTIBEAM_ADV_MODE=apple. When any
trigger fires it:

  1. saves the evidence (advertising daemon journal, guard state) under
     ~/backups/adv-rollback-<time>/ (link metadata only, no notification text),
  2. rewrites the drop-in to MOTIBEAM_ADV_MODE=default (today's behaviour),
  3. daemon-reload + restart ancs4linux-advertising only,
  4. appends an "auto_rollback" record to adv_experiment.jsonl,
  5. disables its own timer.

Triggers (thresholds in GUARD_DEFAULTS, overridable by adv_guard.json; set
from the baseline and logger-only results before the experiment starts):

  service instability  advertising or observer daemon not active on 3
                       consecutive checks, or more than N restarts since start
  advertising failure  link down > 90 s but the controller was not told to
                       advertise after the drop (needs the HCI logger), or the
                       controller rejected advertising commands, or the
                       daemon logged repeated register/sync failures
  reliability          one absence longer than the baseline's worst plus a
  regression           margin, or (after 6 h) disconnects or failed attempts
                       per hour above a multiple of the baseline rate

    python3 tools/adv_guard.py --check      # evaluate, act if needed
    python3 tools/adv_guard.py --dry-run    # evaluate, print, change nothing
    python3 tools/adv_guard.py --selftest   # synthetic data only
"""
import json
import os
import shutil
import subprocess
import sys
import time

USER_HOME = os.environ.get("MOTIBEAM_HOME", "/home/motibeam")
STATE = os.path.join(USER_HOME, ".local/state/motibeam")
DROPIN = "/etc/systemd/system/ancs4linux-advertising.service.d/adv.conf"
EXP_LOG = os.path.join(STATE, "adv_experiment.jsonl")
GUARD_STATE = os.path.join(STATE, "adv_guard_state.json")
GUARD_CONF = os.path.join(STATE, "adv_guard.json")
ADV_UNIT, OBS_UNIT = "ancs4linux-advertising", "ancs4linux-observer"

GUARD_DEFAULTS = {
    "max_absence_s": 3600,          # replaced by baseline worst + margin before start
    "min_hours_for_rate": 6,
    "disconnect_rate_factor": 2.0,  # x baseline disconnects/hour
    "disconnect_rate_floor": 5,     # and at least this many more than expected
    "failed_attempts_factor": 2.0,
    "failed_attempts_floor": 3,
    "baseline_disconnects_per_h": None,
    "baseline_failed_per_h": None,
    "max_restarts": 3,
    "inactive_checks": 3,
    "adv_down_grace_s": 90,
    "max_rejected_cmds": 3,
    "max_daemon_errors": 5,
}


def load_jsonl(path, since):
    rows = []
    for p in (path + ".1", path):
        try:
            with open(p) as f:
                for line in f:
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    if r.get("t", 0) >= since:
                        rows.append(r)
        except OSError:
            pass
    return sorted(rows, key=lambda r: r["t"])


def evaluate(now, start, M, HL, units, daemon_errors, cfg, st):
    """Pure decision function. Returns a list of trigger strings (empty = ok).
    M: delivery_metrics rows since start; HL: hci_link rows since start;
    units: {unit: {"active": bool, "restarts": int}}; st: persisted guard state."""
    why = []
    # ---- service instability
    for u, info in units.items():
        base = st.setdefault("restarts0", {}).setdefault(u, info["restarts"])
        if info["restarts"] - base > cfg["max_restarts"]:
            why.append("service_instability: %s restarted %d times" % (u, info["restarts"] - base))
        bad = st.setdefault("inactive", {})
        bad[u] = 0 if info["active"] else bad.get(u, 0) + 1
        if bad[u] >= cfg["inactive_checks"]:
            why.append("service_instability: %s not active for %d checks" % (u, bad[u]))
    # ---- advertising failure
    if daemon_errors >= cfg["max_daemon_errors"]:
        why.append("advertising_failure: %d register/sync errors in daemon journal" % daemon_errors)
    rejected = [r for r in HL if r.get("event") == "adv_cmd_result" and not r.get("ok")]
    if len(rejected) >= cfg["max_rejected_cmds"]:
        why.append("advertising_failure: controller rejected %d advertising commands" % len(rejected))
    last_disc = last_conn = None
    for r in M:
        if r["event"] == "bt_disconnected":
            last_disc = r["t"]
        elif r["event"] == "bt_connected":
            last_conn = r["t"]
    down = last_disc is not None and (last_conn is None or last_conn < last_disc)
    logger_up = bool(HL)            # HCI logger running (it writes logger_start)
    if down and logger_up and now - last_disc > cfg["adv_down_grace_s"]:
        on = [r for r in HL if r.get("event") == "adv_enable" and r.get("enabled")
              and r["t"] >= last_disc - 2]
        if not on:
            why.append("advertising_failure: link down %.0f s, controller never enabled advertising"
                       % (now - last_disc))
    # ---- reliability regression
    if down and now - last_disc > cfg["max_absence_s"]:
        why.append("regression: absence %.0f min > %.0f min" % ((now - last_disc) / 60,
                                                                cfg["max_absence_s"] / 60))
    for r in M:
        if r["event"] == "bt_connected" and (r.get("down_for_s") or 0) > cfg["max_absence_s"]:
            why.append("regression: absence %.0f min > %.0f min" % (r["down_for_s"] / 60,
                                                                    cfg["max_absence_s"] / 60))
            break
    hours = (now - start) / 3600
    if hours >= cfg["min_hours_for_rate"]:
        n_disc = sum(1 for r in M if r["event"] == "bt_disconnected")
        b = cfg.get("baseline_disconnects_per_h")
        if b is not None:
            exp = b * hours
            if n_disc > exp * cfg["disconnect_rate_factor"] and n_disc >= exp + cfg["disconnect_rate_floor"]:
                why.append("regression: %d disconnects in %.1f h, baseline rate predicts %.1f"
                           % (n_disc, hours, exp))
        failed, open_c = 0, None
        for r in M:
            if r["event"] == "bt_connected":
                open_c = r["t"]
            elif r["event"] == "ancs_subscribed":
                open_c = None
            elif r["event"] == "bt_disconnected" and open_c is not None:
                failed += r["t"] - open_c <= 15
                open_c = None
        bf = cfg.get("baseline_failed_per_h")
        if bf is not None:
            exp = bf * hours
            if failed > exp * cfg["failed_attempts_factor"] and failed >= exp + cfg["failed_attempts_floor"]:
                why.append("regression: %d failed connection attempts in %.1f h, baseline predicts %.1f"
                           % (failed, hours, exp))
    return why


# ---------------------------------------------------------------- system side

def sh(*cmd):
    return subprocess.run(cmd, capture_output=True, text=True).stdout.strip()


def experiment_active():
    try:
        return "MOTIBEAM_ADV_MODE=apple" in open(DROPIN).read()
    except OSError:
        return False


def unit_info(u):
    out = dict(l.split("=", 1) for l in sh("systemctl", "show", u, "-p", "ActiveState",
                                            "-p", "NRestarts").splitlines() if "=" in l)
    return {"active": out.get("ActiveState") == "active", "restarts": int(out.get("NRestarts") or 0)}


def daemon_errors(start):
    j = sh("journalctl", "-u", ADV_UNIT, "--since", "@%d" % int(start), "-o", "cat", "--no-pager")
    return sum(1 for l in j.splitlines()
               if "register reconnect advert:" in l or "Reconnect advertising sync failed" in l
               or "Traceback" in l)


def log_exp(rec):
    os.makedirs(STATE, exist_ok=True)
    with open(EXP_LOG, "a") as f:
        f.write(json.dumps(rec) + "\n")


def rollback(why, start):
    stamp = time.strftime("%Y%m%d-%H%M%S")
    ev = os.path.join(USER_HOME, "backups", "adv-rollback-" + stamp)
    os.makedirs(ev, exist_ok=True)
    with open(os.path.join(ev, "advertising-journal.txt"), "w") as f:
        f.write(sh("journalctl", "-u", ADV_UNIT, "--since", "@%d" % int(start), "--no-pager"))
    for p in (DROPIN, GUARD_STATE, EXP_LOG):
        if os.path.exists(p):
            shutil.copy2(p, ev)
    with open(DROPIN) as f:
        conf = f.read()
    with open(DROPIN, "w") as f:
        f.write(conf.replace("MOTIBEAM_ADV_MODE=apple", "MOTIBEAM_ADV_MODE=default")
                + "# auto-rolled back %s: %s\n" % (stamp, "; ".join(why)))
    sh("systemctl", "daemon-reload")
    sh("systemctl", "restart", ADV_UNIT)
    ok = unit_info(ADV_UNIT)["active"]
    log_exp({"t": round(time.time(), 3), "event": "auto_rollback", "why": why,
             "evidence": ev, "advertising_active_after": ok})
    sh("systemctl", "disable", "--now", "motibeam-adv-guard.timer")
    print("ROLLED BACK: %s (evidence %s)" % ("; ".join(why), ev), flush=True)


def check(dry):
    if not experiment_active():
        print("experiment not active; nothing to do")
        return 0
    cfg = dict(GUARD_DEFAULTS)
    try:
        cfg.update(json.load(open(GUARD_CONF)))
    except (OSError, ValueError):
        pass
    try:
        st = json.load(open(GUARD_STATE))
    except (OSError, ValueError):
        st = {}
    first = "start" not in st
    start = st.setdefault("start", time.time())
    if first and not dry:
        log_exp({"t": round(start, 3), "event": "experiment_start", "config": cfg})
    now = time.time()
    M = load_jsonl(os.path.join(STATE, "delivery_metrics.jsonl"), start - 7200)
    pre = [r for r in M if r["t"] < start]
    M = [r for r in M if r["t"] >= start]
    # carry an absence that began before the start into the window
    if pre and pre[-1]["event"] == "bt_disconnected" and not any(r["event"] == "bt_connected" for r in M):
        M.insert(0, pre[-1])
    HL = load_jsonl(os.path.join(STATE, "hci_link.jsonl"), start - 7200)
    units = {u: unit_info(u) for u in (ADV_UNIT, OBS_UNIT)}
    why = evaluate(now, start, M, HL, units, daemon_errors(start), cfg, st)
    if not dry:
        with open(GUARD_STATE, "w") as f:
            json.dump(st, f)
    if why:
        if dry:
            print("WOULD ROLL BACK: " + "; ".join(why))
        else:
            rollback(why, start)
        return 1
    print("ok (%.1f h into experiment)" % ((now - start) / 3600))
    return 0


def selftest():
    cfg = dict(GUARD_DEFAULTS, max_absence_s=2400, baseline_disconnects_per_h=0.5,
               baseline_failed_per_h=0.1)
    up = {ADV_UNIT: {"active": True, "restarts": 0}, OBS_UNIT: {"active": True, "restarts": 0}}
    t0 = 1_000_000.0
    # healthy: one 40 s drop, advertising enabled, reconnected
    M = [{"t": t0 + 100, "event": "bt_disconnected"},
         {"t": t0 + 140, "event": "bt_connected", "down_for_s": 40},
         {"t": t0 + 143, "event": "ancs_subscribed"}]
    HL = [{"t": t0, "event": "logger_start"}, {"t": t0 + 101, "event": "adv_enable", "enabled": 1}]
    assert evaluate(t0 + 600, t0, M, HL, up, 0, cfg, {}) == []
    # advertising failure: down 120 s, no adv_enable after the drop
    M2 = [{"t": t0 + 100, "event": "bt_disconnected"}]
    HL2 = [{"t": t0, "event": "logger_start"}]
    w = evaluate(t0 + 221, t0, M2, HL2, up, 0, cfg, {})
    assert any("never enabled advertising" in x for x in w), w
    # no logger -> that check is skipped, not a false trigger
    assert evaluate(t0 + 221, t0, M2, [], up, 0, cfg, {}) == []
    # controller rejected commands
    rej = HL + [{"t": t0 + 5, "event": "adv_cmd_result", "ok": False, "status": 0x12}] * 3
    assert any("rejected" in x for x in evaluate(t0 + 600, t0, M, rej, up, 0, cfg, {}))
    # long ongoing absence
    HL3 = HL2 + [{"t": t0 + 101, "event": "adv_enable", "enabled": 1}]
    assert any("absence" in x for x in evaluate(t0 + 2600, t0, M2, HL3, up, 0, cfg, {}))
    # instability: inactive 3 checks in a row
    st = {}
    down = {ADV_UNIT: {"active": False, "restarts": 0}, OBS_UNIT: {"active": True, "restarts": 0}}
    for _ in range(2):
        assert evaluate(t0 + 600, t0, M, HL, down, 0, cfg, st) == []
    assert any("not active" in x for x in evaluate(t0 + 600, t0, M, HL, down, 0, cfg, st))
    # restarts
    st = {}
    evaluate(t0 + 60, t0, M, HL, up, 0, cfg, st)
    many = {ADV_UNIT: {"active": True, "restarts": 4}, OBS_UNIT: {"active": True, "restarts": 0}}
    assert any("restarted 4" in x for x in evaluate(t0 + 600, t0, M, HL, many, 0, cfg, st))
    # rate regression after 6 h: 12 disconnects vs 3 expected
    Mr = []
    for i in range(12):
        Mr += [{"t": t0 + 1000 * i + 10, "event": "bt_disconnected"},
               {"t": t0 + 1000 * i + 40, "event": "bt_connected", "down_for_s": 30},
               {"t": t0 + 1000 * i + 42, "event": "ancs_subscribed"}]
    HLr = HL + [{"t": t0 + 1000 * i + 11, "event": "adv_enable", "enabled": 1} for i in range(12)]
    w = evaluate(t0 + 6.5 * 3600, t0, Mr, HLr, up, 0, cfg, {})
    assert any("disconnects" in x for x in w), w
    # same count before 6 h: no rate verdict yet
    assert evaluate(t0 + 3 * 3600, t0, Mr, HLr, up, 0, cfg, {}) == []
    # daemon errors
    assert any("daemon journal" in x for x in evaluate(t0 + 600, t0, M, HL, up, 5, cfg, {}))
    print("selftest ok")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
    elif "--dry-run" in sys.argv:
        sys.exit(check(dry=True))
    else:
        sys.exit(check(dry=False))
