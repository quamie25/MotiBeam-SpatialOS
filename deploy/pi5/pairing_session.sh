#!/bin/bash
# Open or close a supervised LE pairing window on the Pi 5 (ANCS). Run on the Pi 5.
#   sudo ./pairing_session.sh open ["MotiBeam Pilot 01"]   then pair from the iPhone:
#        Settings > Bluetooth > <name> > Pair > Allow notifications
#   sudo ./pairing_session.sh close                          always close afterwards
#   sudo ./pairing_session.sh status
# The adapter address is read at run time and never printed or stored.
set -euo pipefail
NAME="${2:-MotiBeam Pilot 01}"
ADDR="$(btmgmt --index 0 info | sed -nE 's/.*addr ([0-9A-F:]{17}).*/\1/p' | head -1)"
[ -n "$ADDR" ] || { echo "no Bluetooth controller" >&2; exit 1; }
case "${1:-status}" in
  open)   bluetoothctl pairable on >/dev/null
          ancs4linux-ctl enable-advertising --hci-address "$ADDR" --name "$NAME"
          echo "pairing window OPEN as \"$NAME\". Close it with: sudo $0 close" ;;
  close)  ancs4linux-ctl disable-advertising --hci-address "$ADDR" || true
          bluetoothctl discoverable off >/dev/null; bluetoothctl pairable off >/dev/null
          echo "pairing window closed" ;;
  status) bluetoothctl show | grep -E "Powered|Discoverable|Pairable"
          echo "bonded devices: $(find /var/lib/bluetooth -mindepth 2 -maxdepth 2 -type d | grep -cE '/([0-9A-F]{2}:){5}[0-9A-F]{2}$' || true)" ;;
  *) echo "open|close|status"; exit 2 ;;
esac
