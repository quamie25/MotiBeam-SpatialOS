#!/bin/bash
# Pilot 01 privacy deployment (owner-approved 12-08 decision). Run on the pilot Pi
# as user motibeam, AFTER the 24 h baseline ended and the privacy-safe export exists.
#   bash deploy_privacy.sh <COMMIT>
# Changes: wall code -> COMMIT (clean checkout), loose ~/*.py moved to ~/archive,
# config keys voice_input_enabled/presence_enabled/weather_enabled = false,
# drop-in 90-privacy.conf, restart of motibeam.service ONLY. Bluetooth untouched.
# Rollback: bash rollback_privacy.sh <backup dir printed below>.
set -euo pipefail
COMMIT=${1:?usage: deploy_privacy.sh <commit>}
REPO=$HOME/MotiBeam-SpatialOS
CFG=$HOME/.config/motibeam/notification_beam.json
STATE=$HOME/.local/state/motibeam
DROPIN=${DROPIN_DIR:-/etc/systemd/system/motibeam.service.d}   # overridable for rehearsal only
SUDO=${SUDO-sudo}
TS=$(date +%Y%m%d-%H%M%S); B=$HOME/backups/pilot01-deploy-$TS
log(){ echo "$(date -Is) $*" | tee -a "$B/actions.txt"; }

# ---- preflight (refuse rather than guess)
END=$(( $(cut -d' ' -f1 "$STATE/eval24_start" | cut -d. -f1) + 86400 ))
[ "$(date +%s)" -ge "$END" ] || { echo "baseline still running until epoch $END"; exit 2; }
ls -d "$HOME"/backups/evidence-export-* >/dev/null 2>&1 || { echo "no privacy-safe evidence export yet"; exit 2; }
for u in ancs4linux-advertising ancs4linux-observer motibeam-notification-bridge; do
  systemctl is-active -q $u || { echo "$u not active: fix Bluetooth first"; exit 2; }; done

mkdir -m 700 -p "$B"; log "deploy start commit=$COMMIT backup=$B"
systemctl show -p NRestarts,ActiveEnterTimestamp ancs4linux-advertising ancs4linux-observer motibeam-notification-bridge > "$B/bt_before.txt"

# ---- backups
git -C "$REPO" rev-parse HEAD > "$B/repo_head"
git -C "$REPO" status --porcelain > "$B/repo_status"
tar czf "$B/repo_worktree.tgz" --exclude=.git -C "$REPO" .
cp -a "$CFG" "$B/notification_beam.json"
$SUDO cp -a $DROPIN "$B/motibeam.service.d"
[ -n "$SUDO" ] && $SUDO chown -R motibeam: "$B/motibeam.service.d" || true

# ---- code: exact commit, clean tree (untracked *.bak files are left alone)
git -C "$REPO" fetch -q origin
git -C "$REPO" cat-file -e "$COMMIT^{commit}"
git -C "$REPO" checkout -q -f --detach "$COMMIT"
[ -z "$(git -C "$REPO" status --porcelain --untracked-files=no)" ] || { log "tree not clean"; exit 3; }
log "code at $(git -C "$REPO" rev-parse --short HEAD)"

# ---- loose home scripts: moved, not deleted (no longer importable)
A=$HOME/archive/home-scripts-$TS; mkdir -p "$A"
shopt -s nullglob; f=("$HOME"/*.py); shopt -u nullglob
[ ${#f[@]} -gt 0 ] && mv "${f[@]}" "$A"/
[ -d "$HOME/__pycache__" ] && mv "$HOME/__pycache__" "$A"/
echo "$A" > "$B/archive_dir"; log "moved ${#f[@]} loose .py files to $A"

# ---- config: three privacy switches false, everything else unchanged
python3 - "$CFG" <<'PY'
import json, os, sys
p = sys.argv[1]; d = json.load(open(p))
for k in ("voice_input_enabled", "presence_enabled", "weather_enabled"):
    d[k] = False
tmp = p + ".tmp"; json.dump(d, open(tmp, "w"), indent=2); os.replace(tmp, p)
PY
log "config switches set false"

# ---- service drop-in
$SUDO install -m 644 "$REPO/deploy/privacy/motibeam.service.d/90-privacy.conf" $DROPIN/90-privacy.conf
$SUDO rm -f $DROPIN/90-voice-input-disabled.conf
$SUDO systemctl daemon-reload

# ---- controlled wall restart (only this unit)
log "wall restart begin"; $SUDO systemctl restart motibeam.service; log "wall restart issued"
sleep "${DEPLOY_WAIT_S:-30}"
systemctl show -p NRestarts,ActiveEnterTimestamp ancs4linux-advertising ancs4linux-observer motibeam-notification-bridge > "$B/bt_after.txt"
diff -q "$B/bt_before.txt" "$B/bt_after.txt" >/dev/null && log "Bluetooth services untouched" || log "WARNING Bluetooth service state changed"
grep -aE "^\[(Voice|Presence|Privacy)\]" /tmp/motibeam.log | tee -a "$B/actions.txt" || true
rc=0; $SUDO python3 -I "$REPO/tools/device_audit.py" --repo "$REPO" --expect-commit "$COMMIT" > "$B/audit_after_restart.txt" || rc=$?
log "device_audit rc=$rc (0 = no FAIL)"; cat "$B/audit_after_restart.txt"
echo "{\"t\":\"$(date -Is)\",\"event\":\"pilot01_privacy_deploy\",\"commit\":\"$COMMIT\",\"bt_services_restarted\":false}" >> "$STATE/baseline_interruptions.jsonl"
echo "BACKUP=$B"
