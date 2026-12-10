#!/bin/bash
# MotiBeam Pilot 01 installer for a Raspberry Pi 5 on a FRESH microSD card.
#
#   sudo ./install_pilot.sh --wall-commit <FULL_SHA> --beam baseline|residential
#        [--interface spatial|accessibility] [--display native|720p] [--rtc-battery]
#        [--with-audible] [--confirm-fresh-card FRESH-xxxx] [--no-verify]
#
# Reviewed revisions only: run from a CLEAN checkout whose HEAD is exactly
# --wall-commit. The installer then re-runs itself from `git archive` of that
# commit, so the installer, pins, templates, units and rules all come from the
# reviewed commit, and the installed code comes from the pinned commits
# (deploy/pi5/pins.env), never from a working tree.
#
# Fresh card: the installer needs POSITIVE evidence, not just missing markers:
# the machine identity must be recent (first boot within --card-age-days, default
# 14) and the operator must type the confirmation shown (card serial digits).
#
# What it does (each step is idempotent):
#   1 preflight   refuses the original card, an existing Bluetooth bond, non-Pi 5,
#                 non-Debian 13, or a motibeam user that is not uid 1000
#   2 packages    apt packages; holds bluez/pipewire/wireplumber; records versions
#   3 code        wall -> /opt/motibeam/wall (root-owned, RELEASE manifest);
#                 bridge + health snapshot + eval tools -> /opt/motibeam
#   4 ancs4linux  pinned upstream commit + MotiBeam patch, exact dependency pins
#   5 bluetooth   LE-only controller, service enabled, not pairable/discoverable;
#                 pairing switched off again after every bluetoothd start
#   6 audio       S330: capture node root-only with no desktop ACL (udev); output
#                 through ALSA by name (sysdefault:CARD=S330), not PipeWire, which
#                 ignores a card whose capture node is locked; WirePlumber creates
#                 no input nodes; Bluetooth audio profiles off
#   7 wall        ONE systemd unit (motibeam-wall.service) + privacy drop-ins;
#                 any desktop autostart launcher is moved aside
#   8 config      accessibility config (only if none exists), owner-only
#   9 network     VNC, Pi Connect, rpcbind/NFS, CUPS, ModemManager off (reversible,
#                 state saved by remote_access.sh); legacy CircleBeam off by config
#  10 display     native (EDID-preferred, 1080p on the SGD SX8) or forced 720p
#  11 start + verify (tools/pilot_verify.py and tools/device_audit.py)
#
# Never copies Bluetooth bonds, SSH keys, credentials, notification history or
# any data from another unit. Never opens a microphone.
#
# Sandbox testing: MOTIBEAM_ROOT=<dir> prefixes every path and skips the root
# check; commands are taken from PATH (stubs). MOTIBEAM_PIP overrides pip.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
# shellcheck source=pins.env
. "$HERE/pins.env"
R="${MOTIBEAM_ROOT:-}"
U=motibeam
UHOME=/home/$U
DISPLAY_MODE=native
WITH_AUDIBLE=0
VERIFY=1
BEAM_PROFILE=""
INTERFACE=spatial
RTC_BATTERY=0
WITH_SPEECH=0
FRESH_TOKEN=""
CARD_AGE_DAYS=14
ORIG_ARGS=("$@")
WALL="${WALL_COMMIT:-}"
[ "$WALL" = "__SET_AT_RELEASE__" ] && WALL=""

while [ $# -gt 0 ]; do
  case "$1" in
    --wall-commit) WALL="$2"; shift 2 ;;
    --display) DISPLAY_MODE="$2"; shift 2 ;;
    --with-audible) WITH_AUDIBLE=1; shift ;;
    --no-verify) VERIFY=0; shift ;;
    --with-speech) WITH_SPEECH=1; shift ;;
    --beam) BEAM_PROFILE="$2"; shift 2 ;;
    --interface) INTERFACE="$2"; shift 2 ;;
    --rtc-battery) RTC_BATTERY=1; shift ;;
    --confirm-fresh-card) FRESH_TOKEN="$2"; shift 2 ;;
    --card-age-days) CARD_AGE_DAYS="$2"; shift 2 ;;
    *) echo "unknown option $1" >&2; exit 2 ;;
  esac
