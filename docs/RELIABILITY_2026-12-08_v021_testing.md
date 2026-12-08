# Notification Beam reliability report

Window: Tue 06:51 -> Tue 08:06 (1.3 h requested). Generated 2026-12-08 08:06. Metadata only.

Bridge starts (build): Tue 06:48 d8ea910, Tue 06:49 630f410, Tue 06:49 630f410, Tue 06:51 018fba4, Tue 07:44 da8e7c1, Tue 07:56 81626af

## Monitoring coverage
- Health samples: 15 (expected about 15 at 5-min interval).
- Gaps over 10 min (Pi off / timer not running): none

## Services
| Unit | Samples active | Restarts in window | Max RSS MB |
|---|---|---|---|
| ancs4linux-advertising | 15/15 (100.0%) | 0 | 44 |
| ancs4linux-observer | 15/15 (100.0%) | 0 | 44 |
| bluetooth | 15/15 (100.0%) | 0 | 6 |
| motibeam | 15/15 (100.0%) | 0 | 3 |
| motibeam-notification-bridge | 15/15 (100.0%) | 0 | 31 |

Observer journal: 0 tracebacks, 0 forced reconnects (ATT watchdog), 4 Control Point write errors.

## Phone link
- Samples with phone connected and ANCS subscribed: 8/15 (53.3%).
- Dashboard link state across samples: {'synced': 5, 'reconnecting': 1, 'disconnected': 7, 'uncertain': 2}
- Disconnects: 7. Reconnects: 8. Time down before reconnect (s): n=7 median=43.3 p90=225.1 max=1804.1
- Notification readiness, reconnect -> ANCS subscribed (s): n=8 median=6.39 p90=8.74 max=9.78
- Full dashboard sync, reconnect -> sync complete (s): n=8 median=10.31 p90=13.64 max=14.23
- ATT down events: 7. Observer down/up: 4/4.

## Reconnect replay (pending resync)
- Syncs started/completed/aborted: 17/12/0. Complete (all details fetched): 12. Incomplete: 0.
- Resync success rate (complete / started): 71%
- Confidence: {'high': 12}
- Control Point requests sent per sync: n=12 median=20.0 p90=21 max=31
- Replayed items fetched in detail per sync: n=12 median=20.0 p90=21 max=21
- Aborted syncs: requests dropped on disconnect: n=0
- Replay size: n=12 median=148.0 p90=151 max=152
- Subscribe -> synced (s): n=12 median=4.15 p90=5.5 max=6.0
- Control Point requests: {'sent': 253, 'retried': 0, 'failed': 0}. Items pruned as cleared while away: 170.

## Deliveries
- Cards shown: 11 ({'message': 9, 'call': 2}). Duplicates dropped: 3. Replayed (dashboard only): 253.
- Filtered: {'quiet_hours': 4}
- iPhone -> Pi latency (s): n=11 median=1.3 p90=14.1 max=95.3
- Pi pipeline (ms): n=11 median=245 p90=367 max=677
- Removals synced from phone: 5 (cards) / 10 (pending items).

## Dashboard pending counts
- Start: {'missed_call': 0, 'voicemail': 0, 'message': 9, 'social': 11, 'other': 127}  End: {'missed_call': 0, 'voicemail': 0, 'message': 9, 'social': 12, 'other': 131}
- Longest gap since last full sync seen in a sample: 34 min.

## Device
- CPU temperature C: n=15 median=64.3 p90=64.8 max=66.2
- Load (1 min): n=15 median=1.57 p90=2.05 max=2.26

