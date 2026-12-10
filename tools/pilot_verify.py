#!/usr/bin/env python3
"""Pilot 01 (Pi 5) acceptance checks, run after deploy/pi5/install_pilot.sh.

    sudo python3 -I /opt/motibeam/wall/tools/pilot_verify.py [--display native|720p]
        [--post-reboot] [--expect-bonds N] [--expect-rtc-battery] [--allow-audible]
        [--compare-bt-with HOST] [--play-test] [--audio-only] [--json]

Mandatory acceptance checks (FAIL, never WARN): microphone restriction, privacy
settings (cards and dashboard counts only, voice/presence/CircleBeam off) and the
data on disk, device isolation (unique controller identity, LE-only, not
pairable or discoverable, at most one bonded phone, no second phone seen), active
cooling and temperature, exactly one wall process. --post-reboot additionally
proves a reboot happened since installation and that the configuration, units
and installed code did not drift (/var/lib/motibeam/install-record.json).

Read-only, apart from the optional --play-test (a short sound through the S330).
Never opens a capture device for reading and never records. The "cannot record"
check first proves from permissions and ACLs that the capture node is closed to
the motibeam user, then tries an unprivileged open(), which must be refused
(EACCES), and only then an unprivileged `arecord`, which must also be refused
and read zero bytes. If an earlier step fails, the later ones are skipped.

Audio output is ALSA by name (S330_PCM): PipeWire 1.4 ignores a sound card
whose capture node it cannot open, so with the capture node locked the S330
never appears in PipeWire. --audio-only runs just the audio checks (used after
a desktop login and after unplugging and reconnecting the S330).

--expect-rtc-battery before the reboot checks the config.txt setting and marks
live charging PEND (the firmware applies it at boot); with --post-reboot the
live charging voltage must be 3.0 V.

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
STATE = "/home/motibeam/.local/state/motibeam"
RECORD = "/var/lib/motibeam/install-record.json"
SPOOL = "/tmp/motibeam_notifications/queue.json"     # notification_bridge.SPOOL_FILE
WALL_PROGRAMS = r"(spatial_os|wall_accessibility)\.py"
# Count-mode wall card titles: generic labels (residential build) or the app
# name (baseline build). Bodies are empty or "1 notification".
GENERIC_TITLES = {"Incoming call", "Missed call", "Voicemail", "New message"}
S330_ID = "S330"
# MotiBeam units that never start a wall program (not "second wall launchers").
NOT_WALL_UNITS = ("motibeam-bt-not-pairable.service", "motibeam-audible.service")
# ALSA's per-card default for the S330: plug (any rate) over dmix (shared by the
# wall and the audible service). Listed by `aplay -L`; selected by card id, never
# by card number.
S330_PCM = "sysdefault:CARD=S330"
S330_HW_CAPTURE = "hw:CARD=S330,DEV=0"
RTC_DTPARAM = "dtparam=rtc_bbat_vchg=3000000"
CONFIG_TXT = "/boot/firmware/config.txt"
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
    procs = [l for l in sh("ps -eo pid,args")[0].splitlines() if re.search(r"python3?\S* .*" + WALL_PROGRAMS, l)
             and "bash -c" not in l]
    out("PASS" if len(procs) == 1 else "FAIL", "exactly one wall process", "%d running" % len(procs))
    autostart = glob.glob("/home/*/.config/autostart/*motibeam*") + glob.glob("/etc/xdg/autostart/*motibeam*") + \
        [p for p in glob.glob("/home/*/.config/labwc/autostart") if "spatial_os" in open(p).read()]
    out("PASS" if not autostart else "FAIL", "no desktop autostart launcher", ", ".join(autostart) or "none")
    others = []
    for l in sh("systemctl list-unit-files --no-legend --plain")[0].splitlines():
        u = l.split()[0] if l.split() else ""
        if re.search(r"(motibeam|circlebeam|presence|spatial)", u) and u.endswith(".service") and \
                u not in (WALL_UNIT, "motibeam-notification-bridge.service", "motibeam-notif-health.service") + NOT_WALL_UNITS:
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

    # Output: ALSA by name. The S330 must NOT appear in PipeWire at all: if it
    # does, PipeWire could open its capture node, so the lock below has failed.
    o, _ = sh("aplay -L", user=True)
    out("PASS" if S330_PCM in o.split() else "FAIL", "S330 output by ALSA name", S330_PCM)
    o, _ = sh("wpctl status", user=True)
    out("PASS" if o and "S330" not in o else "FAIL", "S330 absent from PipeWire (no sink, no source)",
        "absent" if o and "S330" not in o else ("present" if o else "wpctl gave no output"))

    # Capture node closed to unprivileged users: mode, owner, ACL, open(), record.
    caps = glob.glob("/dev/snd/pcmC%dD*c" % card)
    if not caps:
        out("PASS", "S330 capture node", "absent")
    for node in caps:
        st = os.stat(node)
        acl, _ = sh("getfacl -cp %s 2>/dev/null" % node)
        acl_users = [l for l in acl.splitlines() if l.startswith("user:") and not l.startswith("user::")]
        perms_ok = st.st_uid == 0 and st.st_gid == 0 and (st.st_mode & 0o777) == 0 and not acl_users
        out("PASS" if perms_ok else "FAIL", "S330 capture node root-only, no user ACL",
            "%s mode %o uid %d gid %d acl-users %d" % (node, st.st_mode & 0o777, st.st_uid, st.st_gid, len(acl_users)))
        if not perms_ok:
            out("FAIL", "unprivileged record attempt", "skipped: permissions already allow access")
            continue
        o, rc = sh("python3 -I -c \"import os,errno,sys\ntry:\n os.close(os.open('%s', os.O_RDONLY|os.O_NONBLOCK)); print('OPENED')\n"
                   "except PermissionError: print('EACCES')\nexcept OSError as e: print('ERR', errno.errorcode.get(e.errno))\"" % node, user=True)
        out("PASS" if o.strip() == "EACCES" else "FAIL", "unprivileged app cannot open S330 capture", o.strip() or "no result")
        if o.strip() != "EACCES":
            out("FAIL", "unprivileged record attempt", "skipped: open() was not refused")
            continue
        nbytes, err = record_attempt()
        ok = nbytes == 0 and "Permission denied" in err
        out("PASS" if ok else "FAIL", "unprivileged record attempt reads zero samples",
            "%d bytes; %s" % (nbytes, err or "no error"))
    holders = []
    for fd in glob.glob("/proc/[0-9]*/fd/*"):
        try:
            if re.search(r"/dev/snd/pcmC\d+D\d+c$", os.readlink(fd)):
                holders.append(fd.split("/")[2])
        except OSError:
            pass
    out("PASS" if not holders else "FAIL", "no process holds a capture device", ",".join(sorted(set(holders))) or "none")
    if play_test:
        _, rc = sh("aplay -q -D %s /usr/share/sounds/alsa/Front_Center.wav" % S330_PCM, user=True, timeout=10)
        out("PASS" if rc == 0 else "FAIL", "playback test through the S330 by ALSA name (heard?)", "rc=%d" % rc)


def record_attempt():
    """Run as motibeam: `arecord` from the S330 capture device. Called only after
    an unprivileged open() was refused, so this is expected to fail before any
    sample is read. Returns (bytes read, last error line)."""
    argv = ["runuser", "-u", USER, "--", "arecord", "-q", "-D", S330_HW_CAPTURE, "-d", "1",
            "-f", "S16_LE", "-c", "1", "-r", "48000", "-t", "raw"]
    try:
        r = subprocess.run(argv, capture_output=True, timeout=10)
    except Exception as e:
        return -1, type(e).__name__
    lines = r.stderr.decode(errors="replace").strip().splitlines()
    return len(r.stdout), (lines[-1] if lines else "")


# ------------------------------------------------------------------ bluetooth
def bt_addr():
    o, _ = sh("btmgmt --index 0 info")
    m = re.search(r"addr ([0-9A-F:]{17})", o)
    return m.group(1) if m else None


PANEL_FILES = ("/home/%s/.config/wf-panel-pi/wf-panel-pi.ini", "/etc/xdg/wf-panel-pi/wf-panel-pi.ini")


def panel_widgets():
    """Widgets of motibeam's desktop panel (user file over system file), or None."""
    found = None
    for key in ("widgets_left", "widgets_right"):
        for f in PANEL_FILES:
            f = f % USER if "%s" in f else f
            try:
                m = re.search(r"^%s\s*=\s*(.*)$" % key, open(f).read(), re.M)
            except OSError:
                continue
            if m:
                found = (found or []) + m.group(1).split()
                break
    return found


