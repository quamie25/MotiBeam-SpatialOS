# Notification Beam reliability report

Window: Tue 06:51 -> Tue 08:11 (1.4 h requested). Generated 2026-12-08 08:25. Metadata only.

Bridge starts (build): Tue 06:48 d8ea910, Tue 06:49 630f410, Tue 06:49 630f410, Tue 06:51 018fba4, Tue 07:44 da8e7c1, Tue 07:56 81626af, Tue 08:08 5ff110d

## Monitoring coverage
- Health samples: 16 (expected about 16 at 5-min interval).
- Gaps over 10 min (Pi off / timer not running): none

## Services
| Unit | Samples active | Restarts in window | Max RSS MB |
|---|---|---|---|
| ancs4linux-advertising | 16/16 (100.0%) | 0 | 44 |
| ancs4linux-observer | 16/16 (100.0%) | 0 | 44 |
| bluetooth | 16/16 (100.0%) | 0 | 6 |
| motibeam | 16/16 (100.0%) | 0 | 3 |
| motibeam-notification-bridge | 16/16 (100.0%) | 0 | 31 |

Observer journal: 0 tracebacks, 0 forced reconnects (ATT watchdog), 4 Control Point write errors.

## Availability (time-weighted from link events)
- Bluetooth connection available: 56.2% of the window.
- ANCS subscription available (connected and subscribed): 54.5%.
- Disconnects: 11 total = 10 deliberate (test windows) + 1 spontaneous.
- Down time before reconnect, spontaneous only (s): n=1 median=1804.1 p90=1804.1 max=1804.1
- Down time before reconnect, deliberate only (s): n=10 median=5.45 p90=80.7 max=225.1
- Deliberate test windows in range: Tue 06:49-06:51 approved Pi reboot test; Tue 06:52-06:59 5 Pi-initiated reconnect cycles (018fba4); Tue 07:57-08:01 physical test 5: iPhone Bluetooth off in Settings; Tue 08:08-08:11 4 Pi-initiated reconnect cycles (5ff110d)

## Phone link
- Samples with phone connected and ANCS subscribed: 9/16 (56.2%).
- Dashboard link state across samples: {'synced': 6, 'reconnecting': 1, 'disconnected': 7, 'uncertain': 2}
- Disconnects: 11. Reconnects: 12. Time down before reconnect (s): n=11 median=5.9 p90=225.1 max=1804.1
- Notification readiness, reconnect -> ANCS subscribed (s): n=12 median=6.17 p90=8.74 max=9.78
- Full dashboard sync, reconnect -> sync complete (s): n=12 median=10.17 p90=13.64 max=14.23
- ATT down events: 11. Observer down/up: 5/5.

## Reconnect replay (pending resync)
- Syncs started/completed/aborted: 22/17/0. Complete (all details fetched): 17. Incomplete: 0.
- Sync attempts by outcome (interrupted vs completed): {'complete': 17}
- Resync success rate (complete / attempts not cut by a service restart): 17/17 = 100%
- Confidence: {'high': 17}
- Control Point requests sent per sync: n=17 median=20 p90=23 max=31
- Replayed items fetched in detail per sync: n=17 median=20 p90=23 max=23
- Aborted syncs: requests dropped on disconnect: n=0
- Replay size: n=17 median=148 p90=155 max=155
- Subscribe -> synced (s): n=17 median=4.0 p90=4.8 max=6.0
- Control Point requests: {'sent': 366, 'retried': 0, 'failed': 0}. Items pruned as cleared while away: 173.

## Deliveries
- Cards shown: 11 ({'message': 9, 'call': 2}). Duplicates dropped: 3. Replayed (dashboard only): 366.
- Filtered: {'quiet_hours': 4}
- iPhone -> Pi latency, live cards (s; phone timestamp has 1 s resolution): n=10 median=1.3 p90=4.7 max=14.1
- Late cards (recovered after a gap), phone -> Pi (s): n=1 median=95.3 p90=95.3 max=95.3
- Pi processing, observer receive -> bridge done (ms): n=11 median=245 p90=367 max=677
- Wall display lag, bridge -> card on screen (ms): n=11 median=350 p90=1829 max=2751
- Pi total, observer receive -> on screen (ms): n=11 median=628 p90=2051 max=2872
- End-to-end, iPhone timestamp -> on screen, live cards (s): n=10 median=2.11 p90=5.95 max=14.13
- Cards with display evidence: 11/11.
- Removals synced from phone: 5 (cards) / 10 (pending items).

## Dashboard pending counts
- Start: {'missed_call': 0, 'voicemail': 0, 'message': 9, 'social': 11, 'other': 127}  End: {'missed_call': 0, 'voicemail': 0, 'message': 11, 'social': 12, 'other': 132}
- Longest gap since last full sync seen in a sample: 34 min.

## Device
- CPU temperature C: n=16 median=64.3 p90=64.8 max=66.2
- Load (1 min): n=16 median=1.6 p90=2.05 max=2.26

