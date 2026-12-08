# MotiBeam Notification Beam — Engineering Status

For independent engineering review. Updated at meaningful checkpoints.
Branch `notification-beam-ancs` (not merged to `main`). Pi 4, Debian 13,
BlueZ 5.82, controller **LE-only**. Pilot participant's iPhone bonded over LE.

Evidence labels: **REAL** = observed with the participant's real iPhone.
**SIM** = simulated (unit tests / fake observer). Nothing is reported as
passing without one of these. All metrics are metadata only (no message text).

Last updated: 2026-12-08 06:40 CST.

## Checkpoint log

| When (CST) | Checkpoint | Commit |
|---|---|---|
| 12-07 20:29 | LE re-pair; first live ANCS delivery after empty-advert deadlock fix | af91c55 |
| 12-07 20:49 | V0.1 real validation passed (texts, long text, calls, removal, BT off/on) | 1c15f3c |
| 12-07 21:09 | V0.2: replay forwarding, serialised Control Point queue, pending store, dashboard | 5ab28c1 |
| 12-07 21:15 | Forced NS resubscribe, empty-replay guard, late cards, health timer (deployed, committed 12-08) | this commit |
| 12-08 06:34 | Overnight results (this document) | this commit |

## Architecture (V0.2)

```
iPhone --ANCS over LE--> ancs4linux-observer (patched, 9 MotiBeam edits)
   ShowNotification(json, +preexisting) / DismissNotification(id) / SyncState(json)
        --> motibeam-notification-bridge
              cards  -> /tmp/motibeam_notifications/queue.json (+dismissed.json)
              store  -> ~/.local/state/motibeam/dashboard_state.json (0600, dir 0700)
              events -> ~/.local/state/motibeam/delivery_metrics.jsonl
        --> notification_cards.py inside spatial_os (transient card + DashboardPanel)
motibeam-notif-health.timer -> health.jsonl every 5 min
```

## Current state of the unit (REAL, 12-08 06:34)

- All services active: observer, advertising, bridge, `motibeam` (wall), bluetooth, health timer.
- Dashboard **enabled on the pilot Pi for validation** (code default remains `false`),
  privacy `count`, link `synced`, last full sync 06:08, panel shows "20 Messages /
  Phone connected / Synced 6:08 AM".
- Pending on the phone (counts only): 20 message-class, 0 missed calls, 0 voicemail,
  128 other-app (hidden).
- **Pi has not been rebooted since 12-07 17:19. The reboot test has NOT been run.**

## Overnight reliability (REAL, 12-07 21:11 -> 12-08 06:34, 9.4 h)

| Metric | Result |
|---|---|
| Health samples | 110 of ~112 expected, no gaps > 10 min |
| Service availability | 100 % for all 5 units, 0 restarts |
| Process memory | observer 44 MB, advertising 44 MB, bridge 31 MB (flat) |
| CPU temperature / load | median 65.7 C (max 67.7), load median 1.5 |
| Phone connected + subscribed | 101/110 samples (91.8 %) |
| Disconnects / reconnects | 15 / 15 (4 Pi-initiated test cycles, 11 spontaneous) |
| Down time before reconnect | median 85 s, p90 450 s, max 692 s (11.5 min, 05:56-06:07) |
| Reconnect -> ANCS subscribed | median 9.0 s, max 15.6 s |
| Replay syncs | 16 started, 11 completed (all complete, forced resubscribe, 0 failed requests), **5 interrupted by a link drop** |
| Replay size / time to synced | median 148 items / median 33 s (max 48 s) |
| Cards shown | 1 (before 22:00) |
| Quiet hours (22:00-07:00) | 18 notifications correctly suppressed as cards, still counted as pending |
| Gap arrivals recovered by replay | 2 (05:38 Capital One, 06:08 Gmail; flagged `late`, suppressed by quiet hours as configured) |
| Removals synced (pending) | 11 |
| Empty replays after reconnect | **0** (were the 12-07 21:05/21:12 failure; fixed by forced resubscribe) |

## Reconnect cycles (REAL, Pi-initiated `bluetoothctl disconnect`)

Times measured from the cycle start. The script's own output stopped after
cycle 3; cycle 4 is reconstructed from `delivery_metrics.jsonl`.

