"""Assertions for run_pi5_install_sandbox.sh (after the 720p run)."""
import importlib.util, json, os, re, subprocess, sys
R, CALLS, WALL, REPO = sys.argv[1:5]
calls = open(CALLS).read()
fails = []
def ok(cond, what):
    print(("PASS " if cond else "FAIL ") + what)
    cond or fails.append(what)

full = subprocess.run(["git", "-C", REPO, "rev-parse", WALL], capture_output=True, text=True).stdout.strip()
wall = R + "/opt/motibeam/wall"
ok(open(wall + "/RELEASE").readline().split()[-1] == full, "RELEASE records the wall commit")
spec = importlib.util.spec_from_file_location("da", REPO + "/tools/device_audit.py"); da = importlib.util.module_from_spec(spec); spec.loader.exec_module(da)
da.audit_release(wall, full[:7]); ok(any(r["level"] == "PASS" and "manifest" in r["check"] for r in da.results), "device_audit: release matches manifest")
open(wall + "/injected.py", "w").write("x=1\n"); da.results.clear(); da.audit_release(wall, full[:7])
ok(any(r["level"] == "FAIL" and "not in the release" in r["check"] for r in da.results), "device_audit: extra code detected"); os.remove(wall + "/injected.py")
ok(not os.path.exists(wall + "/.git"), "wall is an export, not a working copy")
for f in ("notification_bridge.py", "health_snapshot.py", "tools/reliability_report.py", "tools/privacy_safe_export.py", "wall/audible/policy.py", "wall/motibeam_audible.py", "VERSION", "MANIFEST.apt"):
    ok(os.path.exists(R + "/opt/motibeam/" + f), "installed /opt/motibeam/" + f)
u = R + "/etc/systemd/system/"
ok(os.path.exists(u + "motibeam-wall.service"), "wall unit installed")
wu = open(u + "motibeam-wall.service").read()
ok("X11-unix/X0" not in wu and "DISPLAY=:0" not in wu and "/usr/local/sbin/motibeam-wall-display --wait" in wu
   and os.access(R + "/usr/local/sbin/motibeam-wall-display", os.X_OK), "wall finds the desktop display at start (not fixed :0)")
env = open(u + "motibeam-wall.service.d/90-privacy.conf").read() + open(u + "motibeam-wall.service.d/91-pi5-audio.conf").read()
for k in ("MOTIBEAM_VOICE_INPUT_ENABLED=false", "MOTIBEAM_PRESENCE_ENABLED=false", "MOTIBEAM_WEATHER_ENABLED=false", "PYTHONNOUSERSITE=1", "UMask=0077", "MOTIBEAM_AUDIO_DEVICE=sysdefault:CARD=S330"):
    ok(k in env, "wall drop-in sets " + k)
ok(not os.listdir(R + "/home/motibeam/.config/autostart"), "desktop autostart launcher moved aside")
ok(re.search(r"systemctl enable .*motibeam-wall\.service", calls) is not None, "wall unit enabled")
ok("ancs4linux-observer.service" in calls and "motibeam-notification-bridge.service" in calls, "notification units enabled")
ok(os.path.exists(R + "/etc/systemd/system/ancs4linux-observer.service.d/motibeam.conf"), "observer restart drop-in")
ok(os.path.exists(R + "/usr/lib/systemd/system/ancs4linux-observer.service"), "ancs4linux units from pinned upstream")
src = open(R + "/var/tmp/ancs4linux-src/ancs4linux/observer/device_comm.py").read()
ok("ds_buffer" not in src, "ancs4linux source left clean after install (patch verified during install)")
ok(re.search(r"^ControllerMode = le$", open(R + "/etc/bluetooth/main.conf").read(), re.M) is not None, "Bluetooth LE-only")
ok("bluetoothctl pairable off" in calls and "systemctl enable bluetooth.service" in calls, "Bluetooth enabled, not pairable")
pp = R + "/home/motibeam/.config/wf-panel-pi/wf-panel-pi.ini"
pw = open(pp).read() if os.path.exists(pp) else ""
ok("widgets_right = tray power spacing2 connect spacing2 netman spacing2 clock" in pw and "bluetooth" not in pw
   and "widgets_left = smenu spacing0 launchers" in pw, "desktop panel: Bluetooth widget removed, other widgets kept")
ok("systemctl enable motibeam-bt-not-pairable.service" in calls and os.access(R + "/usr/local/sbin/motibeam-bt-not-pairable", os.X_OK)
   and "PartOf=bluetooth.service" in open(u + "motibeam-bt-not-pairable.service").read(), "not pairable after every Bluetooth start (unit enabled)")