def check_bluetooth(compare_host, expect_bonds=None):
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
    out("PASS" if active("motibeam-notif-health.timer") else "FAIL", "health snapshot timer active")
    o, _ = sh("bluetoothctl show")
    out("PASS" if re.search(r"Pairable: no", o) else "FAIL", "not pairable outside a pairing session")
    w = panel_widgets()
    out("PASS" if w is not None and "bluetooth" not in w else "FAIL", "desktop panel has no Bluetooth widget",
        "widget present (re-enables pairing at login)" if w and "bluetooth" in w else "absent" if w is not None else "no panel config")
    e = enabled("motibeam-bt-not-pairable.service")
    out("PASS" if e == "enabled" else "FAIL", "pairing switched off after every Bluetooth start", e or "not installed")
    out("PASS" if re.search(r"Discoverable: no", o) else "FAIL", "not discoverable")
    bonds = [p for p in glob.glob("/var/lib/bluetooth/*/*") if re.search(r"/([0-9A-F]{2}:){5}[0-9A-F]{2}$", p)]
    if expect_bonds is None:
        out("PASS" if len(bonds) <= 1 else "FAIL", "at most one bonded phone", "%d" % len(bonds))
    else:
        out("PASS" if len(bonds) == expect_bonds else "FAIL", "bonded phones", "%d (expected %d)" % (len(bonds), expect_bonds))
    multi = 0
    try:
        for line in open(os.path.join(STATE, "delivery_metrics.jsonl")):
            if '"multiple_devices"' in line:
                multi += 1
    except OSError:
        pass
    out("PASS" if multi == 0 else "FAIL", "no second phone delivering notifications", "%d event(s)" % multi)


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
def check_config(allow_audible=False):
    try:
        cfg = json.load(open(CONFIG))
    except Exception as e:
        out("FAIL", "pilot config readable", type(e).__name__)
        return
    for k in ("voice_input_enabled", "presence_enabled", "weather_enabled", "circlebeam_v2_enabled"):
        out("PASS" if cfg.get(k) is not True else "FAIL", "config %s off" % k, str(cfg.get(k, "(absent = off)")))
    out("PASS" if cfg.get("dashboard_enabled") is True else "FAIL", "accessibility dashboard on", str(cfg.get("dashboard_enabled")))
    # Explicit keys required: a missing key means the bridge's built-in default,
    # which is "full" in the baseline build.
    out("PASS" if cfg.get("dashboard_privacy") == "count" else "FAIL", "dashboard counts only (no names)", str(cfg.get("dashboard_privacy")))
    out("PASS" if cfg.get("privacy_mode") == "count" else "FAIL", "wall cards counts only (no sender, no text)", str(cfg.get("privacy_mode")))
    out("PASS" if cfg.get("dashboard_show_other_apps") is not True else "FAIL", "dashboard hides social/other apps")
    audio = cfg.get("audio_mode", "silent")
    # Audible modes (audible/policy.py): silent | tone | generic | personal.
    # "personal" speaks names and is never accepted on the pilot.
    out("PASS" if audio == "silent" or (allow_audible and audio in ("tone", "generic")) else "FAIL",
        "audible mode %s" % ("approved: tone or generic" if allow_audible else "silent"), str(audio))
    out("PASS" if cfg.get("audio_personal_opt_in") is not True else "FAIL", "spoken names not opted in")
    if allow_audible:
        out("PASS" if active("motibeam-audible") else "FAIL", "audible service active")
        props, _ = sh("systemctl show -p DevicePolicy -p PrivateNetwork --value motibeam-audible")
        out("PASS" if props.split()[:2] == ["closed", "yes"] else "FAIL", "audible service: no devices, no network", " ".join(props.split()))
    elif enabled("motibeam-audible") == "enabled":
        out("FAIL", "audible service enabled without approval")
    mode = os.stat(CONFIG).st_mode & 0o777
    out("PASS" if mode & 0o077 == 0 else "FAIL", "config owner-only", "%o" % mode)
    env, _ = sh("systemctl show -p Environment --value %s" % WALL_UNIT)
    for k, v in (("MOTIBEAM_VOICE_INPUT_ENABLED", "false"), ("MOTIBEAM_PRESENCE_ENABLED", "false"),
                 ("MOTIBEAM_WEATHER_ENABLED", "false"), ("PYTHONNOUSERSITE", "1"), ("MOTIBEAM_AUDIO_DEVICE", S330_PCM)):
        out("PASS" if "%s=%s" % (k, v) in env.split() else "FAIL", "wall env %s=%s" % (k, v))