done
case "$DISPLAY_MODE" in native|720p) ;; *) echo "--display native|720p" >&2; exit 2 ;; esac
[ -n "$WALL" ] || { echo "--wall-commit <FULL_SHA> is required" >&2; exit 2; }
# Verification is mandatory on real hardware: --no-verify exists only for the
# sandbox rehearsal (MOTIBEAM_ROOT set), where there is no system to verify.
if [ "$VERIFY" = 0 ] && [ -z "${MOTIBEAM_ROOT:-}" ]; then
  echo "REFUSED: --no-verify is only allowed in the sandbox; installation always ends with pilot_verify" >&2; exit 1
fi
[ "$WITH_SPEECH" = 1 ] && [ "$WITH_AUDIBLE" != 1 ] && { echo "--with-speech needs --with-audible" >&2; exit 2; }
[[ "$WALL" =~ ^[0-9a-f]{40}$ ]] || { echo "--wall-commit must be a full 40-character commit id (no branch names)" >&2; exit 2; }
case "$BEAM_PROFILE" in
  baseline)    BEAM_COMMIT="$BEAM_BASELINE_COMMIT" ;;
  residential) BEAM_COMMIT="$BEAM_RESIDENTIAL_COMMIT" ;;
  *) echo "--beam baseline|residential is required (see docs/PILOT01_RELEASE_MANIFEST.md)" >&2; exit 2 ;;
esac
case "$INTERFACE" in spatial) WALL_PROGRAM=spatial_os.py ;; accessibility) WALL_PROGRAM=wall_accessibility.py ;;
  *) echo "--interface spatial|accessibility" >&2; exit 2 ;; esac

# Reviewed revision: re-run from an archive of the reviewed commit.
if [ "${MOTIBEAM_FROM_ARCHIVE:-0}" != 1 ]; then
  git -C "$REPO" rev-parse --git-dir >/dev/null 2>&1 || { echo "REFUSED: run from a git checkout" >&2; exit 1; }
  head="$(git -C "$REPO" rev-parse HEAD)"
  [ "$head" = "$WALL" ] || { echo "REFUSED: checkout is at $head, not the reviewed commit $WALL (git checkout $WALL)" >&2; exit 1; }
  dirty="$(git -C "$REPO" status --porcelain --untracked-files=no)"
  [ -z "$dirty" ] || { echo "REFUSED: checkout has local modifications:" >&2; echo "$dirty" >&2; exit 1; }
  STAGE="$(mktemp -d)"
  git -C "$REPO" archive "$WALL" deploy/pi5 | tar -x -C "$STAGE"
  echo "running the installer exported from reviewed commit $WALL"
  exec env MOTIBEAM_FROM_ARCHIVE=1 MOTIBEAM_REVIEWED_REPO="$REPO" bash "$STAGE/deploy/pi5/install_pilot.sh" "${ORIG_ARGS[@]}"
fi
REPO="${MOTIBEAM_REVIEWED_REPO:?}"

LOG="$R/var/log/motibeam-install.log"
mkdir -p "$(dirname "$LOG")"
step(){ echo "==> $*" | tee -a "$LOG"; }
die(){ echo "REFUSED: $*" | tee -a "$LOG" >&2; exit 1; }
as_user(){ runuser -u "$U" -- env HOME="$R$UHOME" XDG_RUNTIME_DIR=/run/user/1000 "$@"; }
now(){ date +%Y-%m-%dT%H:%M:%S%z; }
# set_controller_le FILE / set_video FILE MODE: small, portable text edits.
set_controller_le(){ python3 - "$1" <<'PY'
import re, sys
p = sys.argv[1]; s = open(p).read()
if not re.search(r"^ControllerMode *= *le", s, re.M):
    if re.search(r"^#?ControllerMode *=", s, re.M):
        s = re.sub(r"^#?ControllerMode *=.*$", "ControllerMode = le", s, count=1, flags=re.M)
    else:
        s = s.replace("[General]\n", "[General]\nControllerMode = le\n", 1)
    open(p, "w").write(s)
PY
}
set_video(){ python3 - "$1" "$2" <<'PY'
import re, sys
p, mode = sys.argv[1], sys.argv[2]
line = open(p).read().splitlines()[0]
words = [w for w in line.split() if not w.startswith("video=HDMI-A-1:")]
if mode == "720p":
    words.append("video=HDMI-A-1:1280x720@60")
open(p, "w").write(" ".join(words) + "\n")
PY
}

