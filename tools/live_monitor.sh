#!/bin/bash
# Live, metadata-only monitor for real-iPhone validation.
# Streams: delivery metrics (bridge), card display times (renderer),
# ANCS subscribe results + errors (observer), audio-profile connections
# (bluetoothd), service crashes. Never prints notification text.
M=~/.local/state/motibeam/delivery_metrics.jsonl
touch "$M"
{
  tail -n0 -F "$M" 2>/dev/null | sed -u 's/^/METRIC /' &
  tail -n0 -F /tmp/motibeam.log 2>/dev/null | grep -a --line-buffered -E '\[notif\]|Traceback' | sed -u 's/^/WALL /' &
  journalctl -f -n0 -o short-iso -u ancs4linux-observer -u ancs4linux-advertising -u motibeam-notification-bridge -u bluetooth 2>/dev/null \
    | grep -a --line-buffered -E 'Asking for notifications|Failed|failed|ERROR|Error|Traceback|exception|Exception|fd\([0-9]+\) ready|Hands-Free|A2DP|a2dp|hfp|HFP|avdtp|Main process exited|Started|Stopped' \
    | grep -a --line-buffered -v 'DEBUG:dasbus' | sed -u 's/^/LOG /' &
  wait
}