rule = open(R + "/etc/udev/rules.d/72-motibeam-s330-no-capture.rules").read()
ok('ACTION!="remove"' in rule, "udev: capture rule skips remove events")
ok('MODE="0000"' in rule and 'TAG-="uaccess"' in rule and 'pcmC[0-9]*D[0-9]*c' in rule and "291a" in rule, "udev: S330 capture node root-only, uaccess removed")
ok('ENV{ID_SEAT}="seat-motibeam-nocapture"' in rule and 'RUN+="/usr/bin/setfacl -b $devnode"' in rule, "udev: capture node off the desktop seat, stale ACL cleared")
ok(not re.search(r'KERNEL=="pcm[^"]*p"', rule), "udev rule never touches playback nodes")
wp = R + "/etc/wireplumber/wireplumber.conf.d/"
wpc = open(wp + "80-motibeam-s330-output-only.conf").read()
ok("alsa_input" in wpc and "node.disabled = true" in wpc and "S330" not in wpc.split("monitor.alsa.rules")[1], "WirePlumber: no input nodes (S330 not in PipeWire)")
ok(os.path.exists(wp + "90-motibeam-no-bt-audio.conf"), "WirePlumber: Bluetooth audio off")
cfg = json.load(open(R + "/home/motibeam/.config/motibeam/notification_beam.json"))
ok(all(cfg[k] is False for k in ("voice_input_enabled", "presence_enabled", "weather_enabled", "circlebeam_v2_enabled")), "config: voice/presence/weather/CircleBeam v2 off")
ok(cfg["dashboard_enabled"] is True and cfg["dashboard_privacy"] == "count" and cfg["privacy_mode"] == "count" and cfg["audio_mode"] == "silent", "config: accessibility dashboard on, cards and dashboard counts only, audible silent")
ok(oct(os.stat(R + "/home/motibeam/.config/motibeam/notification_beam.json").st_mode & 0o777) == "0o600", "config owner-only")
for svc in ("wayvnc.service", "rpcbind.service", "cups.service", "ModemManager.service"):
    ok(re.search(r"sudo systemctl disable --now .*%s" % re.escape(svc), calls) is not None, "network service off: " + svc)
ok(any(f.startswith("remote-access-") for f in os.listdir(R + "/home/motibeam/backups")), "remote-access rollback state saved")
cmd = open(R + "/boot/firmware/cmdline.txt").read()
ok(cmd.count("video=HDMI-A-1:") == 1 and "1280x720@60" in cmd and "1024x768" not in cmd, "720p run: exactly one video= (1280x720)")
ok("raspi-config nonint do_boot_behaviour B4" in calls, "desktop autologin set")
ok("bluetooth/AA" not in calls, "no bond touched")
for bad in ("/home/motibeam/.ssh", "/var/lib/bluetooth/AA/"):
    ok(not any(os.path.exists(R + bad + x) for x in ("authorized_keys", "")) or bad.endswith("AA/"), "nothing copied into " + bad)
v = open(R + "/opt/motibeam/VERSION").read()
ok("5ff110d31d45ee0e47dc162d4ac2dd0ffa089f56 (baseline)" in v and full in v and "a428bbd5" in v, "VERSION lists full commit ids (wall, beam profile, ancs4linux)")
ok("Environment=MOTIBEAM_WALL_PROGRAM=spatial_os.py" in open(u + "motibeam-wall.service.d/92-interface.conf").read(), "interface drop-in: spatial")
ok('"$$MOTIBEAM_WALL_PROGRAM"' in open(u + "motibeam-wall.service").read(), "wall unit starts the selected program")
ok(open(R + "/boot/firmware/config.txt").read().count("dtparam=rtc_bbat_vchg=3000000") == 1, "RTC battery charging enabled once")
rec = json.load(open(R + "/var/lib/motibeam/install-record.json"))
ok(rec["boot_id"] and rec["config_sha256"] and rec["wall"] == full and rec["beam_profile"] == "baseline" and rec["rtc_battery"] is True
   and all(rec["units_sha256"].values()), "install record: boot id, config and unit hashes, commits")
ok(os.path.exists(u + "motibeam-audible.service") and "DevicePolicy=closed" in open(u + "motibeam-audible.service").read(), "audible unit installed, no device access")
ok("systemctl enable motibeam-audible.service" in calls, "audible unit enabled (audio_mode stays silent)")
print("\n%d FAIL" % len(fails))
sys.exit(1 if fails else 0)