# ------------------------------------------------------------------ 1 preflight
step "1 preflight"
if [ -z "$R" ]; then [ "$(id -u)" -eq 0 ] || die "run with sudo"; fi
model="$(tr -d '\0' < "$R/proc/device-tree/model" 2>/dev/null || true)"
case "$model" in "Raspberry Pi 5"*) ;; *) die "not a Raspberry Pi 5 ($model)";; esac
grep -q '^VERSION_ID="13"' "$R/etc/os-release" || die "not Debian 13 (trixie)"
[ "$(id -u "$U" 2>/dev/null || echo none)" = 1000 ] || die "user $U must exist with uid 1000"
# The original Pi 5 card must stay untouched as the physical rollback.
for marker in "$UHOME/motibeam-spatial-os" "$UHOME/pi5_thermal_log.csv" "$UHOME/MotiBeam-OS-backup-"*; do
  [ -e "$R$marker" ] && die "this looks like the ORIGINAL card ($marker). Install only on a fresh card."
done
bonds=$(find "$R/var/lib/bluetooth" -mindepth 2 -maxdepth 2 -type d 2>/dev/null \
        | grep -cE '/([0-9A-F]{2}:){5}[0-9A-F]{2}$' || true)
[ "$bonds" -eq 0 ] || die "Bluetooth bonds already exist ($bonds). Pilot units start with none."
# Positive fresh-card evidence. /etc/machine-id is generated at the first boot.
[ -e "$R/etc/machine-id" ] || die "no /etc/machine-id"
age_days=$(python3 -c 'import os,sys,time; print(int((time.time()-os.stat(sys.argv[1]).st_mtime)//86400))' "$R/etc/machine-id")
[ "$age_days" -le "$CARD_AGE_DAYS" ] || die "first boot of this card was $age_days days ago (limit $CARD_AGE_DAYS). Install only on a freshly flashed card."
SERIAL_FILE="$R/sys/block/mmcblk0/device/serial"
[ -r "$SERIAL_FILE" ] || die "boot medium is not the microSD card (no $SERIAL_FILE)"
serial="$(tr -d '\n' < "$SERIAL_FILE")"; serial="${serial#0x}"
want_token="FRESH-${serial: -4}"
size_gb=$(( $(cat "$R/sys/block/mmcblk0/size" 2>/dev/null || echo 0) * 512 / 1000000000 ))
# A re-run on a card this installer already set up (install record present) may
# find ~/backups and ~/install; a card never installed must look freshly flashed.
if [ ! -e "$R/var/lib/motibeam/install-record.json" ] && ls -1qA "$R$UHOME" 2>/dev/null | grep -vqE '^\.(bashrc|bash_logout|profile|config|cache|local|pki|ssh|sudo_as_admin_successful|Xauthority|wget-hsts|lesshst|bash_history|xsession-errors|xsession-errors\.old)$|^(Desktop|Documents|Downloads|Music|Pictures|Public|Templates|Videos|Bookshelf|install)$'; then
  die "home directory has files beyond a fresh image; refusing (see docs/PI5_PILOT_INSTALL.md section 2)"
fi
echo "    card: ${size_gb} GB microSD, serial ending ${serial: -4}, first boot $age_days day(s) ago" | tee -a "$LOG"
if [ -z "$FRESH_TOKEN" ] && [ -t 0 ]; then
  echo "    Confirm this is the NEW card (the original card must be stored, untouched)."
  printf '    Type %s to continue: ' "$want_token"; read -r FRESH_TOKEN
fi
[ "$FRESH_TOKEN" = "$want_token" ] || die "fresh-card confirmation missing or wrong (expected the token shown for this card)"
echo "    model: $model; wall commit: $WALL; beam ($BEAM_PROFILE): $BEAM_COMMIT; interface: $INTERFACE; display: $DISPLAY_MODE" | tee -a "$LOG"