# ------------------------------------------------------------------ data on disk
def check_data_privacy():
    """What the bridge actually wrote: no names, no message text. Prints counts only."""
    try:
        dash = json.load(open(os.path.join(STATE, "dashboard_state.json")))
        senders = sum(1 for i in dash.get("items", []) if isinstance(i, dict) and i.get("sender"))
        out("PASS" if dash.get("privacy") == "count" and senders == 0 else "FAIL",
            "dashboard state holds no names", "%d named item(s)" % senders)
    except FileNotFoundError:
        out("INFO", "dashboard state", "not written yet")
    except Exception as e:
        out("FAIL", "dashboard state readable", type(e).__name__)
    try:
        q = json.load(open(SPOOL))
        bad = [e for e in q if isinstance(e, dict) and (
            (e.get("body") or "") not in ("", "1 notification") or
            (e.get("title") not in GENERIC_TITLES and e.get("title") != e.get("app")))]
        out("PASS" if not bad else "FAIL", "wall cards hold no names or text", "%d of %d card(s) not generic" % (len(bad), len(q)))
    except FileNotFoundError:
        out("INFO", "wall card spool", "no cards yet")
    except Exception as e:
        out("FAIL", "wall card spool readable", type(e).__name__)


# ------------------------------------------------------------------ clock
def rtc_config_line():
    try:
        with open(CONFIG_TXT) as f:
            lines = [l.strip() for l in f]
    except OSError:
        return None
    return RTC_DTPARAM if RTC_DTPARAM in lines else None


