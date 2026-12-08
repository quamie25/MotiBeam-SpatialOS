#!/bin/bash
# Roll back deploy_privacy.sh exactly. The microphone stays deauthorized (udev rule kept).
# NOTE: restoring the archived ~/*.py brings back the stray presence/voice modules;
# presence would reconnect to the Pi 5. Use only if the deploy itself failed.
#   bash rollback_privacy.sh <backup dir>
set -euo pipefail
B=${1:?usage: rollback_privacy.sh <backup dir>}
REPO=$HOME/MotiBeam-SpatialOS
DROPIN=${DROPIN_DIR:-/etc/systemd/system/motibeam.service.d}   # overridable for rehearsal only
SUDO=${SUDO-sudo}
echo "$(date -Is) rollback start" >> "$B/actions.txt"
git -C "$REPO" checkout -q -f "$(cat "$B/repo_head")"
tar xzf "$B/repo_worktree.tgz" -C "$REPO"          # restores the uncommitted hook + untracked files
cp -a "$B/notification_beam.json" "$HOME/.config/motibeam/notification_beam.json"
A=$(cat "$B/archive_dir"); shopt -s nullglob
for f in "$A"/*.py; do mv "$f" "$HOME"/; done; [ -d "$A/__pycache__" ] && mv "$A/__pycache__" "$HOME"/
$SUDO rm -f $DROPIN/*.conf
$SUDO cp -a "$B/motibeam.service.d/." $DROPIN/
[ -n "$SUDO" ] && $SUDO chown -R root:root "$DROPIN" || true
$SUDO systemctl daemon-reload; $SUDO systemctl restart motibeam.service
echo "$(date -Is) rollback done; head=$(git -C "$REPO" rev-parse --short HEAD) status=$(git -C "$REPO" status --porcelain | wc -l) lines" | tee -a "$B/actions.txt"
