# MotiBeam Notification Beam — Engineering Status

For independent engineering review. Updated at meaningful checkpoints.
Branch `notification-beam-ancs` (not merged to `main`). Pi 4, Debian 13,
BlueZ 5.82, controller **LE-only**. The founder's personal iPhone (the test phone) bonded over LE. The Pilot 01 participant has not received equipment and has never paired a phone with either unit.

Evidence labels: **REAL** = observed with a real iPhone (the founder's personal test phone).
**SIM** = simulated (unit tests / fake observer). Nothing is reported as
passing without one of these. All metrics are metadata only (no message text).

Last updated: 2026-12-08 10:45 CST.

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
| 12-08 08:35 | Review response: baseline frozen; remote viewer; 30-min gap investigation; V0.2.2 proposal on branch `v0.2.2-proposed`; report split; correction below | docs/tools only |
| 12-08 08:45 | Live remote display monitor (Mac + iPhone, HTTPS, 1-3 fps), measured Pi impact, monitoring periods in the report; spontaneous disconnect 08:38 during the 3 fps test (open) | docs/tools only |
| 12-08 10:10 | Next-generation wall UI prototypes (Ambient, Accessibility, Spatial OS) on branch `ui-next`, not deployed; second ~30-min phone absence 08:38-09:08 | ui-next 9e72e7f |
| 12-08 10:25 | Review response 2: UI refinements (Recent, offline banner, opt-in name/preview examples); live cards follow dashboard visibility (V0.2.2); HCI disconnect-reason logger prepared; device-isolation audit; disconnect timeline | ui-next 34ff68c, v0.2.2-proposed e38811c |
| 12-08 10:45 | Bluetooth reliability investigation (read-only): Pi re-advertises within 5 s but at 1280 ms, not on Apple's interval list; ranked hypotheses and post-baseline test plan in `docs/BT_RELIABILITY_INVESTIGATION.md` | docs only |
| 12-08 (branch `bt-reliability`) | Staged plan prepared, nothing installed: logger now also records the controller's effective advertising interval and on-time; ancs4linux patch for Apple QA1931 timing (20 ms for 30 s, then exact 760 ms); 152.5 ms shown not expressible over D-Bus (ms truncated to 0.625 ms slots), only via main.conf 244 slots; report adds failed attempts and absence buckets. Plan and rollback: `docs/BT_ADVERTISING_PLAN.md` | offline tests only (mocks, selftest) |
| 12-08 12:00 (branch `v0.2.3-audible`) | Audible accessibility prototype: silent default, tone / generic / opt-in names; 29 tests pass on Mac and Pi; Mac demo `docs/ui_preview/audible.html`. Audit: wired speaker = 3.5 mm jack, no offline TTS on the Pi. **Finding:** the CircleBeam Vosk wake-word listener is live on the pilot Pi and logs transcripts to world-readable `/tmp/motibeam.log`; not changed, decision needed (`docs/AUDIBLE_DESIGN.md` §7) | nothing deployed |

Builds are recorded in the `bridge_start` metric (from `/opt/motibeam/VERSION`,
written by install.sh), so every report can be split by build.

## Summary for the reviewer

| Measure | Before (379c1e1, 12-07 21:11 -> 12-08 06:47) | After (V0.2.1, real phone, 12-08) |
|---|---|---|
| Control Point requests per sync | median 174, max 177 | **median 20** (20-23; 31 once before the duplicate-replay guard) |
| Detail fetch time (subscribe -> synced) | median 33.1 s, max 48.4 s | **median 4.2 s, max 6.0 s** |
| Notification readiness (reconnect -> ANCS subscribed) | median 9.0 s, max 15.6 s | median 6.2 s, max 9.8 s (n=12) |
| Full dashboard sync (reconnect -> sync complete) | median 40.8 s, max 60.0 s | **median 10.2 s, max 14.2 s** (n=12) |
| Resync success (complete / attempts not cut by a deploy) | **11/16 = 69 %** (5 interrupted by link drops mid-fetch) | **17/17 = 100 %** (all high confidence) |
| Write errors after a disconnect ("Not connected") | 353 | **0** |
| Unplanned service restarts | 0 | 0 (all restarts were deploys / the reboot test) |
| "Messages" count | 20 (included Facebook / Threads) | **9-11 Pending messages** (social apps separate, hidden) |
| False prunes / empty replays trusted | 0 / 0 | 0 / 0 |

**Correction (08:30):** the "before" report committed in 10193ce used a
window starting 12-07 17:51 instead of 21:11 (epoch typo), which mixed in the
evening's V0.1 test session and gave "13/19 = 68 %". Regenerated with the
correct window: 11/16 = 69 %. The other "before" figures were unaffected.

Reports: `docs/RELIABILITY_2026-12-08_pre_v021.md` (before) and
`docs/RELIABILITY_2026-12-08_v021_testing.md` (after: deploy, reboot, cycles
and physical tests; deliberate disconnects make its availability figure
meaningless). Both were produced by `tools/reliability_report.py --since/--until`.

## Measurements: definitions and values

Disconnects are classified with `docs/test_annotations.json` (deliberate
test windows); everything else is counted as spontaneous.

| Measurement | Definition (source) | Before 379c1e1 (21:11-06:47) | After, test window (06:47-08:11) |
|---|---|---|---|
| Bluetooth connection availability | time with the LE link up, from bt_connected/disconnected events | 92.8 % | 56.2 % (dominated by deliberate tests) |
| ANCS subscription availability | time connected **and** subscribed (BlueZ keeps a stale "Notifying" flag after a drop, so health samples alone over-report) | 92.3 % | 54.5 % |
| Spontaneous / deliberate disconnects | annotations | 12 / 3 | 1 / 10 |
| Spontaneous down time | disconnect -> reconnect | median 91 s, max 692 s | the single 1804 s gap (07:06-07:36) |
| Notification readiness | reconnect -> ANCS subscribed | median 9.0 s, max 15.6 s | median 6.2 s, max 9.8 s |
| Dashboard synchronisation | reconnect -> sync complete | median 40.8 s, max 60.0 s | median 10.2 s, max 14.2 s |
| Sync attempts: completed / interrupted | per attempt; bursts < 5 s merged; deploy-cut excluded | 11 / 5 (link drops) | 17 / 0 |
| iPhone -> Pi latency | phone notification timestamp (1 s resolution) -> bridge | n=1, 2.8 s | live cards median 1.3 s, max 14.1 s; late card 95 s |
| Pi processing | observer NS receive -> bridge done | n=1, 1291 ms | median 245 ms, max 677 ms |
| Wall display lag | bridge -> card drawn (renderer "displayed" log) | not available (journal lost at reboot) | median 350 ms, max 2.75 s (card queued behind another) |
| End-to-end wall display | phone timestamp -> card drawn | not available | **median 2.1 s, p90 6.0 s, max 14.1 s** (n=10) |

The fresh 24 h baseline is the first window with no deliberate tests, so its
availability figures are the ones to use for the participant.

## Baseline freeze (from 12-08 08:11)

Build 5ff110d unchanged: no deploys, configuration changes, service restarts
or deliberate disconnects until the 24 h report. Done during the window, all
read-only or off-Pi: journal/metrics reads, `grim` captures for the viewer
test (08:21:19-08:21:42, 6 frames, ~0.17 s CPU each), unit tests at nice 19
in a separate worktree (sandboxed temp files; verified no writes to the real
state), a journal evidence snapshot (08:25). The remaining Bluetooth-off
test is deferred until after the baseline.

## Remote display viewer (Priority 2)

Audit of existing capture paths on the Pi:

| Path | State | Assessment |
|---|---|---|
| `grim` (Wayland screenshot, labwc) | installed; PNG only (no JPEG support) | used by the viewer; 0.17 s CPU per full-res frame |
| `wayvnc` | **already running**, listening on all interfaces :5900, TLS + PAM auth | authenticated and encrypted, but allows input and is LAN-visible (see security findings) |
| ffmpeg / slurp | installed | not needed |

**Current design (12-08 08:45, replaces the first 127.0.0.1-only prototype):**
`tools/remote_viewer/` (`wallview` start/stop/status, `wall_relay.py`, README
with URLs, instructions and removal). The Mac relay holds one SSH session to
the Pi only while someone is watching; over it a `nice -n 10` Python loop runs
`grim -l 1 -` at 1-3 fps (default 1) and streams length-prefixed PNG frames.
The Mac serves the latest frame over HTTPS (self-signed EC certificate, TLS
1.2+) with a user name and random password to private LAN addresses only, so
the participant's family can watch from an iPhone on the same Wi-Fi. GET only,
no input path, frames in memory only, no access log, no port forwarding or
cloud service; secrets live in `~/.config/motibeam-wallview` on the Mac (700)
and are not in git. Nothing is installed on the Pi and no service is touched;
the loop exits when the SSH session ends and 20 s after the last viewer.
Off unless started; not started at login.

Measured on the Pi (5-sample means, CPU across all cores, idle baseline
25.7 % / 64.8 C, frames arrived at exactly the requested rate, lag ~0):

| Frame rate | CPU | Temperature | Memory | Wi-Fi |
|---|---|---|---|---|
| 1 fps | +4.6 points | +0.9 C | 33 MB | ~1 Mbit/s |
| 2 fps | +8.3 points | +2.1 C | 36 MB | ~2 Mbit/s |
| 3 fps | +14.3 points | +3.6 C (max 70.1 C) | 48 MB | ~3 Mbit/s |

Validation (REAL): a frame through the relay showed the actual wall at
1280x720 (clock, "1 Missed call / Recent", "9 Pending messages", "Phone not
connected since 8:38 AM"); the frame was not kept. No auth and wrong password
-> 401, POST -> 405, LAN IP -> 200, TLS 1.2 ECDHE. Page states (Live / Waiting
/ Reconnecting / Offline) and recovery without reload, iPhone layout and the
full-screen fallback were checked against a loopback test copy. **Not yet
validated: a live notification card appearing in the viewer** (needs the
phone connected).

**Monitoring periods** are logged on the Pi (`monitoring.jsonl`, start/stop and
fps only) and listed by `tools/reliability_report.py`, which also flags
disconnects inside them. Periods in the 24 h baseline so far: 08:34:31-08:43:41
(1, 2, 3 and 1 fps; 6.6 min). During the baseline the frame rate is capped at
2 fps (`max_fps`).

**Spontaneous disconnect at 08:38:08, during the 3 fps test (open).** The
phone was in use: two pending items were cleared on it at 08:37:58 and a
social-app notification arrived at 08:38:02. The Pi kept advertising; the
phone had not reconnected by 08:45. Cause not established (no HCI trace). The
viewer adds Wi-Fi traffic on the radio Bluetooth shares, so a link between the
3 fps test and the drop cannot be excluded from one event; 1 fps is the
default and the 2 fps cap stays until the evaluation ends. Counted as
spontaneous; flagged as "during monitoring" in the report.

Privacy: the viewer shows what the wall shows, including notification card
text, to anyone with the password on the home network.

## Pilot timeline and UI prototypes (12-08)

Pilot participant meeting 12-08 17:30; supervised installation targeted for
12-14, earlier only if validation allows. Nothing in this section is deployed;
the Pi keeps build 5ff110d and the current renderer during the baseline.

Branch **`ui-next`** (commit 9e72e7f, based on 3cf3b1c), developed and rendered
on the Mac only (no Pi CPU used): an isolated `ui/` package with three modes —
Ambient, Accessibility (the participant's mode: very large counts, call
priority, plain connection status and last update, counts-only privacy, no
navigation or keyboard hints) and Spatial OS (six areas with an original vector
icon family replacing emoji, and a dedicated notification region). It reuses
the dashboard state schema and the connection/confidence wording of
`notification_cards.py`. Every screen is rendered at 1280x720, 1920x1080 and
1024x768 and checked automatically for overlapping elements, off-screen
elements, Accessibility text below the minimum size (34 px at 720 p) and names
in counts-only mode: 13 states x 3 sizes, all pass (SIM: synthetic data only).
Gallery: `docs/ui_preview/index.html`; design, renderer audit and the proposed
integration (about 20 guarded lines in `spatial_os.py`, renderer only) in
`docs/UI_DESIGN.md`. Integration waits for approval and the end of the baseline.

Review 2 refinements (ui-next 34ff68c, approved prototypes; demonstration
only): "Recent" replaces "New" (no acknowledgement tracking yet); a solid amber
"Check Bluetooth on your iPhone" banner when disconnected; opt-in examples for
caller name and sender + message preview (synthetic, off by default; checks
fail any screen showing a name or preview without opt-in). 15 states x 3 sizes
pass.

## Phone absences (open)

Every disconnect since 12-07 17:33 from the bridge metrics (deliberate test
cycles excluded below). Times CST.

| Disconnected | Back | Down | Notes |
|---|---|---|---|
| 12-07 evening, 17 drops | | 4 s - 7 min | V0.1/V0.2 testing session |
| 12-07 21:50 - 12-08 05:15 | | | **no drop for 7.4 h overnight** |
| 05:15-05:56, 5 drops | | 58 s - 11.5 min | early morning, no SSH sessions at all |
| 07:06:17 | 07:36:21 | 30.1 min | before the baseline; phone settings being checked |
| 08:38:08 | 09:03:14 | 25.1 min | during the 3 fps viewer test; phone in use just before |
| 09:03:19 | 09:08:08 | 4.8 min | the 09:03 connection lasted 5 s (BlueZ battery-service CCC error at the same second, the only such error in the journal) |
| **10:05:49** | **10:06:02** | **13 s** | the "10:05 disconnect" in the review |
| 10:11:08 | 10:13:05 | 117 s | |
| 10:13:09 | 10:14:17 | 68 s | 4 s after reconnecting |
| 10:16:54 | still down at 10:19 | | |

Full investigation: `docs/BT_RELIABILITY_INVESTIGATION.md` (12-08 10:45). Findings so far:
* Only one absence is a clean ~30 min (07:06). The 08:38 one is 25 min to a
  failed 5 s connection, then 5 min more. So there is no fixed 30-minute
  cycle in the data; two long absences of similar length is the observation.
* Drops cluster in periods of phone use and testing; the overnight 7.4 h was
  drop-free. Wi-Fi/SSH activity on the Pi (shared radio) was tested as a cause:
  3 of 7 spontaneous drops since 06:50 had an SSH login within 30 s, but logins
  were frequent enough that this is close to chance, and the five 05:15-05:56
  drops had no SSH activity at all. Not supported.
* BlueZ only logs the disconnect reason in debug mode, so the reason (phone
  ended the link, supervision timeout, encryption failure...) is unknown for
  every event. That is the gap the logger below closes.

**Disconnect-reason logging (prepared, not installed; branch
`v0.2.2-proposed`):** `tools/hci_link_logger.py` + `motibeam-hci-logger.service`.
Reads the kernel HCI monitor channel and keeps only LE connect / parameter
update / encryption / disconnect events: reason code and name, interval,
latency, supervision timeout. No addresses; ACL data (notification content)
discarded unread. Runs as `motibeam` with only CAP_NET_RAW, nice 10.
`reliability_report.py` (this branch) already joins its output to each
disconnect ("Disconnect reasons" line). Install after the baseline, with
approval; selftest passes on the Pi.

## Engineering follow-ups (Priority 4, no changes during the baseline)

* **Authorised-device isolation.** Read-only audit 10:18: one bonded device,
  one paired, one known; controller **not pairable and not discoverable**;
  LE-only. A second phone cannot bond without someone enabling pairing on the
  Pi, and ANCS needs an encrypted (bonded) link, so isolation currently holds
  at the BlueZ layer. Remaining gap: identification above BlueZ. The bridge
  keys on the device name (user-renamable, not unique) and the BlueZ object path
  (was the phone's resolvable private address before a reboot, its identity
  address after). V0.2.2 removes the device from pending keys and reports
  `multiple_devices`. Next step proposed: at supervised pairing, record a salted
  hash of the bonded identity address (from BlueZ `Device1.Address` of the
  bonded device, not the path), and have the observer ignore any other device,
  logging `device_unrecognised` without an address. Pairing stays off except
  during a supervised session.
* **Hidden social notifications: discrepancy resolved (V0.2.2, not
  deployed).** Three paths decided visibility differently on 5ff110d: the
  dashboard hid social/other apps, late cards (already fixed in V0.2.2) did
  not, and **live cards did not either**: between 08:11 and 10:05 all 12 live
  non-call cards came from apps the dashboard hides (news, mail, social,
  other). V0.2.2 now applies one rule, `kind_visible()`, to all three: hidden
  apps are counted but not carded, unless `wall_cards_for_hidden_apps` or
  `dashboard_show_other_apps` is set. Calls, missed calls, voicemail and the
  configured messaging apps are unaffected. 85 tests pass (4 new).
* **Network security findings.** Unchanged and still open: wayvnc on all
  interfaces (input-capable), presence port 5555 unauthenticated on all
  interfaces, volatile journal. The remote viewer adds a password-protected
  HTTPS listener on the Mac's LAN address only while it is running.

## Investigation: 30-minute disconnect 07:06:17-07:36:21 (read-only)

| Factor | Evidence | Finding |
|---|---|---|
| Pi services | health samples 07:06-07:37 | all 5 units active, no restarts |
| Controller / kernel | kernel and bluetoothd journal for the window | no entries (no resets, errors or firmware messages) |
| Advertising | advertising daemon log | reconnect advert **up at 07:06:18, down at 07:36:28**: the Pi advertised for the whole gap |
| Subscription / request load | metrics, observer log | link idle since the 06:58:23 sync; cancel at the drop dropped 0 requests; no ATT watchdog action |
| Power management | Wi-Fi power save off; BT on UART (no USB autosuspend) | nothing applicable |
| Radio | Wi-Fi on 5 GHz (5745 MHz, -65 dBm), only event a DHCPv6 renew at 07:16:41 | 2.4 GHz coexistence unlikely; BT RSSI not recorded |
| iPhone behaviour | timing | the gap falls inside the period the iPhone's notification settings were being checked for test 1 (about 07:01-07:39); reconnect at 07:36:21 preceded the successful test text at 07:39 |

Established: the Pi side was up, idle and advertising for the whole gap; the
disconnect was clean. **Not established:** the disconnect reason code
(iPhone-initiated vs. supervision timeout) and why iOS did not reconnect,
because no HCI trace was running. Most likely explanation is iPhone-side
(Bluetooth toggled from Control Centre or the phone taken out of range during
settings checks); the operator's recollection can confirm. Proposed (V0.2.2,
after the baseline): a passive logger of HCI Disconnection Complete reason
codes and connection RSSI, metadata only.

## V0.2.2 proposal (branch `v0.2.2-proposed`, commit 1e4963a, NOT deployed)

1. **Late-card eligibility.** Confirmed: in 5ff110d a replayed social item
   (Facebook, Threads) is eligible for a late card although the dashboard
   hides it, and it consumes the per-reconnect cap of 3 (REAL: 07:36:30 late
   Facebook card). Proposed: late cards only for kinds the dashboard shows
   (messages, missed calls, voicemail; others only with
   `dashboard_show_other_apps`). Live cards are unchanged.
2. **Device identity.** Findings: before the reboot BlueZ tracked the phone
   under its resolvable private address; after the reboot, under the bonded
   identity (identity key stored), so the path is now expected to be stable.
   The pending key currently uses the device *name*: a renamed phone would
   be pruned and re-added once and could get up to 3 duplicate late cards;
   two phones with the same name would share keys. More fundamentally, one
   PendingStore serves all phones, so a second phone's sync would prune the
   first phone's items. Proposed: drop the device component from the key
   (single bonded phone, as in the pilot) and report a `multiple_devices`
   metric if ANCS arrives from two device paths within an hour. Multi-phone
   support stays out of scope (documented by an expected-failure test).
3. Tests: 81 pass + 1 expected failure (renamed phone, hidden social, cap,
   opt-ins, second device).

## Security findings (existing, not changed during the baseline)

1. `wayvnc` listens on all interfaces (:5900) with TLS + PAM. It allows
   remote input. Recommend binding it to 127.0.0.1 (SSH tunnel) or disabling
   it after the baseline, if not needed for support.
2. The wall's CircleBeam presence channel (`spatial_os.py`, port 5555)
   accepts unauthenticated plain-text JSON from any LAN host into the event
   queue. Outside the notification scope; recommend review.
3. The journal is volatile (`Storage=volatile`, no syslog): every reboot
   erases journal evidence (display lag, write errors). Metrics and health
   files are persistent. Snapshots were taken 06:47 and 08:25; recommend
   persistent journald (size-capped) after the baseline.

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

## Physical scenarios (REAL, founder's test iPhone, second phone as sender)

| # | Scenario | Result | Evidence |
|---|---|---|---|
| 1 | Text after reboot | **PASS** | 07:39:12 card + "10 Pending messages / Recent"; phone->Pi 14.1 s, Pi 245 ms. First attempt produced no iPhone banner (phone-side setting), so nothing to forward |
| 2 | Quiet hours + call bypass (temporary window 07:38-07:59, restored after) | **PASS** | 07:40:20 text: no card, counted; 07:40:41 call card shown (0.6 s), removed when ringing stopped |
| 3 | Genuine missed call | **PASS** | 07:40:51 iOS category 2 -> "1 missed call"; declined call 12-07 correctly not missed. Second missed call 07:41:55 regrouped by iOS (count stays 1 = one Notification Centre entry); its card was lost to dedupe -> fix 3 |
| 4 | Voicemail | **NOT TESTED** | No voicemail reached the iPhone (carrier/voicemail not set up); nothing for ANCS to deliver |
| 5 | Notifications received while disconnected | **PARTIAL** | Deliberate BT off 07:57:23 -> "Phone not connected" shown; auto-reconnect 08:01:08 (225 s), synced in 3.8 s, high confidence. The two test texts arrived live at 08:05 after reconnect, so the deliberate gap path was not exercised. Gap recovery is evidenced by spontaneous gaps: 07:36 (30-min gap, late card), overnight 05:38 and 06:08 |
| 6 | Clearing items on the phone | **PASS** | 07:50:17 and 07:55:41: opening the conversation removed 2+2 pending messages within 1 s |

## Open issues and limitations (ranked)

1. **iOS reconnect latency** (REAL): median 43-85 s, but one 30-minute gap
   (07:06-07:36, Pi advertising throughout; cause not established, see
   investigation) and 11.5 min overnight.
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
10. Hidden social items can take late cards (fix proposed, V0.2.2 item 1).
11. Single-phone design; renamed phone edge case (V0.2.2 item 2).

## Earlier evidence (build 379c1e1, before V0.2.1)

Overnight 12-07 21:11 -> 12-08 06:34 (9.4 h): 110 health samples, 0 restarts,
phone connected + subscribed 91.8 %, 15 disconnects (3 Pi-initiated test
cycles, 12 spontaneous; cycle 1 found the link already down), down time median 85 s / max 692 s, readiness median 9.0 s,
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

**Baseline interruption, 12-08 13:57–13:59 (privacy containment, approved
priority over the baseline).** The legacy Vosk voice listener in the wall
program was stopped:
- the USB microphone was deauthorized at 13:57:36;
- `motibeam.service` (the wall only) was restarted 13:58:49–13:59:03.

Bluetooth daemons, the bridge and the pairings were not touched (`NRestarts=0`).

The window is annotated in `docs/test_annotations.json`. The 24 h report will
show the pre-change (08:11:43–13:57:36) and post-change (13:59:03–end)
periods separately, as well as the full window. The post-change period has
lower CPU load because Vosk no longer runs. Details are in
`docs/PRIVACY_VOICE_INPUT.md` on branch `privacy/voice-input-off`.

**Pilot 01 decision (12-08 review):** CircleBeam presence is OFF on the pilot
Pi. The deploy branch is `pilot01/privacy-deploy` (deploy commit 21dd093). The
readiness report is `docs/PILOT01_READINESS.md` on that branch: overall
PARTIAL until the 12-09 deploy and reboot validation.

**12-09 order (owner-approved):**
1. baseline ends; raw snapshot; 24 h report (full, pre-change and post-change);
2. privacy-safe export (`tools/privacy_safe_export.py`, trial gate PASS on 12-08);
3. privacy branch deploy (wall restart only);
4. approved reboot test, annotated;
5. **then** Bluetooth logger-only stage 1.

No privacy change overlaps a Bluetooth measurement window. Details are on
branch `privacy/voice-input-off`, `docs/PRIVACY_VOICE_INPUT.md`.

Dashboard remains enabled on the pilot Pi for validation (code default
`false`), privacy `count`.

After the baseline (planned, not started): snapshot the journal first; write
the 24 h report; then the deferred physical tests (deliberate Bluetooth-off
texts sent while the wall shows "Phone not connected"; voicemail once the
carrier voicemail is set up) and review of the V0.2.2 proposal before any
deployment.