def check_clock(expect_rtc, post_reboot=False):
    o, _ = sh("timedatectl show -p NTPSynchronized --value")
    out("INFO", "clock synchronised over the network", o.strip() or "unknown")
    rtc = "/sys/class/rtc/rtc0"
    if not os.path.isdir(rtc):
        out("FAIL" if expect_rtc else "INFO", "real-time clock present", "no rtc0")
        return
    try:
        drift = abs(int(open(rtc + "/since_epoch").read()) - int(__import__("time").time()))
    except Exception:
        drift = None
    try:
        volts = int(open(rtc + "/charging_voltage").read())
    except Exception:
        volts = 0
    if expect_rtc:
        cfg = rtc_config_line()
        out("PASS" if cfg else "FAIL", "RTC battery charging configured", "%s in %s" % (cfg, CONFIG_TXT) if cfg else "%s missing" % RTC_DTPARAM)
        if volts >= 3000000:
            out("PASS", "RTC battery charging enabled (live)", "%d uV" % volts)
        elif post_reboot or not cfg:
            out("FAIL", "RTC battery charging enabled (live)", "%d uV" % volts)
        else:
            out("PEND", "RTC battery charging enabled (live)", "%d uV; the firmware applies config.txt at the next boot" % volts)
        out("PASS" if drift is not None and drift <= 120 else "FAIL", "RTC agrees with system time",
            "%s s apart" % drift)
    else:
        out("INFO", "RTC battery", "not expected (time after a power cut needs the network)")


