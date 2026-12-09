#!/usr/bin/env python3
"""Read-only privacy and provenance audit of a MotiBeam Raspberry Pi.

    sudo python3 -I device_audit.py [--repo DIR] [--expect-commit SHA] [--unit NAME] [--json]

--repo may also be a release directory installed by deploy/pi5/install_pilot.sh
(no .git): its files are then checked against the RELEASE manifest.
--unit is the wall's systemd unit (motibeam.service on the Pi 4,
motibeam-wall.service on the Pi 5 pilot).

Changes nothing. Never prints log, transcript or notification content:
only paths, counts, states, ports and module origins. Works on the pilot
Pi 4 and the CircleBeam Pi 5 (repo auto-detected). Run with sudo so the
microphone/camera holder scan can see every process.

Exit status: 0 = no FAIL, 1 = at least one FAIL.
"""
import argparse
import ast
import glob
import importlib.machinery
import importlib.util
import json
import os
import re
import subprocess
import sys

HOME = "/home/motibeam"
WALL_UNIT = "motibeam.service"
MARKERS = re.compile(rb"\[Voice:(HEARD|MATCH|NO_MATCH)\]")
CAPTURE_LIBS = {"vosk", "sounddevice", "pyaudio", "speech_recognition", "whisper", "alsaaudio", "cv2", "picamera2"}
results = []


def out(level, check, detail=""):
    results.append({"level": level, "check": check, "detail": detail})


def sh(cmd):
    try:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=30).stdout
    except Exception:
        return ""


def find_repo(arg):
    if arg:
        return arg
    for d in (HOME + "/MotiBeam-SpatialOS", HOME + "/motibeam-spatial-os"):
        if os.path.exists(os.path.join(d, "spatial_os.py")):
            return d
    return None


# ---------------------------------------------------------------- provenance
def audit_release(repo, expect):
    """Installed release (git archive export): every file listed in RELEASE
    must match its SHA-256, and no extra .py file may exist."""
    import hashlib
    man = os.path.join(repo, "RELEASE")
    try:
        lines = open(man).read().splitlines()
    except OSError:
        out("FAIL", "wall release manifest", "no .git and no RELEASE in %s" % repo)
        return
    commit = lines[0].split()[-1] if lines else "?"
    out("INFO", "wall release", "%s commit=%s" % (repo, commit))
    if expect and not commit.startswith(expect[:7]):
        out("FAIL", "wall commit", "expected %s, found %s" % (expect[:7], commit))
    listed, bad = set(), []
    for l in lines[1:]:
        if not l.strip():
            continue
        digest, rel = l.split(None, 1)
        listed.add(rel)
        try:
            with open(os.path.join(repo, rel), "rb") as f:
                if hashlib.sha256(f.read()).hexdigest() != digest:
                    bad.append(rel)
        except OSError:
            bad.append(rel)
    extra = []
    for root, _dirs, files in os.walk(repo):
        for fn in files:
            rel = os.path.relpath(os.path.join(root, fn), repo)
            if fn.endswith(".py") and rel not in listed:
                extra.append(rel)
    if bad:
        out("FAIL", "release files changed or missing", ", ".join(sorted(bad)[:10]))
    if extra:
        out("FAIL", "code not in the release", ", ".join(sorted(extra)[:10]))
    if not (bad or extra):
        out("PASS", "wall release matches its manifest", "%d files" % len(listed))


def audit_repo(repo, expect):
    if not os.path.isdir(os.path.join(repo, ".git")):
        return audit_release(repo, expect)
    head = sh("git -C %s rev-parse --short HEAD" % repo).strip()
    branch = sh("git -C %s branch --show-current" % repo).strip()
    out("INFO", "wall repo", "%s branch=%s head=%s" % (repo, branch, head))
    if expect and not head.startswith(expect[:7]):
        out("FAIL", "wall commit", "expected %s, found %s" % (expect[:7], head))
    status = sh("git -C %s status --porcelain" % repo).splitlines()
    mod_py = [l[3:] for l in status if l[:2].strip() in ("M", "MM", "AM") and l.endswith(".py")]
    untracked_py = [l[3:] for l in status if l.startswith("??") and l.endswith(".py")]
    if mod_py:
        out("FAIL", "uncommitted changes to tracked code", ", ".join(mod_py))
    if untracked_py:
        out("FAIL", "untracked code in repo", ", ".join(untracked_py))
    if not (mod_py or untracked_py):
        out("PASS", "wall repo code matches its commit")


