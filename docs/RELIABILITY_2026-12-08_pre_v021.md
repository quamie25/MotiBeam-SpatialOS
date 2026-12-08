# Notification Beam reliability report

Window: Mon 21:11 -> Tue 06:47 (9.6 h requested). Generated 2026-12-08 08:25. Metadata only.

Bridge starts (build): Mon 21:12 pre-V0.2.1 (no marker), Mon 21:15 pre-V0.2.1 (no marker)

## Monitoring coverage
- Health samples: 113 (expected about 115 at 5-min interval).
- Gaps over 10 min (Pi off / timer not running): none

## Services
| Unit | Samples active | Restarts in window | Max RSS MB |
|---|---|---|---|
| ancs4linux-advertising | 113/113 (100.0%) | 0 | 44 |
| ancs4linux-observer | 113/113 (100.0%) | 0 | 44 |
| bluetooth | 113/113 (100.0%) | 0 | 6 |
| motibeam | 113/113 (100.0%) | 0 | 3 |
| motibeam-notification-bridge | 113/113 (100.0%) | 0 | 31 |

Observer journal: 0 tracebacks, 0 forced reconnects (ATT watchdog), 0 Control Point write errors.

## Availability (time-weighted from link events)
- Bluetooth connection available: 92.8% of the window.
- ANCS subscription available (connected and subscribed): 92.3%.
- Disconnects: 15 total = 3 deliberate (test windows) + 12 spontaneous.
- Down time before reconnect, spontaneous only (s): n=12 median=90.55 p90=450.0 max=691.8
- Down time before reconnect, deliberate only (s): n=3 median=80.6 p90=85.3 max=85.3
- Deliberate test windows in range: Mon 21:21-21:21 Pi-initiated reconnect cycle 2 (379c1e1); Mon 21:23-21:24 Pi-initiated reconnect cycle 3 (379c1e1); Mon 21:26-21:26 Pi-initiated reconnect cycle 4 (379c1e1); cycle 1 found the link already down (spontaneous 21:18:18)

## Phone link
- Samples with phone connected and ANCS subscribed: 104/113 (92.0%).
- Dashboard link state across samples: {'uncertain': 1, 'disconnected': 9, 'synced': 103}
- Disconnects: 15. Reconnects: 15. Time down before reconnect (s): n=15 median=85.3 p90=450.0 max=691.8
- Notification readiness, reconnect -> ANCS subscribed (s): n=15 median=8.96 p90=14.69 max=15.57
- Full dashboard sync, reconnect -> sync complete (s): n=11 median=40.8 p90=55.51 max=59.97
- ATT down events: 15. Observer down/up: 1/1.

## Reconnect replay (pending resync)
- Syncs started/completed/aborted: 16/11/0. Complete (all details fetched): 11. Incomplete: 0.
- Sync attempts by outcome (interrupted vs completed): {'complete': 11, 'link_drop': 5}
- Resync success rate (complete / attempts not cut by a service restart): 11/16 = 69%
- Confidence: {'n/a (pre-V0.2.1)': 11}
- Control Point requests sent per sync: n=11 median=174 p90=177 max=177
- Replayed items fetched in detail per sync: n=0
- Aborted syncs: requests dropped on disconnect: n=0
- Replay size: n=11 median=148 p90=149 max=149
- Subscribe -> synced (s): n=11 median=33.1 p90=46.1 max=48.4
- Control Point requests: {'sent': 1574, 'retried': 0, 'failed': 0}. Items pruned as cleared while away: 159.

## Deliveries
- Cards shown: 1 ({'message': 1}). Duplicates dropped: 1. Replayed (dashboard only): 1697.
- Filtered: {'quiet_hours': 18}
- iPhone -> Pi latency, live cards (s; phone timestamp has 1 s resolution): n=1 median=2.8 p90=2.8 max=2.8
- Late cards (recovered after a gap), phone -> Pi (s): n=0
- Pi processing, observer receive -> bridge done (ms): n=1 median=1291 p90=1291 max=1291
- Wall display lag, bridge -> card on screen (ms): n=0
- Pi total, observer receive -> on screen (ms): n=0
- End-to-end, iPhone timestamp -> on screen, live cards (s): n=0
- Cards with display evidence: 0/1.
- Removals synced from phone: 0 (cards) / 12 (pending items).

## Dashboard pending counts
- Start: {'missed_call': 0, 'voicemail': 1, 'message': 18, 'other': 129}  End: {'missed_call': 0, 'voicemail': 0, 'message': 20, 'other': 127}
- Longest gap since last full sync seen in a sample: 443 min.

## Device
- CPU temperature C: n=113 median=65.7 p90=66.7 max=68.2
- Load (1 min): n=113 median=1.52 p90=1.82 max=2.09

