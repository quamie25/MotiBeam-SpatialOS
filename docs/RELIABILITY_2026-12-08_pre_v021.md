# Notification Beam reliability report

Window: Mon 21:11 -> Tue 06:47 (12.9 h requested). Generated 2026-12-08 08:11. Metadata only.

Bridge starts (build): Mon 19:54 pre-V0.2.1 (no marker), Mon 19:59 pre-V0.2.1 (no marker), Mon 20:13 pre-V0.2.1 (no marker), Mon 20:39 pre-V0.2.1 (no marker), Mon 20:42 pre-V0.2.1 (no marker), Mon 21:03 pre-V0.2.1 (no marker), Mon 21:08 pre-V0.2.1 (no marker), Mon 21:10 pre-V0.2.1 (no marker), Mon 21:12 pre-V0.2.1 (no marker), Mon 21:15 pre-V0.2.1 (no marker)

## Monitoring coverage
- Health samples: 113 (expected about 155 at 5-min interval).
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

## Phone link
- Samples with phone connected and ANCS subscribed: 104/113 (92.0%).
- Dashboard link state across samples: {'uncertain': 1, 'disconnected': 9, 'synced': 103}
- Disconnects: 25. Reconnects: 24. Time down before reconnect (s): n=22 median=56.8 p90=422.9 max=691.8
- Notification readiness, reconnect -> ANCS subscribed (s): n=22 median=8.46 p90=14.69 max=20.68
- Full dashboard sync, reconnect -> sync complete (s): n=12 median=40.59 p90=55.51 max=59.97
- ATT down events: 21. Observer down/up: 8/7.

## Reconnect replay (pending resync)
- Syncs started/completed/aborted: 19/13/0. Complete (all details fetched): 13. Incomplete: 0.
- Sync attempts by outcome: {'link_drop': 6, 'complete': 13}
- Resync success rate (complete / attempts not cut by a service restart): 13/19 = 68%
- Confidence: {'n/a (pre-V0.2.1)': 13}
- Control Point requests sent per sync: n=12 median=175.0 p90=177 max=177
- Replayed items fetched in detail per sync: n=0
- Aborted syncs: requests dropped on disconnect: n=0
- Replay size: n=13 median=148 p90=149 max=149
- Subscribe -> synced (s): n=13 median=33.1 p90=46.1 max=48.4
- Control Point requests: {'sent': 1750, 'retried': 0, 'failed': 0}. Items pruned as cleared while away: 160.

## Deliveries
- Cards shown: 14 ({'message': 10, 'call': 4}). Duplicates dropped: 3. Replayed (dashboard only): 1845.
- Filtered: {'quiet_hours': 18}
- iPhone -> Pi latency (s): n=14 median=3.25 p90=4.3 max=7.1
- Pi pipeline (ms): n=14 median=252.0 p90=1291 max=3017
- Removals synced from phone: 8 (cards) / 12 (pending items).

## Dashboard pending counts
- Start: {'missed_call': 0, 'voicemail': 1, 'message': 18, 'other': 129}  End: {'missed_call': 0, 'voicemail': 0, 'message': 20, 'other': 127}
- Longest gap since last full sync seen in a sample: 443 min.

## Device
- CPU temperature C: n=113 median=65.7 p90=66.7 max=68.2
- Load (1 min): n=113 median=1.52 p90=1.82 max=2.09