def service_env(unit):
    env = sh("systemctl show -p Environment --value %s" % unit).split()
    return dict(e.split("=", 1) for e in env if "=" in e)


def imports_of(path):
    try:
        tree = ast.parse(open(path).read())
    except Exception:
        return set()
    names = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            names |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module and n.level == 0:
            names.add(n.module.split(".")[0])
        elif (isinstance(n, ast.Call) and getattr(n.func, "id", "") == "_load_repo_module"
              and n.args and isinstance(n.args[0], ast.Constant)):
            names.add("@" + n.args[0].value)          # loaded by path from the repo
    return names


def audit_modules(repo):
    """Resolve every import of spatial_os.py with the sys.path the wall gets."""
    src = open(os.path.join(repo, "spatial_os.py")).read()
    home_on_path = "sys.path.insert(0, '/home/motibeam')" in src
    env = service_env(WALL_UNIT)
    nousersite = env.get("PYTHONNOUSERSITE") == "1"
    probe = ("import sys,json; print(json.dumps(sys.path))")
    flags = ["-s"] if nousersite else []
    path = json.loads(subprocess.run(["sudo", "-u", "motibeam", sys.executable] + flags + ["-c", probe],
                                     capture_output=True, text=True, cwd=repo).stdout or "[]")
    path = [repo] + [p for p in path if p and p != os.getcwd()]
    if home_on_path:
        path.insert(0, HOME)
        out("FAIL", "home directory on the wall's import path", "spatial_os.py inserts /home/motibeam")
    else:
        out("PASS", "home directory not on the wall's import path")
    if not nousersite:
        out("WARN", "user site-packages importable by the wall",
            "%s/.local/lib/python3*/site-packages (set PYTHONNOUSERSITE=1)" % HOME)
    seen, todo = {}, [os.path.join(repo, "spatial_os.py")]
    while todo:
        for m in sorted(imports_of(todo.pop())):
            if m in seen or m.lstrip("@") in sys.builtin_module_names:
                continue
            if m.startswith("@"):
                origin = os.path.join(repo, m[1:] + ".py")
                origin = origin if os.path.exists(origin) else None
            else:
                spec = importlib.machinery.PathFinder.find_spec(m, path)
                origin = spec.origin if spec else None
            seen[m] = origin
            if origin and origin.startswith(repo + "/") and origin.endswith(".py"):
                todo.append(origin)
    stray = {m: o for m, o in seen.items() if o and o.startswith(HOME) and not o.startswith(repo + "/")
             and "/.local/" not in o}
    usersite = {m: o for m, o in seen.items() if o and "/.local/" in o}
    for m, o in sorted(stray.items()):
        out("FAIL", "module loaded from outside the repo", "%s -> %s" % (m.lstrip("@"), o))
    for m, o in sorted(usersite.items()):
        out("WARN", "module from user site-packages (not version-controlled)", "%s -> %s" % (m, o))
    local = sorted("%s (%s)" % (m.lstrip("@"), "by path" if m.startswith("@") else "import")
                   for m, o in seen.items() if o and o.startswith(repo + "/"))
    out("INFO", "repo modules reachable from spatial_os.py", ", ".join(local))
    if not stray:
        out("PASS", "no module resolves to a stray copy in the home directory")
    caps = sorted(m.lstrip("@") for m in seen if m.lstrip("@") in CAPTURE_LIBS)
    if caps:
        out("INFO", "capture-capable libraries referenced (only loaded if enabled)", ", ".join(caps))
    strays = sorted(glob.glob(HOME + "/*.py"))
    if strays:
        out("WARN", "loose .py files in home (not loaded unless on path)", ", ".join(os.path.basename(s) for s in strays))