# ------------------------------------------------------------------ 2 packages
step "2 packages"
PKGS="git python3-venv python3-pygame python3-requests python3-numpy python3-dbus python3-gi \
bluez pipewire pipewire-alsa pipewire-pulse wireplumber alsa-utils acl wlr-randr"
apt-get update -q
# espeak-ng: offline speech for generic announcements (owner approval 12-08, bench).
[ "$WITH_SPEECH" = 1 ] && PKGS="$PKGS espeak-ng"
DEBIAN_FRONTEND=noninteractive apt-get install -y -q $PKGS
for p in $PKGS; do dpkg-query -W -f='${Status}' "$p" 2>/dev/null | grep -qE "^(install|hold) ok installed$" \
  || die "package $p is not installed after apt-get"; done
apt-mark hold bluez pipewire wireplumber >/dev/null
mkdir -p "$R/opt/motibeam"
: > "$R/opt/motibeam/MANIFEST.apt"
for pin in $APT_PINS; do
  p="${pin%%=*}"; want="${pin#*=}"
  have="$(dpkg-query -W -f='${Version}' "$p" 2>/dev/null || echo missing)"
  echo "$p $have" >> "$R/opt/motibeam/MANIFEST.apt"
  [ "$have" = "$want" ] || echo "    NOTE version differs from the Pi 4 reference: $p $have (reference $want)" | tee -a "$LOG"
done

# ------------------------------------------------------------------ 3 code
step "3 code (wall $WALL, beam $BEAM_COMMIT)"
SRC="$R/var/tmp/motibeam-src"
if [ ! -d "$SRC/.git" ]; then git clone -q "$REPO_URL" "$SRC"; fi
git -C "$SRC" fetch -q origin '+refs/heads/*:refs/remotes/origin/*' || true
for c in "$WALL" "$BEAM_COMMIT"; do
  git -C "$SRC" cat-file -e "$c^{commit}" 2>/dev/null || die "commit $c not found in $REPO_URL"
done
WALLDIR="$R/opt/motibeam/wall"
rm -rf "$WALLDIR.new"; mkdir -p "$WALLDIR.new"
git -C "$SRC" archive "$WALL" | tar -x -C "$WALLDIR.new"
FULL="$(git -C "$SRC" rev-parse "$WALL")"
python3 - "$WALLDIR.new" "$FULL" <<'PY'
import hashlib, os, sys
root, commit = sys.argv[1], sys.argv[2]
lines = ["commit %s" % commit]
for d, _, fs in sorted(os.walk(root)):
    for f in sorted(fs):
        p = os.path.join(d, f)
        lines.append("%s %s" % (hashlib.sha256(open(p, "rb").read()).hexdigest(), os.path.relpath(p, root)))
open(os.path.join(root, "RELEASE"), "w").write("\n".join(lines) + "\n")
PY
[ -f "$WALLDIR.new/$WALL_PROGRAM" ] || die "wall commit $WALL has no $WALL_PROGRAM (--interface $INTERFACE)"
rm -rf "$WALLDIR"; mv "$WALLDIR.new" "$WALLDIR"
git -C "$SRC" cat-file -e "$EVAL_COMMIT^{commit}" 2>/dev/null || die "commit $EVAL_COMMIT not found"
for f in notification_bridge.py tools/health_snapshot.py; do
  git -C "$SRC" show "$BEAM_COMMIT:$f" > "$R/opt/motibeam/$(basename "$f")"
done
mkdir -p "$R/opt/motibeam/tools"
for f in tools/reliability_report.py tools/privacy_safe_export.py; do      # evaluation only
  git -C "$SRC" show "$EVAL_COMMIT:$f" > "$R/opt/motibeam/tools/$(basename "$f")"
