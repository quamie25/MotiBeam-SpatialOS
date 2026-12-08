#!/bin/bash
# MotiBeam Notification Beam -- install / upgrade the ancs4linux ingestion path.
# Idempotent. Run on the Pi from a checkout of this repo:
#     sudo deploy/notification-beam/install.sh
# Does NOT unpair or re-pair any phone. Existing bonds are reused.
set -euo pipefail
ANCS_COMMIT=a428bbd5ad52f1287d02ee9a73fa3d4adc7956cd   # ancs4linux master, 2026-11-27
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
RUN_USER="${SUDO_USER:-motibeam}"
UHOME="$(getent passwd "$RUN_USER" | cut -d: -f6)"
SRC="$UHOME/src/ancs4linux"
VENV=/opt/ancs4linux/venv
step(){ echo "==> $*"; }
[ "$(id -u)" -eq 0 ] || { echo "run with sudo" >&2; exit 1; }

step "Backing up current config"
B="$UHOME/backups/notification-beam-$(date +%Y%m%d-%H%M%S)"; mkdir -p "$B"
cp -a /etc/systemd/system/motibeam-ancs.service "$B/" 2>/dev/null || true
cp -a /etc/bluetooth/main.conf "$B/" 2>/dev/null || true
tar czf "$B/var-lib-bluetooth.tgz" -C /var/lib bluetooth
chown -R "$RUN_USER" "$B"; echo "    $B"

step "ancs4linux source @ ${ANCS_COMMIT:0:7} + MotiBeam patch (fragment reassembly, date/category metadata)"
if [ ! -d "$SRC/.git" ]; then
  sudo -u "$RUN_USER" git clone -q https://github.com/pzmarzly/ancs4linux "$SRC"
fi
sudo -u "$RUN_USER" git -C "$SRC" fetch -q origin || true
sudo -u "$RUN_USER" git -C "$SRC" checkout -q -f "$ANCS_COMMIT"
sudo -u "$RUN_USER" git -C "$SRC" apply "$HERE/ancs4linux-motibeam.patch"

step "Installing ancs4linux into $VENV (reuses distro PyGObject)"
mkdir -p /opt/ancs4linux
[ -x "$VENV/bin/python" ] || python3 -m venv --system-site-packages "$VENV"
"$VENV/bin/python" -m pip install -q --upgrade "$SRC"
"$VENV/bin/python" -c "import inspect,ancs4linux.observer.device_comm as m, ancs4linux.observer.device as d; src=inspect.getsource(m); assert 'ds_buffer' in src and 'ns_meta' in src and 'NotificationRemoved:  # MotiBeam' in src and 'emit_sync_state' in src and 'preexisting=True' in src and 'def cancel' in src and 'removed_uids' in src and 'REPLAY_DETAIL_CATEGORIES' in src; assert '_att_watchdog' in inspect.getsource(d); import ancs4linux.advertising.advertisement as a; sa=inspect.getsource(a); assert 'callback=_registered' in sa and 'SolicitUUIDs' in sa"
for b in ancs4linux-observer ancs4linux-advertising ancs4linux-ctl; do ln -sfn "$VENV/bin/$b" /usr/local/bin/$b; done
sudo -u "$RUN_USER" git -C "$SRC" checkout -q -- .   # leave the source clean

step "Group, D-Bus policy, systemd units"
groupadd -f ancs4linux; usermod -a -G ancs4linux "$RUN_USER"
install -D -m644 "$SRC/autorun/ancs4linux-observer.service"    /usr/lib/systemd/system/ancs4linux-observer.service
install -D -m644 "$SRC/autorun/ancs4linux-advertising.service" /usr/lib/systemd/system/ancs4linux-advertising.service
install -D -m644 "$SRC/autorun/ancs4linux-observer.xml"    /etc/dbus-1/system.d/ancs4linux-observer.conf
install -D -m644 "$SRC/autorun/ancs4linux-advertising.xml" /etc/dbus-1/system.d/ancs4linux-advertising.conf
for u in ancs4linux-observer ancs4linux-advertising; do
  install -D -m644 "$HERE/systemd/ancs4linux-restart.conf" /etc/systemd/system/$u.service.d/motibeam.conf
