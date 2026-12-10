#!/bin/bash
# Sandbox rehearsal of deploy/pi5/install_pilot.sh on a Mac or Linux host.
# Builds a fake Pi 5 root, puts stub system commands first on PATH (every call
# is logged), runs the real installer with MOTIBEAM_ROOT, then checks the
# result. Network: clones this repository from the local checkout and the real
# upstream ancs4linux (read-only) so the MotiBeam patch is applied for real.
#   bash tests/sandbox/run_pi5_install_sandbox.sh [WALL_COMMIT]
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$HERE/../.." && pwd)"
WALL="${1:-$(git -C "$REPO" rev-parse HEAD)}"
T="$(mktemp -d)"; R="$T/root"; S="$T/stubs"; export CALLS="$T/calls.log"
mkdir -p "$R"/{proc/device-tree,proc/sys/kernel/random,etc/bluetooth,boot/firmware,home/motibeam/.config/autostart,var/lib/bluetooth/AA,usr/local/bin,sys/block/mmcblk0/device} "$S"
echo 0x5a3c91f2 > "$R/sys/block/mmcblk0/device/serial"; echo 250069680 > "$R/sys/block/mmcblk0/size"
echo 11111111-2222-3333-4444-555555555555 > "$R/proc/sys/kernel/random/boot_id"
echo 0123456789abcdef0123456789abcdef > "$R/etc/machine-id"          # first boot: now
printf '[all]\ndtoverlay=vc4-kms-v3d\n' > "$R/boot/firmware/config.txt"
TOKEN=FRESH-91f2
printf 'Raspberry Pi 5 Model B Rev 1.1\0' > "$R/proc/device-tree/model"
printf 'PRETTY_NAME="Debian GNU/Linux 13 (trixie)"\nVERSION_ID="13"\n' > "$R/etc/os-release"
printf '[General]\n#ControllerMode = dual\n' > "$R/etc/bluetooth/main.conf"
mkdir -p "$R/etc/xdg/wf-panel-pi"
printf '[panel]\nwidgets_left=smenu spacing0 launchers\nwidgets_right=tray power spacing2 connect spacing2 bluetooth spacing2 netman spacing2 clock\n' > "$R/etc/xdg/wf-panel-pi/wf-panel-pi.ini"
echo 'console=serial0,115200 root=PARTUUID=x rootwait video=HDMI-A-1:1024x768@60 quiet' > "$R/boot/firmware/cmdline.txt"
echo '[Desktop Entry]' > "$R/home/motibeam/.config/autostart/motibeam.desktop"   # a leftover launcher to be moved aside

for c in apt-get apt-mark systemctl udevadm groupadd usermod raspi-config bluetoothctl chown sleep journalctl; do
  printf '#!/bin/bash\necho "%s $*" >> "$CALLS"\n' "$c" > "$S/$c"
done
printf '#!/bin/bash\necho "ss $*" >> "$CALLS"\necho "tcp LISTEN 0 128 0.0.0.0:22 0.0.0.0:*"\n' > "$S/ss"
cat > "$S/dpkg-query" <<'X'
#!/bin/bash
echo "dpkg-query $*" >> "$CALLS"; p="${@: -1}"
# Like dpkg: once `apt-mark hold` has run, held packages report "hold ok installed".
case "$*" in *Status*) if grep -q "^apt-mark hold .*\b$p\b" "$CALLS" 2>/dev/null; then printf 'hold ok installed'; else printf 'install ok installed'; fi; exit 0;; esac
. "$PINS"; for x in $APT_PINS; do [ "${x%%=*}" = "$p" ] && { printf '%s' "${x#*=}"; exit 0; }; done; printf 'other'
X
cat > "$S/id" <<'X'
#!/bin/bash
[ "${1:-}" = "-u" ] && [ "${2:-}" = motibeam ] && { echo 1000; exit 0; }
exec /usr/bin/id "$@"
X
cat > "$S/runuser" <<'X'
#!/bin/bash
echo "runuser $*" >> "$CALLS"; while [ "$1" != "--" ]; do shift; done; shift; exec "$@"
X
cat > "$S/sudo" <<'X'
#!/bin/bash
echo "sudo $*" >> "$CALLS"; exec "$@"
X
cat > "$S/install" <<'X'
#!/usr/bin/env python3
import os, shutil, sys
a = sys.argv[1:]; mode = None; mkdir = False; parents = False; files = []
i = 0
while i < len(a):
    if a[i] == "-m": mode = int(a[i + 1], 8); i += 2; continue
    if a[i].startswith("-m") and len(a[i]) > 2: mode = int(a[i][2:], 8); i += 1; continue
    if a[i] in ("-o", "-g"): i += 2; continue
    if a[i] == "-D": parents = True
    elif a[i] == "-d": mkdir = True
    else: files.append(a[i])
    i += 1
if mkdir:
    for d in files:
        os.makedirs(d, exist_ok=True); mode and os.chmod(d, mode)
    sys.exit(0)