done
BEAMDEP="$R/opt/motibeam/deploy-notification-beam"
rm -rf "$BEAMDEP"; mkdir -p "$BEAMDEP"
git -C "$SRC" archive "$BEAM_COMMIT" deploy/notification-beam | tar -x -C "$BEAMDEP" --strip-components=2
if [ "$WITH_AUDIBLE" = 1 ]; then
  # The audible service is part of the reviewed wall commit (branch audible/pilot-integration).
  [ -f "$WALLDIR/motibeam_audible.py" ] && [ -f "$WALLDIR/audible/feed.py" ] \
    || die "wall commit $WALL has no audible service (--with-audible needs audible/pilot-integration)"
  install -D -m644 "$HERE/systemd/motibeam-audible.service" "$R/etc/systemd/system/motibeam-audible.service"
  echo "    audible service installed (idles while audio_mode is \"silent\")" | tee -a "$LOG"
fi
BEAM_FULL="$(git -C "$SRC" rev-parse "$BEAM_COMMIT")"
AUD_FULL="none"; [ "$WITH_AUDIBLE" = 1 ] && AUD_FULL="$FULL (in the wall commit)"
EVAL_FULL="$(git -C "$SRC" rev-parse "$EVAL_COMMIT")"
cat > "$R/opt/motibeam/VERSION" <<V
wall $FULL
beam $BEAM_FULL ($BEAM_PROFILE)
ancs4linux $ANCS_COMMIT + deploy/notification-beam/ancs4linux-motibeam.patch from beam
eval-tools $EVAL_FULL
audible $AUD_FULL
interface $INTERFACE ($WALL_PROGRAM)
installed $(now)
V
chown -R root:root "$R/opt/motibeam" 2>/dev/null || true
chmod -R u=rwX,go=rX "$R/opt/motibeam"

# ------------------------------------------------------------------ 4 ancs4linux
step "4 ancs4linux $ANCS_COMMIT + MotiBeam patch"
ASRC="$R/var/tmp/ancs4linux-src"
if [ ! -d "$ASRC/.git" ]; then git clone -q "$ANCS_REPO" "$ASRC"; fi
git -C "$ASRC" fetch -q origin || true
git -C "$ASRC" checkout -q -f "$ANCS_COMMIT"
git -C "$ASRC" apply "$BEAMDEP/ancs4linux-motibeam.patch"
VENV="$R/opt/ancs4linux/venv"
[ -x "$VENV/bin/python" ] || python3 -m venv --system-site-packages "$VENV"
PIP="${MOTIBEAM_PIP:-$VENV/bin/python -m pip}"
$PIP install -q -r "$HERE/ancs4linux-requirements.txt"
$PIP install -q --no-deps "$ASRC"
# The MotiBeam patch must be in the source and in the installed package.
grep -q "ds_buffer" "$ASRC/ancs4linux/observer/device_comm.py" || die "MotiBeam patch not applied"
if [ -z "$R" ]; then
  "$VENV/bin/python" -c "import inspect,ancs4linux.observer.device_comm as m, ancs4linux.observer.device as d; src=inspect.getsource(m); assert 'ds_buffer' in src and 'ns_meta' in src and 'NotificationRemoved:  # MotiBeam' in src and 'emit_sync_state' in src and 'preexisting=True' in src and 'def cancel' in src and 'removed_uids' in src and 'REPLAY_DETAIL_CATEGORIES' in src; assert '_att_watchdog' in inspect.getsource(d); import ancs4linux.advertising.advertisement as a; sa=inspect.getsource(a); assert 'callback=_registered' in sa and 'SolicitUUIDs' in sa"
fi
git -C "$ASRC" checkout -q -- .
mkdir -p "$R/usr/local/bin"
for b in ancs4linux-observer ancs4linux-advertising ancs4linux-ctl; do ln -sfn "/opt/ancs4linux/venv/bin/$b" "$R/usr/local/bin/$b"; done
groupadd -f ancs4linux; usermod -a -G ancs4linux "$U"
install -D -m644 "$ASRC/autorun/ancs4linux-observer.service"    "$R/usr/lib/systemd/system/ancs4linux-observer.service"
install -D -m644 "$ASRC/autorun/ancs4linux-advertising.service" "$R/usr/lib/systemd/system/ancs4linux-advertising.service"
install -D -m644 "$ASRC/autorun/ancs4linux-observer.xml"        "$R/etc/dbus-1/system.d/ancs4linux-observer.conf"
install -D -m644 "$ASRC/autorun/ancs4linux-advertising.xml"     "$R/etc/dbus-1/system.d/ancs4linux-advertising.conf"
for u in ancs4linux-observer ancs4linux-advertising; do
  install -D -m644 "$BEAMDEP/systemd/ancs4linux-restart.conf" "$R/etc/systemd/system/$u.service.d/motibeam.conf"
