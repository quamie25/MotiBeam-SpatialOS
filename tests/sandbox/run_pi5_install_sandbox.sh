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
mkdir -p "$R"/{proc/device-tree,etc/bluetooth,boot/firmware,home/motibeam/.config/autostart,var/lib/bluetooth/AA,usr/local/bin} "$S"
printf 'Raspberry Pi 5 Model B Rev 1.1\0' > "$R/proc/device-tree/model"
printf 'PRETTY_NAME="Debian GNU/Linux 13 (trixie)"\nVERSION_ID="13"\n' > "$R/etc/os-release"
printf '[General]\n#ControllerMode = dual\n' > "$R/etc/bluetooth/main.conf"
echo 'console=serial0,115200 root=PARTUUID=x rootwait video=HDMI-A-1:1024x768@60 quiet' > "$R/boot/firmware/cmdline.txt"
echo '[Desktop Entry]' > "$R/home/motibeam/.config/autostart/motibeam.desktop"   # a leftover launcher to be moved aside

for c in apt-get apt-mark systemctl udevadm groupadd usermod raspi-config bluetoothctl chown sleep journalctl; do
  printf '#!/bin/bash\necho "%s $*" >> "$CALLS"\n' "$c" > "$S/$c"
done
printf '#!/bin/bash\necho "ss $*" >> "$CALLS"\necho "tcp LISTEN 0 128 0.0.0.0:22 0.0.0.0:*"\n' > "$S/ss"
cat > "$S/dpkg-query" <<'X'
#!/bin/bash
echo "dpkg-query $*" >> "$CALLS"; p="${@: -1}"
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

run(){ PATH="$S:$PATH" MOTIBEAM_ROOT="$R" REPO_URL="$REPO" MOTIBEAM_PIP="echo pip" bash "$REPO/deploy/pi5/install_pilot.sh" "$@"; }

echo "== refusal: existing Bluetooth bond"
mkdir -p "$R/var/lib/bluetooth/AA/11:22:33:44:55:66"
if run --wall-commit "$WALL" >/dev/null 2>&1; then echo "FAIL: installed despite a bond"; exit 1; else echo "PASS refused"; fi
rm -rf "$R/var/lib/bluetooth/AA/11:22:33:44:55:66"
echo "== refusal: original card marker"
touch "$R/home/motibeam/pi5_thermal_log.csv"
if run --wall-commit "$WALL" >/dev/null 2>&1; then echo "FAIL: installed on the original card"; exit 1; else echo "PASS refused"; fi
rm "$R/home/motibeam/pi5_thermal_log.csv"
echo "== refusal: not a Pi 5"
printf 'Raspberry Pi 4 Model B Rev 1.5\0' > "$R/proc/device-tree/model"
if run --wall-commit "$WALL" >/dev/null 2>&1; then echo "FAIL: installed on a Pi 4"; exit 1; else echo "PASS refused"; fi
printf 'Raspberry Pi 5 Model B Rev 1.1\0' > "$R/proc/device-tree/model"

echo "== install (native display, with audible)"
run --wall-commit "$WALL" --with-audible > "$T/install.out" 2>&1 || { tail -30 "$T/install.out"; exit 1; }
tail -3 "$T/install.out"
echo "== second run (idempotent)"
run --wall-commit "$WALL" > "$T/install2.out" 2>&1 || { tail -30 "$T/install2.out"; exit 1; }
echo "== 720p run"
run --wall-commit "$WALL" --display 720p > "$T/install3.out" 2>&1 || { tail -30 "$T/install3.out"; exit 1; }
python3 "$HERE/check_pi5_sandbox.py" "$R" "$CALLS" "$WALL" "$REPO"
echo "sandbox: $T"