# ---------------------------------------------------------------- sensors / network
def holders(pattern):
    found = []
    for p in glob.glob("/proc/[0-9]*"):
        try:
            for fd in os.listdir(p + "/fd"):
                t = os.readlink("%s/fd/%s" % (p, fd))
                if re.search(pattern, t):
                    found.append("%s:%s" % (p[6:], open(p + "/comm").read().strip()))
                    break
        except Exception:
            continue
    return found


def audit_sensors():
    if os.geteuid() != 0:
        out("WARN", "not run as root", "holder scans only see this user's processes")
    caps = sorted(os.path.basename(p) for p in glob.glob("/dev/snd/pcmC*D*c"))
    out("INFO", "audio capture devices present", ", ".join(caps) or "none")
    h = holders(r"/dev/snd/pcmC\d+D\d+c")
    out("FAIL" if h else "PASS", "microphone capture open", ", ".join(h) or "no process holds a capture device")
    # Pi 4: the voice microphone rule. Pi 5 pilot: the S330 capture-node rule
    # (deploy/pi5/udev/), which pilot_verify.py proves effective.
    rules = [r for r in ("/etc/udev/rules.d/90-motibeam-no-voice-mic.rules",
                         "/etc/udev/rules.d/72-motibeam-s330-no-capture.rules") if os.path.exists(r)]
    out("PASS" if rules else "WARN", "udev microphone block", ", ".join(rules) or "absent")
    h = holders(r"/dev/(video\d+|media\d+)")
    out("FAIL" if h else "PASS", "camera/video device open", ", ".join(h) or "none")
    cam = sh("vcgencmd get_camera 2>/dev/null").strip() or sh("rpicam-hello --list-cameras 2>&1 | head -2").strip()
    out("INFO", "camera hardware", cam or "unknown")


def audit_network():
    lines = sh("ss -tulnpH").splitlines()
    for l in lines:
        f = l.split()
        if len(f) < 5:
            continue
        local = f[4]
        proc = re.search(r'\("([^"]+)"', l)
        name = proc.group(1) if proc else "?"
        loopback = local.startswith(("127.", "[::1]"))
        if not loopback:
            lvl = "WARN" if name in ("python3", "wayvnc", "rpcbind", "x11vnc", "vncserver") or local.endswith(":5555") else "INFO"
            out(lvl, "listening on network", "%s %s (%s)" % (f[0], local, name))
    try:
        cfg = json.load(open(HOME + "/.config/motibeam/notification_beam.json"))
    except Exception:
        cfg = {}
    presence_on = cfg.get("presence_enabled") is True
    cb_listen = [l.split()[4] for l in lines if len(l.split()) > 4 and l.split()[4].endswith(":5555")]
    cb_conn = [l.split()[-1] for l in sh("ss -tnH state established").splitlines()
               if l.split() and (l.split()[-1].endswith(":5555") or l.split()[-2].endswith(":5555"))]
    if presence_on:
        out("INFO", "CircleBeam presence enabled in config", "listen=%s conn=%s" % (cb_listen, cb_conn))
    else:
        out("FAIL" if cb_listen else "PASS", "no CircleBeam listener on port 5555", ", ".join(cb_listen) or "none")
        out("FAIL" if cb_conn else "PASS", "no CircleBeam connection (port 5555)", ", ".join(cb_conn) or "none")
    est = set()
    for l in sh("ss -tnH state established").splitlines():
        f = l.split()
        if len(f) >= 4 and not f[-2].endswith(":22") and not f[-1].startswith(("127.", "[::1]")):
            est.add(f[-1])
    out("INFO", "established TCP (excluding SSH)", ", ".join(sorted(est)) or "none")