done
install -D -m644 "$BEAMDEP/systemd/motibeam-notification-bridge.service" "$R/etc/systemd/system/motibeam-notification-bridge.service"
install -D -m644 "$BEAMDEP/systemd/motibeam-notif-health.service"        "$R/etc/systemd/system/motibeam-notif-health.service"
install -D -m644 "$BEAMDEP/systemd/motibeam-notif-health.timer"          "$R/etc/systemd/system/motibeam-notif-health.timer"
systemctl --global disable ancs4linux-desktop-integration.service 2>/dev/null || true

# ------------------------------------------------------------------ 5 bluetooth
step "5 bluetooth (LE-only, not pairable)"
set_controller_le "$R/etc/bluetooth/main.conf"
# Not pairable after every bluetoothd start (BlueZ makes it pairable each time).
install -D -m755 "$HERE/bt_not_pairable.sh" "$R/usr/local/sbin/motibeam-bt-not-pairable"
install -D -m644 "$HERE/systemd/motibeam-bt-not-pairable.service" "$R/etc/systemd/system/motibeam-bt-not-pairable.service"
systemctl daemon-reload
systemctl enable motibeam-bt-not-pairable.service
systemctl enable bluetooth.service
systemctl restart bluetooth.service
sleep 2
bluetoothctl pairable off >/dev/null || true
bluetoothctl discoverable off >/dev/null || true
# The desktop panel's Bluetooth widget registers a pairing agent when the panel
# starts, which makes the controller pairable again after the unit above has
# run (Pi 5 bench, 2026-12-09). Remove the widget from motibeam's panel only:
# the user-level panel file keeps every other widget of the system panel.
PANEL_SYS="$R/etc/xdg/wf-panel-pi/wf-panel-pi.ini"
PANEL_USR="$R$UHOME/.config/wf-panel-pi/wf-panel-pi.ini"
if [ -e "$PANEL_SYS" ]; then
  [ -s "$PANEL_USR" ] && cp -p "$PANEL_USR" "$R/var/backups/wf-panel-pi.ini.motibeam-$(date +%Y%m%d-%H%M%S)"
  install -d -m700 "$(dirname "$PANEL_USR")"
  python3 - "$PANEL_SYS" "$PANEL_USR" <<'PY'
import configparser, os, sys
sysf, usrf = sys.argv[1], sys.argv[2]
def read(p):
    c = configparser.ConfigParser(interpolation=None); c.optionxform = str
    if os.path.exists(p): c.read(p)
    return c
s, u = read(sysf), read(usrf)
if not u.has_section("panel"): u.add_section("panel")
for key in ("widgets_left", "widgets_right"):
    w = (u.get("panel", key, fallback=None) or s.get("panel", key, fallback="")).split()
    out = []
    for i, x in enumerate(w):
        if x == "bluetooth": continue
        if x.startswith("spacing") and out and out[-1].startswith("spacing"): continue
        out.append(x)
    if w: u.set("panel", key, " ".join(out))
with open(usrf, "w") as f: u.write(f)
PY
  chown -R "$U:$U" "$(dirname "$PANEL_USR")"
  pkill -u "$U" -x wf-panel-pi 2>/dev/null || true      # the desktop respawns it
  sleep 3
  bluetoothctl pairable off >/dev/null || true
  echo "    desktop panel: Bluetooth widget removed for $U" | tee -a "$LOG"
fi

# ------------------------------------------------------------------ 6 audio
step "6 audio: S330 speaker only, by name"
install -D -m644 "$HERE/udev/72-motibeam-s330-no-capture.rules" "$R/etc/udev/rules.d/72-motibeam-s330-no-capture.rules"
udevadm control --reload
udevadm trigger --subsystem-match=sound --action=change
if [ -z "$R" ]; then
  udevadm settle
  # A desktop ACL granted before the rule existed survives the change event:
  # clear it now (the rule keeps it from coming back on boot, login or replug).
  for idf in /proc/asound/card*/id; do
    [ "$(cat "$idf")" = S330 ] || continue
    c="${idf#/proc/asound/card}"; c="${c%/id}"
    for n in /dev/snd/pcmC"$c"D*c; do [ -e "$n" ] && setfacl -b "$n"; done
  done