done
install -D -m644 "$REPO/notification_bridge.py" /opt/motibeam/notification_bridge.py
# Build marker: recorded in the bridge_start metric so reliability reports can
# separate results by build.
BUILD="$(sudo -u "$RUN_USER" git -C "$REPO" rev-parse --short HEAD 2>/dev/null || echo unknown)"
sudo -u "$RUN_USER" git -C "$REPO" diff --quiet HEAD 2>/dev/null || BUILD="$BUILD+dirty"
echo "$BUILD $(date -Is)" > /opt/motibeam/VERSION; chmod 644 /opt/motibeam/VERSION
install -D -m644 "$HERE/systemd/motibeam-notification-bridge.service" /etc/systemd/system/motibeam-notification-bridge.service
# 5-minute metadata-only health snapshots for the unattended reliability report
install -D -m644 "$REPO/tools/health_snapshot.py" /opt/motibeam/health_snapshot.py
install -D -m644 "$HERE/systemd/motibeam-notif-health.service" /etc/systemd/system/motibeam-notif-health.service
install -D -m644 "$HERE/systemd/motibeam-notif-health.timer" /etc/systemd/system/motibeam-notif-health.timer
systemctl reload dbus.service 2>/dev/null || busctl call org.freedesktop.DBus /org/freedesktop/DBus org.freedesktop.DBus ReloadConfig
# The desktop-integration unit pops GNOME/LXDE toasts over the projector: never install it.
systemctl --global disable ancs4linux-desktop-integration.service 2>/dev/null || true

step "Renderer: notification_cards.py -> live MotiBeam checkout"
LIVE="$UHOME/MotiBeam-SpatialOS"
if [ -d "$LIVE" ] && [ "$(readlink -f "$LIVE")" != "$REPO" ]; then
  [ -f "$LIVE/notification_cards.py" ] && cp -a "$LIVE/notification_cards.py" "$B/"
  install -m644 -o "$RUN_USER" "$REPO/notification_cards.py" "$LIVE/notification_cards.py"
fi

step "Bluetooth audio profiles off (the wall is never the phone's speaker/headset)"
# Revert: sudo deploy/notification-beam/restore-bt-audio.sh
WP_DIR="$UHOME/.config/wireplumber/wireplumber.conf.d"
sudo -u "$RUN_USER" mkdir -p "$WP_DIR"
sudo -u "$RUN_USER" install -m644 "$HERE/wireplumber/90-motibeam-no-bt-audio.conf" "$WP_DIR/"
sudo -u "$RUN_USER" XDG_RUNTIME_DIR="/run/user/$(id -u "$RUN_USER")" systemctl --user restart wireplumber || true

step "Bluetooth controller LE-only (ANCS live events need an LE bond)"
# Over a classic BR/EDR link the iPhone sends the pre-existing dump but no live
# events (seen 2026-12-07). LE-only makes iOS pair and reconnect over LE.
# A phone already bonded over BR/EDR must be re-paired once (see docs).
if ! grep -qE '^ControllerMode *= *le' /etc/bluetooth/main.conf; then
  if grep -qE '^#?ControllerMode *=' /etc/bluetooth/main.conf; then
    sed -i -E 's/^#?ControllerMode *=.*/ControllerMode = le/' /etc/bluetooth/main.conf
  else
    sed -i '/^\[General\]/a ControllerMode = le' /etc/bluetooth/main.conf
  fi
  systemctl restart bluetooth
  sleep 2
  echo "  ControllerMode set to le. Re-pair the iPhone over LE if it was bonded before."
fi

step "Cutover: legacy listener off, ancs4linux + bridge on"
systemctl daemon-reload
systemctl disable --now motibeam-ancs.service 2>/dev/null || true
systemctl enable ancs4linux-observer.service ancs4linux-advertising.service motibeam-notification-bridge.service
systemctl enable --now motibeam-notif-health.timer
# Bridge first: it must be listening when the observer resubscribes and the
# iPhone replays what is still pending (SyncState).
systemctl restart motibeam-notification-bridge.service
sleep 2
systemctl restart ancs4linux-observer.service ancs4linux-advertising.service
# Legacy listener left the adapter discoverable with an accept-all agent.
# A bonded phone reconnects without either (ReconnectAdvertiser handles LE).
bluetoothctl discoverable off >/dev/null || true
bluetoothctl pairable off >/dev/null || true

sleep 3
systemctl --no-pager --lines=0 status ancs4linux-observer ancs4linux-advertising motibeam-notification-bridge | grep -E "●|Active:"
echo "Done. Backup: $B   Rollback: sudo $HERE/rollback.sh"
