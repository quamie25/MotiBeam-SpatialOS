#!/bin/bash
# Same-phone tests of the Pi 5 with the founder's iPhone: TEMPORARILY isolate
# the Pi 4's Bluetooth so the phone talks to one unit at a time. Run ON THE PI 4.
# Never unpairs, never disables anything at boot: a reboot or `restore`
# brings Bluetooth back. Only after the Pi 4's baseline and logger-only stage.
#
#   ./pi4_bt_isolation.sh isolate     stop ANCS services and bluetoothd (bond kept)
#   ./pi4_bt_isolation.sh restore     start them again
#   ./pi4_bt_isolation.sh status
# Each action is appended to ~/.local/state/motibeam/baseline_interruptions.jsonl
# (same format as the 12-08 entry). Add the window to docs/test_annotations.json
# so reliability reports mark it as a non-measurement period.
set -euo pipefail
UNITS="ancs4linux-advertising ancs4linux-observer bluetooth"
LOGF="$HOME/.local/state/motibeam/baseline_interruptions.jsonl"
note(){ mkdir -p "$(dirname "$LOGF")"; printf '{"t":"%s","event":"%s","reason":"pi5_same_phone_test"}\n' "$(date -Iseconds)" "$1" >> "$LOGF"; }
case "${1:-status}" in
  isolate) note pi4_bt_isolated; sudo systemctl stop $UNITS; echo "Pi 4 Bluetooth stopped (bond kept, still enabled at boot)";;
  restore) sudo systemctl start bluetooth; sleep 2; sudo systemctl start ancs4linux-observer ancs4linux-advertising; note pi4_bt_restored; echo restored;;
  status) for u in $UNITS motibeam-notification-bridge; do printf '%-32s %s/%s\n' "$u" "$(systemctl is-enabled $u)" "$(systemctl is-active $u)"; done;;
  *) echo "isolate|restore|status"; exit 2;;
esac
