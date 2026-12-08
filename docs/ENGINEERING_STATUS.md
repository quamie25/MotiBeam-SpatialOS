# MotiBeam Notification Beam — Engineering Status

For independent engineering review. Updated at meaningful checkpoints.
Branch `notification-beam-ancs` (not merged to `main`). Pi 4, Debian 13,
BlueZ 5.82, controller **LE-only**. Pilot participant's iPhone bonded over LE.

Evidence labels: **REAL** = observed with the participant's real iPhone.
**SIM** = simulated (unit tests / fake observer). Nothing is reported as
passing without one of these. All metrics are metadata only (no message text).

Last updated: 2026-12-08 08:15 CST.

## Checkpoint log

| When (CST) | Checkpoint | Commit |
|---|---|---|
| 12-07 20:29 | LE re-pair; first live ANCS delivery after empty-advert deadlock fix | af91c55 |
| 12-07 20:49 | V0.1 real validation passed (texts, long text, calls, removal, BT off/on) | 1c15f3c |
| 12-07 21:09 | V0.2: replay forwarding, serialised Control Point queue, pending store, dashboard | 5ab28c1 |
| 12-07 21:15 | Forced NS resubscribe, empty-replay guard, late cards, health timer | 379c1e1 |
| 12-08 06:34 | Overnight results on 379c1e1 | 379c1e1 |
| 12-08 06:47 | **V0.2.1 hardening deployed** (request reduction, cancel on disconnect, messaging allowlist, sync confidence) | d8ea910 |
| 12-08 06:49-08:08 | Fixes found during reboot / cycle / physical testing (below) | 630f410 .. 5ff110d |
| 12-08 08:11 | **Fresh 24-hour evaluation started on the stabilised build** | 5ff110d |

Builds are recorded in the `bridge_start` metric (from `/opt/motibeam/VERSION`,
written by install.sh), so every report can be split by build.

## Summary for the reviewer

| Measure | Before (379c1e1, 12-07 21:11 -> 12-08 06:47) | After (V0.2.1, real phone, 12-08) |
|---|---|---|
| Control Point requests per sync | median 174, max 177 | **median 20** (20-23; 31 once before the duplicate-replay guard) |
| Detail fetch time (subscribe -> synced) | median 33.1 s, max 48.4 s | **median 4.2 s, max 6.0 s** |
| Notification readiness (reconnect -> ANCS subscribed) | median 9.0 s, max 15.6 s | median 6.2 s, max 9.8 s (n=12) |
| Full dashboard sync (reconnect -> sync complete) | median 40.8 s, max 60.0 s | **median 10.2 s, max 14.2 s** (n=12) |
| Resync success (complete / attempts not cut by a deploy) | **13/19 = 68 %** (6 cut by link drops mid-fetch) | **17/17 = 100 %** (all high confidence) |
| Write errors after a disconnect ("Not connected") | 353 | **0** |
| Unplanned service restarts | 0 | 0 (all restarts were deploys / the reboot test) |
| "Messages" count | 20 (included Facebook / Threads) | **9-11 Pending messages** (social apps separate, hidden) |
| False prunes / empty replays trusted | 0 / 0 | 0 / 0 |

Reports: `docs/RELIABILITY_2026-12-08_pre_v021.md` (before) and
`docs/RELIABILITY_2026-12-08_v021_testing.md` (after: deploy, reboot, cycles
and physical tests; deliberate disconnects make its availability figure
meaningless). Both were produced by `tools/reliability_report.py --since/--until`.

## V0.2.1 changes (approved 12-08 "Reliability hardening")

1. **Fewer ANCS requests during resync.** The observer fetches details for
   replayed items only in ANCS categories 1-4 (incoming call, missed call,
   voicemail, social; env `MOTIBEAM_REPLAY_DETAIL_CATEGORIES`). Identifying
   the app needs an attribute request, so social (cat 4) is always fetched;
   other categories are counted from the Notification Source event and sent
   as `undetailed {category: [ids]}`. No app-name requests for replay items.
   A uid replayed twice in one session is requested once. Live
   notifications are always fully fetched and go ahead of replay requests
   (SIM test `test_live_jumps_ahead_of_replay`).
2. **Messaging allowlist.** Only `messaging_apps` (Messages, WhatsApp,
   Messenger, Signal, Telegram by default; configurable) count as
   "Pending messages". Other ANCS Social apps are "social", hidden unless
   `dashboard_social_as_messages` / `dashboard_show_other_apps`. Stored
   items are reclassified when the config changes.