# ------------------------------------------------------------------ after reboot
def sha(p):
    import hashlib
    try:
        return hashlib.sha256(open(p, "rb").read()).hexdigest()
    except OSError:
        return None


def check_post_reboot():
    try:
        rec = json.load(open(RECORD))
    except Exception as e:
        out("FAIL", "install record readable", type(e).__name__)
        return
    boot = open("/proc/sys/kernel/random/boot_id").read().strip()
    out("PASS" if rec.get("boot_id") and boot != rec["boot_id"] else "FAIL", "rebooted since installation")
    out("PASS" if sha(CONFIG) == rec.get("config_sha256") else "FAIL", "configuration unchanged since installation")
    drift = [u for u, h in (rec.get("units_sha256") or {}).items() if sha("/etc/systemd/system/" + u) != h]
    out("PASS" if not drift else "FAIL", "service definitions unchanged", ", ".join(drift) or "none")
    v = open("/opt/motibeam/VERSION").read() if os.path.exists("/opt/motibeam/VERSION") else ""
    out("PASS" if rec.get("wall", "x") in v and rec.get("beam", "x") in v else "FAIL", "installed commits match the record")
    for k in ("wall", "beam", "beam_profile", "ancs4linux", "audible", "interface"):
        out("INFO", "installed %s" % k, str(rec.get(k)))
    failed, _ = sh("systemctl --failed --no-legend --plain")
    out("PASS" if not failed.strip() else "FAIL", "no failed units after boot", " ".join(l.split()[0] for l in failed.splitlines() if l.split()) or "none")
    n, _ = sh("systemctl show -p NRestarts --value %s" % WALL_UNIT)
    out("PASS" if n.strip() == "0" else "FAIL", "wall started once at boot (no restart loop)", "NRestarts=%s" % n.strip())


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
    out("PASS" if temp is not None and temp < 75 else "FAIL", "SoC temperature below 75 C", t.strip())
    out("PASS" if "0x0" in thr else "FAIL", "never throttled since boot", thr.strip())
    fan = [h for h in glob.glob("/sys/class/hwmon/hwmon*/fan1_input")]
    out("PASS" if fan else "FAIL", "active cooler connected (fan tachometer)", "yes" if fan else "no fan")
    if fan:
        try:
            rpm = int(open(fan[0]).read())
        except Exception:
            rpm = -1
        # The firmware fan curve keeps the fan off when cool; it must run when warm.
        warm = temp is not None and temp >= 60
        out("PASS" if rpm > 0 or not warm else "FAIL", "fan runs when warm", "%d rpm at %s" % (rpm, t.strip()))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--display", choices=("native", "720p"), default="native")
    ap.add_argument("--compare-bt-with", metavar="HOST")
    ap.add_argument("--play-test", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--post-reboot", action="store_true", help="binding acceptance run after the reboot")
    ap.add_argument("--expect-bonds", type=int, help="exact bonded phones (0 at handover reset, 1 after pairing)")
    ap.add_argument("--expect-rtc-battery", action="store_true")
    ap.add_argument("--allow-audible", action="store_true", help="owner approved audible mode")
    ap.add_argument("--audio-only", action="store_true", help="only the S330 output and capture-lock checks")
    a = ap.parse_args()
    if os.geteuid() != 0:
        print("run with sudo", file=sys.stderr)
        return 2
    if a.audio_only:
        check_audio(a.play_test)
        return report(results, a.json)
    check_startup()
    check_audio(a.play_test)
    check_bluetooth(a.compare_bt_with, a.expect_bonds)
    check_network()
    check_config(a.allow_audible)
    check_data_privacy()
    check_clock(a.expect_rtc_battery, a.post_reboot)
    if a.post_reboot:
        check_post_reboot()
    check_display(a.display)
    check_thermal()
    return report(results, a.json)


def report(res, as_json):
    if as_json:
        print(json.dumps(res, indent=1))
    else:
        for r in res:
            print("%-4s %-50s %s" % (r["level"], r["check"], r["detail"]))
    return 1 if any(r["level"] == "FAIL" for r in res) else 0


if __name__ == "__main__":
    sys.exit(main())