def audit_switches(repo):
    cfgp = HOME + "/.config/motibeam/notification_beam.json"
    try:
        cfg = json.load(open(cfgp))
    except Exception:
        cfg = {}
    for key in ("voice_input_enabled", "presence_enabled", "weather_enabled"):
        v = cfg.get(key, "(absent = off)")
        out("PASS" if v is not True else "WARN", "config %s" % key, str(v))
    env = service_env(WALL_UNIT)
    want = {"MOTIBEAM_VOICE_INPUT_ENABLED": "false", "MOTIBEAM_PRESENCE_ENABLED": "false",
            "MOTIBEAM_WEATHER_ENABLED": "false", "PYTHONNOUSERSITE": "1"}
    for k, v in want.items():
        got = env.get(k, "(unset)")
        out("PASS" if got == v else "WARN", "wall service env %s" % k, got)


def audit_logfile():
    p = "/tmp/motibeam.log"
    try:
        mode = os.stat(p).st_mode & 0o777
        out("PASS" if mode & 0o077 == 0 else "FAIL", "wall log owner-only", "%s mode %o" % (p, mode))
    except FileNotFoundError:
        out("INFO", "wall log", "absent")


def audit_transcripts():
    """Counts only. Never prints matching lines."""
    targets = ["/tmp/motibeam.log", HOME + "/.bash_history"] + glob.glob(HOME + "/backups/*/*.txt") + \
        glob.glob(HOME + "/backups/*/*.log*") + glob.glob("/var/log/*.log") + glob.glob("/var/log/syslog*")
    total = 0
    for t in sorted(set(targets)):
        try:
            n = len(MARKERS.findall(open(t, "rb").read()))
        except Exception:
            continue
        if n:
            total += n
            out("WARN", "transcript marker lines in file", "%d  %s" % (n, t))
    j = subprocess.run("journalctl -o cat --no-pager 2>/dev/null", shell=True, capture_output=True).stdout
    n = len(MARKERS.findall(j))
    out("WARN" if n else "PASS", "transcript marker lines in systemd journal", str(n))
    if not total and not n:
        out("PASS", "no transcript lines found in logs, history or backups")


def audit_services():
    stock_ok = {"ancs4linux-advertising", "ancs4linux-observer", "motibeam-notification-bridge", "motibeam",
                "motibeam-wall", "wireplumber", "pipewire",
                "bluetooth", "ssh", "NetworkManager", "wpa_supplicant", "avahi-daemon", "cron", "dbus",
                "systemd-journald", "systemd-logind", "systemd-timesyncd", "systemd-udevd", "polkit",
                "lightdm", "getty@tty1", "user@1000", "accounts-daemon", "udisks2", "colord"}
    review = {"wayvnc": "remote screen access (VNC 5900)", "wayvnc-control": "VNC control",
              "rpcbind": "NFS RPC on all interfaces", "nfs-blkmap": "NFS", "cups": "printing",
              "cups-browsed": "printer discovery", "ModemManager": "modem probing"}
    running = [l.split()[0].replace(".service", "") for l in
               sh("systemctl list-units --type=service --state=running --no-legend --plain").splitlines() if l.strip()]
    for u in running:
        if u in review:
            out("WARN", "service to review", "%s: %s" % (u, review[u]))
        elif u not in stock_ok:
            out("INFO", "other running service", u)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo")
    ap.add_argument("--expect-commit")
    ap.add_argument("--unit", default="motibeam.service")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    global WALL_UNIT
    WALL_UNIT = a.unit
    out("INFO", "host", "%s %s" % (os.uname().nodename, sh("date -Is").strip()))
    repo = find_repo(a.repo)
    if repo:
        audit_repo(repo, a.expect_commit)
        audit_modules(repo)
        audit_switches(repo)
    else:
        out("INFO", "wall repo", "not found")
    audit_sensors()
    audit_network()
    audit_services()
    audit_logfile()
    audit_transcripts()
    if a.json:
        print(json.dumps(results, indent=1))
    else:
        for r in results:
            print("%-4s %-55s %s" % (r["level"], r["check"], r["detail"]))
    return 1 if any(r["level"] == "FAIL" for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