3. **Cancel on disconnect.** `device.unsubscribe()` cancels the
   communicator: queues and in-flight request dropped, pump and timers stop,
   an unfinished sync is reported `aborted` and the bridge prunes nothing.

Additional requirements:

| Requirement | Implementation | Evidence |
|---|---|---|
| ANCS replay is best effort; ids session-scoped | Items matched on device name + app + title prefix + phone timestamp; ids cleared at every sync start | SIM; REAL reboot (path changed, see fix 2) |
| Forced replay does not guarantee completeness | Confidence high/medium/low; absent items pruned at once only on **high** (complete + forced + no suspicious drop), else after a second absence | SIM (6 tests); REAL: 17/17 syncs high |
| No "All caught up" without sufficient confidence | Renderer requires `synced` **and** `confidence == high` | SIM |
| App identity may need an attribute request | Social (cat 4) always fetched in replay | design + SIM |
| Measure requests before/after | `requests` in every `sync_complete` | REAL table above |
| Live before replay | `fresh_q` always drained first | SIM |
| Privacy and LE-only preserved | No new persisted text; app bundle id stored as metadata; controller LE | review; REAL |
| Label "Pending messages" | Two-line wrap instead of truncation | REAL screenshot 06:49, 07:39 |
| Social not inflating messages | Default off | REAL: 11-12 social items now separate |

## Fixes found during today's testing (all REAL, all fixed and deployed)

1. **Double replay after an observer restart** (06:48): iOS replays on the
   first StartNotify and again after the forced CCCD cycle; 11 of 31
   requests were repeats. Fixed: a uid already replayed in the session is
   not requested again (630f410). Requests 31 -> 20.
2. **Pending items re-added after reboot** (06:50): the BlueZ device path
   follows the phone's rotating private address and changed across the
   reboot, so all 20 items were pruned and re-added (counts stayed correct,
   but they could have qualified as "late"). Fixed: keyed on device name (018fba4).
3. **Repeat missed call from the same caller lost its card** (07:41): iOS
   replaces the grouped "Missed Call" notification with a new uid and the
   same text; content dedupe dropped it. Fixed: missed calls / voicemail use
   per-id dedupe only, like ringing calls (da8e7c1).
4. **Identical text after the first was read got no card** (07:50): the
   15-min content dedupe outlived the notification. Fixed: clearing a
   notification on the phone frees its content key (81626af).
5. **Parallel subscribe attempts** (06:54:29): six TaskRestarters subscribed
   at once after a quick reconnect (six forced CCCD cycles / replays). Fixed:
   one attempt at a time (5ff110d).
6. **ATT 0xA2 + retry for a call notification already removed** (4 errors):
   removed uids are dropped from both queues and not retried (5ff110d).

## Reboot test (REAL, 12-08 06:49, build 630f410)

| Step | Time after `systemctl reboot` |
|---|---|
| SSH reachable | ~30 s |
| Bridge started (build recorded) | +12.5 s after boot logging resumed |
| Observer up | +13.2 s |
| Phone reconnected (automatic) | +19.7 s |
| ANCS subscribed = **notification readiness** | **+24.5 s** |
| Dashboard fully synced (147 items, 20 requests, high confidence) | **+28.4 s** |

All units active, health timer resumed, no manual step. **PASS.**

## Controlled reconnect cycles (REAL, Pi-initiated `bluetoothctl disconnect`)

Times from the disconnect. "Ready" = ANCS subscribed (live notifications
flow); "synced" = dashboard resync complete.

Build 018fba4 (06:52-06:59):

| Cycle | Reconnected | Ready | Synced | Requests | Result |
|---|---|---|---|---|---|
| 1 | 7.6 s | 17.4 s | 21.9 s | 20 | complete, high, pruned 0 |
| 2 | 45.7 s | 54.5 s | 59.4 s | 20 | complete, high, pruned 0 |
| 3 | 39.4 s | 43.4 s | 47.1 s | 20 | complete, high, pruned 0 (parallel subscribe, fix 5) |
| 4 | 8.3 s | 15.5 s | 20.2 s | 20 | complete, high, pruned 0 |
| 5 | 82.7 s | 88.2 s | 92.2 s | 20 | complete, high, 1 item cleared + 1 new |

Final build 5ff110d:

| Cycle | Reconnected | Ready | Synced | Requests | Result |
|---|---|---|---|---|---|
| 1 | 7.4 s | 13.7 s | 17.7 s | 23 | complete, high, pruned 0 |
| 2 | 4.5 s | 10.9 s | 14.9 s | 23 | complete, high, pruned 0 |
| 3 | 3.6 s | 9.6 s | 13.6 s | 23 | complete, high, pruned 0 |
| 4 | 7.6 s | 13.7 s | 17.7 s | 21 | complete, high, 2 items cleared on the phone |

