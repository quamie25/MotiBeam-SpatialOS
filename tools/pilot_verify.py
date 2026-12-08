#!/usr/bin/env python3
"""Pilot 01 (Pi 5) acceptance checks, run after deploy/pi5/install_pilot.sh.

    sudo python3 -I /opt/motibeam/wall/tools/pilot_verify.py [--display native|720p]
        [--compare-bt-with HOST] [--play-test] [--json]

Read-only, apart from the optional --play-test (a 1 s tone through the S330).
Never opens a capture device for reading and never records. The "cannot record"
check first proves from permissions and ACLs that the capture node is closed to
the motibeam user, and only then tries an unprivileged open(), which must be
refused (EACCES). If the permission check fails, the open() is skipped.

Prints PASS/WARN/FAIL/INFO lines. Never prints Bluetooth addresses: identity
checks report only "same"/"different". Exit status 1 if any FAIL.
"""
import argparse
import glob
import json
import os
import re
import stat
import subprocess
import sys

USER = "motibeam"
UID = 1000
WALL_UNIT = "motibeam-wall.service"
CONFIG = "/home/motibeam/.config/motibeam/notification_beam.json"
S330_ID = "S330"
results = []


def out(level, check, detail=""):
    results.append({"level": level, "check": check, "detail": detail})


def sh(cmd, user=False, timeout=20):
    if user:
        cmd = "runuser -u %s -- env XDG_RUNTIME_DIR=/run/user/%d WAYLAND_DISPLAY=wayland-0 %s" % (USER, UID, cmd)
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
        return r.stdout, r.returncode
    except Exception as e:
        return "", 99


def active(unit):
    return sh("systemctl is-active %s" % unit)[0].strip() == "active"


def enabled(unit):
    return sh("systemctl is-enabled %s 2>/dev/null" % unit)[0].strip()


# ------------------------------------------------------------------ startup
def check_startup():
    out("PASS" if active(WALL_UNIT) else "FAIL", "wall unit active", WALL_UNIT)
    out("PASS" if enabled(WALL_UNIT) == "enabled" else "FAIL", "wall unit enabled", enabled(WALL_UNIT))
    procs = [l for l in sh("ps -eo pid,args")[0].splitlines() if re.search(r"python3?\S* .*spatial_os\.py", l)
             and "bash -c" not in l]
    out("PASS" if len(procs) == 1 else "FAIL", "exactly one wall process", "%d running" % len(procs))
    autostart = glob.glob("/home/*/.config/autostart/*motibeam*") + glob.glob("/etc/xdg/autostart/*motibeam*") + \
        [p for p in glob.glob("/home/*/.config/labwc/autostart") if "spatial_os" in open(p).read()]
    out("PASS" if not autostart else "FAIL", "no desktop autostart launcher", ", ".join(autostart) or "none")
    others = []
    for l in sh("systemctl list-unit-files --no-legend --plain")[0].splitlines():
        u = l.split()[0] if l.split() else ""
        if re.search(r"(motibeam|circlebeam|presence|spatial)", u) and u.endswith(".service") and \
                u not in (WALL_UNIT, "motibeam-notification-bridge.service", "motibeam-notif-health.service"):
            if enabled(u) in ("enabled", "static") or active(u):
                others.append(u)
    out("PASS" if not others else "FAIL", "no second wall launcher (systemd)", ", ".join(others) or "none")


# ------------------------------------------------------------------ audio
def s330_card():
    for idf in glob.glob("/proc/asound/card*/id"):
        if open(idf).read().strip() == S330_ID:
            return int(re.search(r"card(\d+)", idf).group(1))
    return None