fi
WPD="$R/etc/wireplumber/wireplumber.conf.d"
install -D -m644 "$HERE/wireplumber/80-motibeam-s330-output-only.conf" "$WPD/80-motibeam-s330-output-only.conf"
install -D -m644 "$HERE/wireplumber/90-motibeam-no-bt-audio.conf"      "$WPD/90-motibeam-no-bt-audio.conf"
as_user systemctl --user restart wireplumber 2>/dev/null || true

# ------------------------------------------------------------------ 7 wall
step "7 wall: one systemd unit"
# Finds motibeam's desktop X display at each wall start (not always :0).
install -D -m755 "$HERE/wall_display.sh" "$R/usr/local/sbin/motibeam-wall-display"
BK="$R/var/backups/motibeam-install-$(date +%Y%m%d-%H%M%S)"; mkdir -p "$BK"
for f in "$R$UHOME"/.config/autostart/*motibeam* "$R"/etc/xdg/autostart/*motibeam*; do
  [ -e "$f" ] && { mv "$f" "$BK/"; echo "    moved aside: $f" | tee -a "$LOG"; }
done
for u in motibeam.service motibeam-app.service motibeam-spatial-os.service; do
  if [ -e "$R/etc/systemd/system/$u" ] || [ -e "$R/lib/systemd/system/$u" ]; then
    systemctl disable --now "$u" 2>/dev/null || true; echo "    disabled legacy unit $u" | tee -a "$LOG"
  fi
done
install -D -m644 "$HERE/systemd/motibeam-wall.service" "$R/etc/systemd/system/motibeam-wall.service"
for d in 90-privacy.conf 91-pi5-audio.conf; do
  install -D -m644 "$HERE/systemd/motibeam-wall.service.d/$d" "$R/etc/systemd/system/motibeam-wall.service.d/$d"
done
printf '# Written by install_pilot.sh (--interface %s)\n[Service]\nEnvironment=MOTIBEAM_WALL_PROGRAM=%s\n' \
  "$INTERFACE" "$WALL_PROGRAM" > "$R/etc/systemd/system/motibeam-wall.service.d/92-interface.conf"
raspi-config nonint do_boot_behaviour B4   # desktop autologin (the wall draws on Xwayland :0)

# ------------------------------------------------------------------ 8 config
step "8 accessibility config"
CFG="$R$UHOME/.config/motibeam/notification_beam.json"
if [ ! -e "$CFG" ]; then
  install -D -m600 "$HERE/config/notification_beam.pilot.json" "$CFG"
  chown -R "$U:$U" "$R$UHOME/.config/motibeam"
else
  echo "    kept existing $CFG" | tee -a "$LOG"
fi
install -d -m700 "$R$UHOME/.local/state/motibeam"; chown "$U:$U" "$R$UHOME/.local/state/motibeam"

# ------------------------------------------------------------------ 9 network
step "9 network services (reversible)"
RA="$R/opt/motibeam/wall/deploy/pilot01/remote_access.sh"
# Runs as the motibeam user (it uses sudo and the user's systemd for Pi Connect);
# state files for rollback go to ~/backups/remote-access-*.state.
as_user bash "$RA" apply remote | tee -a "$LOG"
as_user bash "$RA" apply unused | tee -a "$LOG"

# ------------------------------------------------------------------ 10 display
step "10 display: $DISPLAY_MODE"
CMD="$R/boot/firmware/cmdline.txt"
cp -a "$CMD" "$BK/cmdline.txt"
set_video "$CMD" "$DISPLAY_MODE"
echo "    cmdline.txt backup: $BK/cmdline.txt (takes effect at the next boot)" | tee -a "$LOG"
if [ "$RTC_BATTERY" = 1 ]; then
  # Official Pi 5 RTC battery (rechargeable ML-2020 on J5): enable trickle charging.
  # Never enable this with a non-rechargeable CR2032.
  CFGTXT="$R/boot/firmware/config.txt"
  cp -a "$CFGTXT" "$BK/config.txt"
  grep -q '^dtparam=rtc_bbat_vchg=' "$CFGTXT" || printf '\n[all]\n# MotiBeam: Pi 5 RTC battery trickle charge (ML-2020 only)\ndtparam=rtc_bbat_vchg=3000000\n' >> "$CFGTXT"
  echo "    RTC battery charging enabled (config.txt backup: $BK/config.txt)" | tee -a "$LOG"
fi

# ------------------------------------------------------------------ 11 start + verify
step "11 start"
systemctl daemon-reload
systemctl reload dbus.service 2>/dev/null || true
systemctl enable motibeam-notification-bridge.service ancs4linux-observer.service ancs4linux-advertising.service \
  motibeam-notif-health.timer motibeam-wall.service
[ "$WITH_AUDIBLE" = 1 ] && { systemctl enable motibeam-audible.service; systemctl restart motibeam-audible.service; }
systemctl restart motibeam-notification-bridge.service
sleep 2
systemctl restart ancs4linux-observer.service ancs4linux-advertising.service
systemctl start motibeam-notif-health.timer
systemctl restart motibeam-wall.service
# Install record: what was installed, and the boot it was installed in, so the
# post-reboot acceptance run can prove a reboot happened and nothing drifted.
install -d -m755 "$R/var/lib/motibeam"
python3 - "$R" "$CFG" <<PY
import hashlib, json, sys, time
root, cfg = sys.argv[1], sys.argv[2]
def h(p):
    try: return hashlib.sha256(open(p, "rb").read()).hexdigest()
    except OSError: return None
try: boot = open(root + "/proc/sys/kernel/random/boot_id").read().strip()
except OSError: boot = None
rec = {"installed": time.time(), "boot_id": boot, "wall": "$FULL", "beam": "$BEAM_FULL",
       "beam_profile": "$BEAM_PROFILE", "ancs4linux": "$ANCS_COMMIT", "eval_tools": "$EVAL_FULL",
       "audible": "$AUD_FULL", "interface": "$INTERFACE", "display": "$DISPLAY_MODE",
       "rtc_battery": $RTC_BATTERY == 1, "config_sha256": h(cfg),
       "units_sha256": {u: h(root + "/etc/systemd/system/" + u) for u in (
           "motibeam-wall.service", "motibeam-wall.service.d/90-privacy.conf",
           "motibeam-wall.service.d/91-pi5-audio.conf", "motibeam-wall.service.d/92-interface.conf",
           "motibeam-notification-bridge.service", "motibeam-bt-not-pairable.service")}}
open(root + "/var/lib/motibeam/install-record.json", "w").write(json.dumps(rec, indent=1) + "\n")
PY
chmod 644 "$R/var/lib/motibeam/install-record.json"
if [ -z "$R" ]; then
  sleep 15
  step "verify"
  rc=0
  vflags="--display $DISPLAY_MODE"; [ "$RTC_BATTERY" = 1 ] && vflags="$vflags --expect-rtc-battery"
  [ "$WITH_AUDIBLE" = 1 ] && vflags="$vflags --allow-audible"
  # Before the reboot the cooler and RTC charging are checked too; the binding
  # acceptance run is the one after the reboot (--post-reboot).
  python3 -I /opt/motibeam/wall/tools/pilot_verify.py $vflags | tee -a "$LOG" || rc=$?
  python3 -I /opt/motibeam/wall/tools/device_audit.py --repo /opt/motibeam/wall --expect-commit "$FULL" \
    --unit motibeam-wall.service | tee -a "$LOG" || rc=$?
  [ "$rc" -eq 0 ] && echo "INSTALL OK - now reboot and run: sudo python3 -I /opt/motibeam/wall/tools/pilot_verify.py --post-reboot $vflags" | tee -a "$LOG" \
    || echo "INSTALL FINISHED WITH FAIL LINES (rc=$rc)" | tee -a "$LOG"
  exit "$rc"
fi
echo "SANDBOX: install steps done (no system to verify)" | tee -a "$LOG"
