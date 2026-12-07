#!/bin/bash
# Return to the legacy ancs_listen.py listener. Leaves ancs4linux installed but stopped.
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "run with sudo" >&2; exit 1; }
systemctl disable --now motibeam-notification-bridge.service ancs4linux-advertising.service ancs4linux-observer.service || true
systemctl enable --now motibeam-ancs.service
systemctl --no-pager --lines=0 status motibeam-ancs | grep -E "●|Active:"
echo "Legacy listener restored. Renderer backup (if any) is in ~/backups/notification-beam-*/"