def check_audio(play_test):
    card = s330_card()
    if card is None:
        out("FAIL", "Anker S330 present", "no ALSA card with id %s" % S330_ID)
        return
    out("PASS", "Anker S330 present", "ALSA card id %s (card %d; selected by name, not number)" % (S330_ID, card))
    play = glob.glob("/dev/snd/pcmC%dD*p" % card)
    out("PASS" if play else "FAIL", "S330 playback node", ", ".join(play) or "missing")

    # PipeWire: default sink is the S330 by node name; no S330 source node.
    o, _ = sh("wpctl inspect @DEFAULT_AUDIO_SINK@", user=True)
    m = re.search(r'node\.name = "([^"]+)"', o)
    name = m.group(1) if m else ""
    out("PASS" if "S330" in name else "FAIL", "default output is the S330 (by name)", re.sub(r"_[A-Z0-9]{8,}-", "_<serial>-", name) or "none")
    o, _ = sh("wpctl status", user=True)
    src = o.split("Sources:")[1].split("Filters:")[0] if "Sources:" in o and "Filters:" in o else ""
    out("PASS" if "S330" not in src else "FAIL", "no S330 source in PipeWire", "source list %s" % ("empty" if not src.strip(" │├└─\n") else "has entries"))

    # Capture node closed to unprivileged users: mode, owner, ACL, then open().
    caps = glob.glob("/dev/snd/pcmC%dD*c" % card)
    if not caps:
        out("PASS", "S330 capture node", "absent")
    for node in caps:
        st = os.stat(node)
        acl, _ = sh("getfacl -cp %s 2>/dev/null" % node)
        acl_users = [l for l in acl.splitlines() if l.startswith("user:") and not l.startswith("user::")]
        perms_ok = st.st_uid == 0 and st.st_gid == 0 and (st.st_mode & 0o777) == 0 and not acl_users
        out("PASS" if perms_ok else "FAIL", "S330 capture node root-only",
            "%s mode %o uid %d gid %d acl-users %d" % (node, st.st_mode & 0o777, st.st_uid, st.st_gid, len(acl_users)))
        if not perms_ok:
            out("FAIL", "unprivileged record attempt", "skipped: permissions already allow access")
            continue
        o, rc = sh("python3 -I -c \"import os,errno,sys\ntry:\n os.close(os.open('%s', os.O_RDONLY|os.O_NONBLOCK)); print('OPENED')\n"
                   "except PermissionError: print('EACCES')\nexcept OSError as e: print('ERR', errno.errorcode.get(e.errno))\"" % node, user=True)
        out("PASS" if o.strip() == "EACCES" else "FAIL", "unprivileged app cannot open S330 capture", o.strip() or "no result")
    holders = []
    for fd in glob.glob("/proc/[0-9]*/fd/*"):
        try:
            if re.search(r"/dev/snd/pcmC\d+D\d+c$", os.readlink(fd)):
                holders.append(fd.split("/")[2])
        except OSError:
            pass
    out("PASS" if not holders else "FAIL", "no process holds a capture device", ",".join(sorted(set(holders))) or "none")
    if play_test:
        _, rc = sh("pw-play --volume 0.3 /usr/share/sounds/alsa/Front_Center.wav", user=True, timeout=10)
        out("PASS" if rc == 0 else "FAIL", "playback test through default output (heard?)", "rc=%d" % rc)


# ------------------------------------------------------------------ bluetooth
def bt_addr():
    o, _ = sh("btmgmt --index 0 info")
    m = re.search(r"addr ([0-9A-F:]{17})", o)
    return m.group(1) if m else None


def check_bluetooth(compare_host):
    out("PASS" if active("bluetooth") else "FAIL", "bluetooth service active")
    conf = open("/etc/bluetooth/main.conf").read() if os.path.exists("/etc/bluetooth/main.conf") else ""
    out("PASS" if re.search(r"^ControllerMode *= *le", conf, re.M) else "FAIL", "controller LE-only (ANCS)")
    addr = bt_addr()
    dm, _ = sh("dmesg")
    d = re.findall(r"Using default device address \(([0-9A-Fa-f:]{17})\)", dm)
    default = d[-1].upper() if d else None
    if not addr:
        out("FAIL", "controller identity", "no address readable")
    elif addr == "00:00:00:00:00:00" or (default and addr == default):
        out("FAIL", "controller identity unique", "controller still uses the chip's default address")
    else:
        out("PASS", "controller identity unique", "differs from the chip default" if default else "no default reported")
    if compare_host and addr:
        o, rc = sh("ssh -o BatchMode=yes -o ConnectTimeout=8 %s \"sudo -n btmgmt --index 0 info\"" % compare_host, timeout=20)
        m = re.search(r"addr ([0-9A-F:]{17})", o)
        if not m:
            out("WARN", "identity vs other unit", "could not read %s" % compare_host)
        else:
            out("PASS" if m.group(1) != addr else "FAIL", "identity vs other unit", "different" if m.group(1) != addr else "SAME")
    for u in ("ancs4linux-observer", "ancs4linux-advertising", "motibeam-notification-bridge"):
        out("PASS" if active(u) else "FAIL", "%s active" % u)
    out("PASS" if active("motibeam-notif-health.timer") else "WARN", "health snapshot timer active")
    o, _ = sh("bluetoothctl show")
    out("PASS" if re.search(r"Pairable: no", o) else "WARN", "not pairable outside a pairing session")
    bonds = [p for p in glob.glob("/var/lib/bluetooth/*/*") if re.search(r"/([0-9A-F]{2}:){5}[0-9A-F]{2}$", p)]
    out("INFO", "bonded devices", "%d" % len(bonds))


