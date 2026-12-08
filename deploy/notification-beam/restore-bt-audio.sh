#!/bin/bash
# Undo the Bluetooth-audio block: lets PipeWire register HFP/A2DP again, so an
# iPhone may once more use the wall as a hands-free speaker / audio sink.
set -euo pipefail
U="${SUDO_USER:-motibeam}"; H="$(getent passwd "$U" | cut -d: -f6)"
rm -f "$H/.config/wireplumber/wireplumber.conf.d/90-motibeam-no-bt-audio.conf"
sudo -u "$U" XDG_RUNTIME_DIR="/run/user/$(id -u "$U")" systemctl --user restart wireplumber
sleep 3; bluetoothctl show | grep -E "Handsfree|Audio Sink" || echo "(audio profiles not yet registered)"
