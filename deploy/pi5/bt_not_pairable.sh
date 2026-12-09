#!/bin/sh
# MotiBeam Pilot 01: switch the Bluetooth controller to not pairable.
# Run by motibeam-bt-not-pairable.service after every bluetoothd start: BlueZ
# makes the controller pairable when it powers the controller on, and the
# bonded phone reconnects without it. pairing_session.sh opens a supervised
# window when a phone must be paired. Prints no address.
# A "Pairable: no" read before the controller is powered on does not count:
# on the Pi 5 bench (2026-12-09) a first version stopped at that reading and
# BlueZ made the controller pairable moments later. So: wait for Powered: yes,
# then require STABLE consecutive "Pairable: no" readings, up to 60 tries.
# MOTIBEAM_BT_POLL (seconds between tries) is a test override.
poll="${MOTIBEAM_BT_POLL:-1}"
stable=3
ok=0
i=0
while [ "$i" -lt 60 ]; do
  s="$(bluetoothctl show 2>/dev/null)"
  if echo "$s" | grep -q "Powered: yes" && echo "$s" | grep -q "Pairable: no"; then
    ok=$((ok + 1))
    if [ "$ok" -ge "$stable" ]; then
      echo "controller powered and not pairable"
      exit 0
    fi
  else
    ok=0
    echo "$s" | grep -q "Pairable: yes" && bluetoothctl pairable off >/dev/null 2>&1
  fi
  sleep "$poll"
  i=$((i + 1))
done
echo "controller still pairable or not powered after 60 tries" >&2
exit 1
