#!/bin/sh
# MotiBeam Pilot 01: switch the Bluetooth controller to not pairable.
# Run by motibeam-bt-not-pairable.service after every bluetoothd start: BlueZ
# makes the controller pairable each time it starts, and the bonded phone
# reconnects without it. pairing_session.sh opens a supervised window when a
# phone must be paired. Waits up to 30 s for the controller. Prints no address.
i=0
while [ "$i" -lt 30 ]; do
  if bluetoothctl show 2>/dev/null | grep -q "Pairable: no"; then
    echo "controller not pairable"
    exit 0
  fi
  bluetoothctl pairable off >/dev/null 2>&1
  sleep 1
  i=$((i + 1))
done
echo "controller still pairable or not found after 30 s" >&2
exit 1