# ------------------------------------------------------------------ network
def check_network():
    o, _ = sh("ss -Hltnu")
    listen = [l.split()[4] for l in o.splitlines() if len(l.split()) > 4]
    bad = [a for a in listen if a.endswith(":5555") or a.endswith(":5900") or a.endswith(":111")]
    out("PASS" if not bad else "FAIL", "no CircleBeam legacy / VNC / rpcbind listener", ", ".join(bad) or "none")
    o, _ = sh("ss -Htn state established")
    legacy = [l for l in o.splitlines() if ":5555" in l]
    out("PASS" if not legacy else "FAIL", "no legacy CircleBeam connection", "%d" % len(legacy))
    for u in ("wayvnc", "wayvnc-control", "rpcbind", "nfs-blkmap", "cups", "cups-browsed", "ModemManager"):
        if active(u):
            out("FAIL", "service off in pilot profile", u)
    out("PASS" if active("ssh") else "WARN", "ssh active (maintenance)")


# ------------------------------------------------------------------ config
def check_config():
    try:
        cfg = json.load(open(CONFIG))
    except Exception as e:
        out("FAIL", "pilot config readable", type(e).__name__)
        return
    for k in ("voice_input_enabled", "presence_enabled", "weather_enabled", "circlebeam_v2_enabled"):
        out("PASS" if cfg.get(k) is not True else "FAIL", "config %s off" % k, str(cfg.get(k, "(absent = off)")))
    out("PASS" if cfg.get("dashboard_enabled") is True else "WARN", "accessibility dashboard on", str(cfg.get("dashboard_enabled")))
    out("PASS" if cfg.get("dashboard_privacy", "count") == "count" else "WARN", "dashboard counts only", str(cfg.get("dashboard_privacy")))
    out("PASS" if cfg.get("privacy_mode") == "title" else "WARN", "cards title-only", str(cfg.get("privacy_mode")))
    out("INFO", "audible mode", str(cfg.get("audio_mode", "silent")))
    mode = os.stat(CONFIG).st_mode & 0o777
    out("PASS" if mode & 0o077 == 0 else "WARN", "config owner-only", "%o" % mode)
    env, _ = sh("systemctl show -p Environment --value %s" % WALL_UNIT)
    for k, v in (("MOTIBEAM_VOICE_INPUT_ENABLED", "false"), ("MOTIBEAM_PRESENCE_ENABLED", "false"),
                 ("MOTIBEAM_WEATHER_ENABLED", "false"), ("PYTHONNOUSERSITE", "1"), ("MOTIBEAM_AUDIO_DEVICE", "default")):
        out("PASS" if "%s=%s" % (k, v) in env.split() else "FAIL", "wall env %s=%s" % (k, v))


# ------------------------------------------------------------------ display / thermal
def check_display(want):
    o, _ = sh("wlr-randr", user=True)
    cur = None
    for line in o.splitlines():
        if "current" in line:
            mm = re.search(r"(\d+)x(\d+) px", line)
            if mm:
                cur = "%sx%s" % mm.groups()
    expect = "1920x1080" if want == "native" else "1280x720"
    out("PASS" if cur == expect else "FAIL", "display mode", "%s (expected %s)" % (cur, expect))
    out("INFO", "display legibility", "confirm visually from the seating position (cards, dashboard, clock)")


def check_thermal():
    t, _ = sh("vcgencmd measure_temp")
    thr, _ = sh("vcgencmd get_throttled")
    m = re.search(r"([\d.]+)", t)
    temp = float(m.group(1)) if m else None
    out("PASS" if temp is not None and temp < 75 else "WARN", "SoC temperature", t.strip())
    out("PASS" if "0x0" in thr else "FAIL", "never throttled since boot", thr.strip())
    fan = [h for h in glob.glob("/sys/class/hwmon/hwmon*/fan1_input")]
    out("PASS" if fan else "WARN", "active cooler detected", "yes" if fan else "no fan tachometer")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--display", choices=("native", "720p"), default="native")
    ap.add_argument("--compare-bt-with", metavar="HOST")
    ap.add_argument("--play-test", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    if os.geteuid() != 0:
        print("run with sudo", file=sys.stderr)
        return 2
    check_startup()
    check_audio(a.play_test)
    check_bluetooth(a.compare_bt_with)
    check_network()
    check_config()
    check_display(a.display)
    check_thermal()
    if a.json:
        print(json.dumps(results, indent=1))
    else:
        for r in results:
            print("%-4s %-50s %s" % (r["level"], r["check"], r["detail"]))
    return 1 if any(r["level"] == "FAIL" for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
