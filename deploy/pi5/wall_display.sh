#!/bin/sh
# MotiBeam Pilot 01: print the X display (":N") of motibeam's running desktop.
#   motibeam-wall-display          print it, or exit 1 if there is none
#   motibeam-wall-display --wait   wait up to 60 s for it, print nothing
# The desktop's Xwayland is not always :0: after the desktop session restarts
# (logout and login), the login screen may hold :0 and the desktop gets :1.
# Only sockets owned by motibeam whose lock-file process is alive count, so the
# wall never draws on the login screen or a dead display. Newest wins.
# MOTIBEAM_X11_DIR / MOTIBEAM_X_LOCKDIR / MOTIBEAM_X_UID: test overrides.
dir="${MOTIBEAM_X11_DIR:-/tmp/.X11-unix}"
lockdir="${MOTIBEAM_X_LOCKDIR:-/tmp}"
uid="${MOTIBEAM_X_UID:-$(id -u motibeam)}"

find_display() {
  best=""
  bestt=0
  for s in "$dir"/X*; do
    [ -S "$s" ] || continue
    [ "$(stat -c %u "$s")" = "$uid" ] || continue
    n="$(basename "$s" | cut -c2-)"
    pid="$(tr -dc 0-9 < "$lockdir/.X$n-lock" 2>/dev/null)"
    [ -n "$pid" ] || continue
    kill -0 "$pid" 2>/dev/null || continue
    t="$(stat -c %Y "$s")"
    if [ "$t" -ge "$bestt" ]; then
      best=":$n"
      bestt="$t"
    fi
  done
  [ -n "$best" ] && echo "$best"
}

if [ "${1:-}" = "--wait" ]; then
  i=0
  while [ "$i" -lt 60 ]; do
    find_display >/dev/null && exit 0
    sleep 1
    i=$((i + 1))
  done
  echo "no desktop display owned by motibeam after 60 s" >&2
  exit 1
fi
find_display || { echo "no desktop display owned by motibeam" >&2; exit 1; }