Exactly one subscribe attempt per cycle (fix 5 verified), 0 write errors.

Pi-side work after the phone reconnects is now ~10-15 s (readiness 4-10 s,
then sync 4-5 s). The remainder is iOS reconnect latency (7-83 s here).

## Physical scenarios (REAL, participant's iPhone, second phone as sender)

| # | Scenario | Result | Evidence |
|---|---|---|---|
| 1 | Text after reboot | **PASS** | 07:39:12 card + "10 Pending messages / Recent"; phone->Pi 14.1 s, Pi 245 ms. First attempt produced no iPhone banner (phone-side setting), so nothing to forward |
| 2 | Quiet hours + call bypass (temporary window 07:38-07:59, restored after) | **PASS** | 07:40:20 text: no card, counted; 07:40:41 call card shown (0.6 s), removed when ringing stopped |
| 3 | Genuine missed call | **PASS** | 07:40:51 iOS category 2 -> "1 missed call"; declined call 12-07 correctly not missed. Second missed call 07:41:55 regrouped by iOS (count stays 1 = one Notification Centre entry); its card was lost to dedupe -> fix 3 |
| 4 | Voicemail | **NOT TESTED** | No voicemail reached the iPhone (carrier/voicemail not set up); nothing for ANCS to deliver |
| 5 | Notifications received while disconnected | **PARTIAL** | Deliberate BT off 07:57:23 -> "Phone not connected" shown; auto-reconnect 08:01:08 (225 s), synced in 3.8 s, high confidence. The two test texts arrived live at 08:05 after reconnect, so the deliberate gap path was not exercised. Gap recovery is evidenced by spontaneous gaps: 07:36 (30-min gap, late card), overnight 05:38 and 06:08 |
| 6 | Clearing items on the phone | **PASS** | 07:50:17 and 07:55:41: opening the conversation removed 2+2 pending messages within 1 s |

## Open issues and limitations (ranked)

1. **iOS reconnect latency** (REAL): median 43-85 s, but one spontaneous
   30-minute gap (07:06-07:36) and 11.5 min overnight. Not under Pi control.
   Notifications in a gap arrive as late cards (max 3 per reconnect, under
   30 min old) and in the counts.
2. **Voicemail untested** on the real phone (needs carrier voicemail).
3. **Deliberate disconnected-text test** needs one clean repeat (texts sent
   while the wall shows "Phone not connected").
4. iOS posts no notification when the conversation is open on screen or a
   Focus is on; the wall cannot show what the iPhone does not post.
5. Grouped missed calls: iOS keeps one Notification Centre entry, so the
   wall shows "1 missed call" for two calls from the same caller.
6. A second identical text while the first is still unread is counted but
   gets no card (content dedupe).
7. Undetailed categories (mail, news, etc.) get no late card after a gap
   (no details fetched); they are hidden by default anyway.
8. "Pending" means "still in Notification Centre", so old items persist
   until cleared on the phone; the "Recent" tag separates new ones.
9. Transient cards still show full text (`privacy_mode: full`, approved V0.1).

## Earlier evidence (build 379c1e1, before V0.2.1)

Overnight 12-07 21:11 -> 12-08 06:34 (9.4 h): 110 health samples, 0 restarts,
phone connected + subscribed 91.8 %, 15 disconnects (4 test cycles, 11
spontaneous), down time median 85 s / max 692 s, readiness median 9.0 s,
replay ~148 items / median 33 s, 18 quiet-hours suppressions, 2 gap items
recovered as late. Four reconnect cycles 21:18-21:30 all recovered (one
interrupted by a spontaneous drop, synced at ~+236 s). Full report:
`docs/RELIABILITY_2026-12-08_pre_v021.md`.

## 24-hour unattended evaluation

- **Previous run** (build 379c1e1) preserved as
  `docs/RELIABILITY_2026-12-08_pre_v021.md` (window ends at the V0.2.1
  deploy, 06:47:31).
- **Fresh run on the stabilised build 5ff110d** started 12-08 08:11 CST
  (marker `~/.local/state/motibeam/eval24_start`). Final report due 12-09
  ~08:12:

      python3 tools/reliability_report.py --since $(cat ~/.local/state/motibeam/eval24_start) \
          --out docs/RELIABILITY_2026-12-09_v021_24h.md

Dashboard remains enabled on the pilot Pi for validation (code default
`false`), privacy `count`.