src, dst = files
if parents: os.makedirs(os.path.dirname(dst), exist_ok=True)
shutil.copyfile(src, dst); mode and os.chmod(dst, mode)
X
chmod +x "$S"/*
export PINS="$REPO/deploy/pi5/pins.env"

run(){ PATH="$S:$PATH" MOTIBEAM_ROOT="$R" REPO_URL="$REPO" MOTIBEAM_PIP="echo pip" bash "$REPO/deploy/pi5/install_pilot.sh" "$@" </dev/null; }
refuse(){ local what="$1"; shift; if run "$@" >"$T/refuse.out" 2>&1; then echo "FAIL: installed despite $what"; exit 1; \
  else echo "PASS refused: $what ($(grep -m1 -E 'REFUSED|required|must' "$T/refuse.out" | cut -c1-90))"; fi; }
OK=(--wall-commit "$WALL" --beam baseline --confirm-fresh-card "$TOKEN")

echo "== refusals"
mkdir -p "$R/var/lib/bluetooth/AA/11:22:33:44:55:66"
refuse "an existing Bluetooth bond" "${OK[@]}"
rm -rf "$R/var/lib/bluetooth/AA/11:22:33:44:55:66"
touch "$R/home/motibeam/pi5_thermal_log.csv"
refuse "an original-card marker" "${OK[@]}"
rm "$R/home/motibeam/pi5_thermal_log.csv"
printf 'Raspberry Pi 4 Model B Rev 1.5\0' > "$R/proc/device-tree/model"
refuse "a Pi 4" "${OK[@]}"
printf 'Raspberry Pi 5 Model B Rev 1.1\0' > "$R/proc/device-tree/model"
touch -t 202604010000 "$R/etc/machine-id"
refuse "a card first booted in April (no marker files)" "${OK[@]}"
touch "$R/etc/machine-id"
refuse "no fresh-card confirmation" --wall-commit "$WALL" --beam baseline
refuse "a wrong fresh-card confirmation" --wall-commit "$WALL" --beam baseline --confirm-fresh-card FRESH-0000
mkdir -p "$R/home/motibeam/old-project"
refuse "a used home directory" "${OK[@]}"
rmdir "$R/home/motibeam/old-project"
touch "$R/home/motibeam/.xsession-errors.1"
refuse "an unlisted desktop log (.xsession-errors.1)" "${OK[@]}"
rm "$R/home/motibeam/.xsession-errors.1"
# The two desktop session logs a fresh Pi OS desktop writes at first login stay
# in place for the install below, which must accept them.
touch "$R/home/motibeam/.xsession-errors" "$R/home/motibeam/.xsession-errors.old"
refuse "no --beam choice" --wall-commit "$WALL" --confirm-fresh-card "$TOKEN"
refuse "a branch name instead of a commit id" --wall-commit pilot01/pi5-install --beam baseline --confirm-fresh-card "$TOKEN"
refuse "a commit other than the checkout's HEAD" --wall-commit "$(git -C "$REPO" rev-parse HEAD~1)" --beam baseline --confirm-fresh-card "$TOKEN"

if bash "$REPO/deploy/pi5/install_pilot.sh" "${OK[@]}" --no-verify >"$T/refuse.out" 2>&1; then echo "FAIL: --no-verify accepted outside the sandbox"; exit 1
else echo "PASS refused: --no-verify outside the sandbox ($(head -1 "$T/refuse.out" | cut -c1-80))"; fi
refuse "--with-speech without --with-audible" "${OK[@]}" --with-speech

echo "== install (RC3 residential: residential build, accessibility interface, audible + speech)"
run --wall-commit "$WALL" --beam residential --interface accessibility --with-audible --with-speech --confirm-fresh-card "$TOKEN" > "$T/install.out" 2>&1 || { tail -30 "$T/install.out"; exit 1; }
grep -q "espeak-ng" "$CALLS" && echo "PASS espeak-ng requested from apt (approved for bench)"
grep -q "running the installer exported from reviewed commit $WALL" "$T/install.out" && echo "PASS ran from the reviewed-commit archive"
grep -q "^==> 2 packages" "$T/install.out" && [ -e "$R/home/motibeam/.xsession-errors.old" ] && echo "PASS fresh card with .xsession-errors and .xsession-errors.old accepted"
tail -2 "$T/install.out"
echo "== second run (residential build; idempotent)"
run --wall-commit "$WALL" --beam residential --confirm-fresh-card "$TOKEN" > "$T/install2.out" 2>&1 || { tail -30 "$T/install2.out"; exit 1; }
grep -q "887a3b4fa09f7f713585d62b3a096b05cade6ffb (residential)" "$R/opt/motibeam/VERSION" && echo "PASS residential build recorded"
grep -q 'COUNT_LABELS' "$R/opt/motibeam/notification_bridge.py" && echo "PASS residential bridge installed"
echo "== accessibility interface run (residential build)"
run --wall-commit "$WALL" --beam residential --confirm-fresh-card "$TOKEN" --interface accessibility > "$T/install4.out" 2>&1 || { tail -30 "$T/install4.out"; exit 1; }
grep -q "MOTIBEAM_WALL_PROGRAM=wall_accessibility.py" "$R/etc/systemd/system/motibeam-wall.service.d/92-interface.conf" && echo "PASS accessibility interface selected"
[ -f "$R/opt/motibeam/wall/wall_accessibility.py" ] && [ -f "$R/opt/motibeam/wall/ui/modes.py" ] && echo "PASS accessibility program and ui package installed"
echo "== 720p run with RTC battery (baseline build)"
run "${OK[@]}" --display 720p --rtc-battery > "$T/install3.out" 2>&1 || { tail -30 "$T/install3.out"; exit 1; }
python3 "$HERE/check_pi5_sandbox.py" "$R" "$CALLS" "$WALL" "$REPO"
echo "sandbox: $T"
