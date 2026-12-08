#!/bin/bash
# Pilot 01 (Pi 5): remove everything from the founder's evaluation before the
# unit goes to the participant. DRY RUN by default: prints what it would remove
# (counts and paths only, never content).
#
#   sudo ./reset_for_handover.sh            # dry run
#   sudo ./reset_for_handover.sh --apply    # only with the owner's go-ahead
#
# Removes: every Bluetooth bond (the founder's test phone), the notification
# spool, dashboard state, health snapshots, reliability/evaluation state and
# logs, the wall log, shell history. Keeps: installed code, units, rules, the
# pilot config (reset to the version-controlled default), SSH host keys.
set -euo pipefail
R="${MOTIBEAM_ROOT:-}"
HERE="$(cd "$(dirname "$0")" && pwd)"
APPLY=0; [ "${1:-}" = "--apply" ] && APPLY=1
[ -n "$R" ] || [ "$(id -u)" -eq 0 ] || { echo "run with sudo" >&2; exit 1; }
UH="$R/home/motibeam"
say(){ echo "$1"; }

bonds=$(find "$R/var/lib/bluetooth" -mindepth 2 -maxdepth 2 -type d 2>/dev/null | grep -E '/([0-9A-F]{2}:){5}[0-9A-F]{2}$' || true)
say "Bluetooth bonds: $(printf '%s' "$bonds" | grep -c . || true)"
TARGETS=("$R/tmp/motibeam_notifications" "$R/tmp/motibeam.log" "$UH/.local/state/motibeam" \
         "$UH/.bash_history" "$UH/backups" "$R/var/log/motibeam-install.log")
for t in "${TARGETS[@]}"; do
  [ -e "$t" ] && say "remove: $t ($(find "$t" -type f 2>/dev/null | wc -l | tr -d ' ') files)"
done
say "journal: motibeam units' entries are rotated with: journalctl --rotate && journalctl --vacuum-time=1s (shown, run only with --apply)"
say "config: $UH/.config/motibeam/notification_beam.json -> reset to deploy/pi5/config/notification_beam.pilot.json"
if [ "$APPLY" = 0 ]; then echo "DRY RUN: nothing changed. Re-run with --apply after owner approval."; exit 0; fi

for d in $bonds; do bluetoothctl remove "$(basename "$d")" >/dev/null 2>&1 || rm -rf "$d"; done
systemctl stop motibeam-wall.service motibeam-notification-bridge.service 2>/dev/null || true
for t in "${TARGETS[@]}"; do rm -rf "$t"; done
install -d -m700 -o motibeam -g motibeam "$UH/.local/state/motibeam"
install -m600 -o motibeam -g motibeam "$HERE/config/notification_beam.pilot.json" "$UH/.config/motibeam/notification_beam.json"
journalctl --rotate >/dev/null 2>&1 || true
journalctl --vacuum-time=1s >/dev/null 2>&1 || true
systemctl start motibeam-notification-bridge.service motibeam-wall.service
left=$(find "$R/var/lib/bluetooth" -mindepth 2 -maxdepth 2 -type d 2>/dev/null | grep -cE '/([0-9A-F]{2}:){5}[0-9A-F]{2}$' || true)
echo "done: bonds left $left"
