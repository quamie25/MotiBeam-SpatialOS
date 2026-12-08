#!/bin/bash
# Residential pilot: disable remote-control and unused network services; keep SSH.
#   bash remote_access.sh status
#   bash remote_access.sh apply remote    VNC (wayvnc) off + Raspberry Pi Connect masked   [owner-approved 12-08]
#   bash remote_access.sh apply unused    rpcbind/NFS, CUPS, ModemManager off            [prepared; needs go-ahead]
#   bash remote_access.sh rollback <state file>
# Each apply records the prior enabled/active state of exactly the units it touches.
# Audit 2026-12-08: nothing depends on these (reverse deps only via graphical.target
# Wants); no NFS mounts/exports; only an auto-discovered network printer; no modem
# hardware; Raspberry Pi Connect installed but disabled/not running (left as is, masked).
set -euo pipefail
REMOTE="wayvnc.service wayvnc-control.service"
UNUSED="rpcbind.socket rpcbind.service nfs-blkmap.service cups.socket cups.path cups.service cups-browsed.service ModemManager.service"
UNITS="$REMOTE $UNUSED"
case "${1:-status}" in
status)
  for u in $UNITS; do printf "%-26s %-9s %s\n" $u "$(systemctl is-enabled $u 2>/dev/null || true)" "$(systemctl is-active $u 2>/dev/null || true)"; done
  echo "listening (non-loopback):"; sudo ss -tulnH | awk '{print $1, $5}' | grep -vE ' (127\.|\[::1\])' ;;
apply)
  case "${2:-}" in remote) SET=$REMOTE;; unused) SET=$UNUSED;; *) echo "apply remote|unused"; exit 2;; esac
  S=$HOME/backups/remote-access-$2-$(date +%Y%m%d-%H%M%S).state; mkdir -p "$(dirname "$S")"
  for u in $SET; do echo "$u $(systemctl is-enabled $u 2>/dev/null || echo unknown) $(systemctl is-active $u 2>/dev/null || echo unknown)"; done > "$S"
  sudo systemctl disable --now $SET 2>&1 | grep -v "^Removed" || true
  if [ "$2" = remote ]; then
    systemctl --user mask rpi-connect.service rpi-connect-wayvnc.service 2>/dev/null || true
    echo "user-mask rpi-connect" >> "$S"
  fi
  echo "state saved: $S"; bash "$0" status ;;
rollback)
  S=${2:?state file}
  grep -q "^user-mask rpi-connect" "$S" && systemctl --user unmask rpi-connect.service rpi-connect-wayvnc.service 2>/dev/null || true
  grep -v "^user-mask" "$S" | while read -r u en act; do
    [ "$en" = enabled ] && sudo systemctl enable "$u" >/dev/null 2>&1 || true
    [ "$act" = active ] && sudo systemctl start "$u" || true
  done; bash "$0" status ;;
esac