| Cycle | Link down | Reconnected | Subscribed | Synced | Replay | Result |
|---|---|---|---|---|---|---|
| 1 | link had already dropped on its own at 21:18:18 (mid-replay) | +56.3 s | +62.3 s | +95.3 s | 149/149 | PASS (recovered from a spontaneous drop) |
| 2 | 21:21:16 | +87.8 s | +95.7 s | +128.2 s | 149/149 | PASS |
| 3 | 21:23:56 | +83.3 s | +91.2 s | +133.9 s | 149/149 | PASS |
| 4 | 21:26:42 | +38.5 s | +48 s | first replay interrupted by a spontaneous drop at 21:27:58; reconnected 21:29:33; synced 21:30:33 (~+236 s) | 148/148 | PASS with one interrupted sync |

All four recovered without intervention and none produced an empty replay or a
false prune. Reconnect latency (38-106 s) is iOS-side and slower than on 12-07
(15-35 s).

## Requirement traceability (V0.2 brief)

| Requirement | Status | Evidence |
|---|---|---|
| Ack option A (no button) | Done | design |
| Privacy names+times, counts-only until opt-in | Done; names not written to disk in count mode | SIM tests; REAL state file |
| Other apps hidden by default | Done | REAL panel shows messages only while 128 other pending |
| No dismissal actions on iPhone | Done; no code path sends PerformNotificationAction | code review |
| Connection status + last successful sync | Done | REAL screenshot 06:34 |
| Never "All caught up" unless synced | Done; bridge restart -> `uncertain`; empty replay trusted only after forced resubscribe | SIM; REAL 12-07 21:10 |
| Missed calls only from iOS; declined != missed | Done (ANCS cat 2/3 only) | SIM; REAL declined call 12-07 20:44 produced no cat-2 |
| Validate replay completeness first | Done: event-driven SyncState; REAL tap ground truth 148 = 148; 11/11 completed syncs complete | REAL |
| "Recent" label, not read/ack | Done | SIM + REAL preview |
| Message-body privacy | Done | SIM |
| Restrict persisted metadata | Done (0700/0600) | REAL |
| Clock/card overlap | Fixed | REAL screenshot |
| LE-only preserved | Yes | REAL |
| `dashboard_enabled` default false | Yes in code; enabled on pilot Pi for validation | config |

## Open failures and issues (ranked)

1. **Link drops during the replay fetch (REAL, high).** 5 of 16 syncs were cut
   short by a disconnect 9-58 s into the detail fetch. ~5 drops in ~11 min of
   replay time vs ~6 spontaneous drops in the other ~9 h. Every reconnect
   currently fetches ~175 Control Point requests (148 items + app names).
   The in-flight request fails with ATT 0x0E at the moment the link drops.
   Each interruption delays sync by 1.5-4 min; no data was lost and no false
   prune occurred. Proposed fix (V0.2.1, not yet implemented): fetch details
   only for call/voicemail/social categories (about 20 items) and count other
   categories from the Notification Source event alone.
2. **Request queue keeps sending after a disconnect (REAL, low).** 353
   "Not connected" write errors in the journal, all within 2 s of the 3 drops
   above. Cosmetic/noise; fix is a one-line guard (`communicator is not self`).
3. **"Messages" includes social apps (REAL, medium for the participant).**
   ANCS category 4 (Social) covers Facebook and Threads as well as
   iMessage/WhatsApp; overnight these inflated the message count. Proposed:
   only the messaging-app list counts as "Messages"; other social -> other.
4. **Reboot recovery not yet tested** (pending, autonomous).
5. **Reconnect latency is iOS-controlled**: median 85 s, worst 11.5 min
   overnight. Notifications in a gap arrive late via the replay (cards capped
   at 3 per reconnect, 30-min age limit).
6. Pending is "still in Notification Centre", so most of the 20 are days
   old; the "Recent" tag separates new items. Participant/carer guidance needed.
7. Not yet validated on the real phone: quiet-hours call bypass, genuine
   missed call, voicemail, deliberate BT-off text recovery.
8. Bridge restart without reconnect leaves the panel `uncertain` (by design).
9. Transient cards still show full text (`privacy_mode: full`, approved in V0.1).

## 24-hour unattended evaluation

Health timer running since 12-07 21:11. Final report due 12-08 ~21:15:
`python3 tools/reliability_report.py --hours 24 --out docs/RELIABILITY_2026-12-08.md`.
Note: today's physical tests will appear in the same window and are labelled
by time in the report.
