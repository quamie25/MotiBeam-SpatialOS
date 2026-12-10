#!/bin/bash
# Read-only checks on a freshly flashed Pi 5 BEFORE install_pilot.sh.
#   bash deploy/pi5/precheck.sh            (on the Pi, or over: ssh -t ...)
# Prints OK/CHECK lines. Changes nothing, opens no microphone, prints no
# addresses, serial numbers (except the last 4 digits needed for the
# fresh-card confirmation) or credentials.
# The Bluetooth bond check needs root (/var/lib/bluetooth is root-only). If
# sudo cannot run (no terminal for the password, wrong password, not allowed)
# it prints "UNABLE TO VERIFY" instead of counting nothing as "no bonds", and
# the precheck ends INCOMPLETE with exit status 2: do not install until a
# run ends "PRECHECK COMPLETE". Exit status 1: CHECK lines to resolve.
# PRECHECK_BT_DIR: test override for /var/lib/bluetooth.
ok(){ printf 'OK     %s\n' "$*"; }
chk(){ printf 'CHECK  %s\n' "$*"; nchk=$((nchk + 1)); }
unv(){ printf 'UNABLE TO VERIFY  %s\n' "$*"; nunv=$((nunv + 1)); }
nchk=0; nunv=0
BTDIR="${PRECHECK_BT_DIR:-/var/lib/bluetooth}"
# Run a command as root: directly if root, else sudo (asks for the password
# only when there is a terminal to ask on). Returns non-zero if it could not.
as_root(){
  if [ "$(id -u)" = 0 ]; then "$@"; return; fi
  if ! sudo -n true 2>/dev/null; then
    [ -t 0 ] || return 125
    sudo -v || return 125
  fi
  sudo -n "$@"
}
m="$(tr -d '\0' < /proc/device-tree/model)"; [[ "$m" == "Raspberry Pi 5"* ]] && ok "$m" || chk "model: $m"
grep -q '^VERSION_ID="13"' /etc/os-release && ok "Debian 13 (trixie), $(uname -m)" || chk "OS: $(grep PRETTY /etc/os-release)"
[ "$(uname -m)" = aarch64 ] || chk "not 64-bit"
[ "$(id -u motibeam 2>/dev/null)" = 1000 ] && ok "user motibeam uid 1000" || chk "user motibeam missing or not uid 1000"
age=$(( ( $(date +%s) - $(stat -c %Y /etc/machine-id) ) / 86400 )); [ "$age" -le 14 ] && ok "card first booted $age day(s) ago" || chk "first boot $age days ago: is this the NEW card?"
s="$(cat /sys/block/mmcblk0/device/serial 2>/dev/null)"; [ -n "$s" ] && ok "booted from microSD, serial ends ${s: -4}, $(( $(cat /sys/block/mmcblk0/size) * 512 / 1000000000 )) GB" || chk "not booted from microSD"
for f in "$HOME/motibeam-spatial-os" "$HOME/pi5_thermal_log.csv"; do [ -e "$f" ] && chk "ORIGINAL-CARD MARKER PRESENT: $f - stop"; done
ls "$HOME"/MotiBeam-OS-backup-* >/dev/null 2>&1 && chk "ORIGINAL-CARD BACKUP FILES PRESENT - stop"
if [ ! -e "$BTDIR" ]; then
  ok "no Bluetooth bonds (no Bluetooth state directory yet)"
elif dirs="$(as_root find "$BTDIR" -mindepth 2 -maxdepth 2 -type d 2>/dev/null)"; then
  b=$(printf '%s\n' "$dirs" | grep -cE '/([0-9A-F]{2}:){5}[0-9A-F]{2}$')
  [ "$b" = 0 ] && ok "no Bluetooth bonds (checked as root)" || chk "$b Bluetooth bond(s) - not a fresh card"
else
  unv "Bluetooth bonds: could not read $BTDIR as root (sudo needs a password and a terminal: run on the Pi, or ssh -t). Do not install."
fi
[ "$(timedatectl show -p NTPSynchronized --value)" = yes ] && ok "clock network-synchronised: $(date '+%F %R %Z')" || chk "clock not synchronised yet (needs network for the first install)"
fan=$(ls /sys/class/hwmon/hwmon*/fan1_input 2>/dev/null | head -1); [ -n "$fan" ] && ok "Active Cooler connected ($(cat "$fan") rpm at $(vcgencmd measure_temp | cut -d= -f2))" || chk "no fan tachometer: Active Cooler not connected to the FAN header"
if [ -d /sys/class/rtc/rtc0 ]; then v=$(cat /sys/class/rtc/rtc0/charging_voltage 2>/dev/null); ok "RTC present (charging ${v:-0} uV; installer --rtc-battery sets 3000000)"; else chk "no RTC"; fi
grep -qx 'S330' /proc/asound/card*/id 2>/dev/null && ok "Anker S330 present (ALSA id S330)" || chk "S330 not found: plug in its USB cable"
lsusb 2>/dev/null | grep -qi 'telink\|248a:' && ok "Telink remote receiver present" || chk "remote receiver not seen in lsusb (check the dongle)"
st=$(cat /sys/class/drm/card*-HDMI-A-1/status 2>/dev/null | head -1)
[ "$st" = connected ] && ok "display connected on HDMI-A-1" || chk "no display on HDMI-A-1 (use the HDMI port next to USB-C)"
modes=$(cat /sys/class/drm/card*-HDMI-A-1/modes 2>/dev/null | head -1); [ -n "$modes" ] && ok "display preferred mode $modes"
df -h / | awk 'NR==2{print "OK     root filesystem " $2 ", " $4 " free"}'
thr=$(vcgencmd get_throttled | cut -d= -f2); [ "$thr" = 0x0 ] && ok "never throttled since boot" || chk "throttled=$thr (power supply or temperature)"
miss=""; for p in git python3-venv python3-pygame python3-requests python3-numpy python3-dbus python3-gi bluez pipewire pipewire-alsa pipewire-pulse wireplumber alsa-utils acl wlr-randr espeak-ng; do
  dpkg-query -W -f='${Status}' "$p" 2>/dev/null | grep -q "install ok installed" || miss="$miss $p"; done
[ -z "$miss" ] && ok "all packages present" || ok "packages the installer will add:$miss"
getent hosts github.com >/dev/null && ok "github.com reachable (DNS)" || chk "no DNS for github.com (network needed to clone)"
if [ "$nunv" -gt 0 ]; then echo "PRECHECK INCOMPLETE: $nunv check(s) could not be verified. Re-run with sudo available; do not install."; exit 2; fi
if [ "$nchk" -gt 0 ]; then echo "PRECHECK COMPLETE: $nchk CHECK line(s) to resolve before installing."; exit 1; fi
echo "PRECHECK COMPLETE: all checks OK."
