# Notification Beam — ANCS ingestion (ancs4linux)

Real iPhone notifications → projected wall cards on the Pi 4 (`192.168.1.203`).
Last updated 2026-12-07.

## Architecture

```
iPhone ──BLE/ANCS──▶ ancs4linux-observer ──D-Bus(system)──▶ motibeam-notification-bridge
                     (root, /opt/ancs4linux)   ShowNotification(json)   (user motibeam,
ancs4linux-advertising                         DismissNotification(id)   /opt/motibeam/notification_bridge.py)
 (re-advertises for the bonded phone                                          │
  whenever its GATT link is down)                                             ▼
                                                     /tmp/motibeam_notifications/queue.json      (cards)
                                                     /tmp/motibeam_notifications/dismissed.json  (removals)
                                                     /tmp/motibeam_notifications/status.json     (health)
                                                                              │ polled every 0.5 s
                                                                              ▼
                                                     spatial_os.py → notification_cards.py (wall card)
```

| Piece | Owner | What it does |
|---|---|---|
| `ancs4linux-observer` | upstream, pinned `a428bbd` + MotiBeam patch | Subscribes to ANCS on any bonded+connected phone, ignores PreExisting backlog, resubscribes after every reconnect, emits D-Bus signals. |
| `ancs4linux-advertising` | upstream | Keeps a connectable LE advert up while the bonded phone's link is down so iOS reconnects on its own. No agent, not discoverable, no new pairings. |
| `notification_bridge.py` | MotiBeam | Applies `~/.config/motibeam/notification_beam.json` (quiet hours, allow/block, privacy, preview length), drops duplicates, writes the spool, records removals. Never touches Bluetooth or the render loop. |
| `notification_cards.py` | MotiBeam | Renderer hook (unchanged drawing). Now queues bursts instead of overwriting, lets calls preempt, takes a card down when the phone removes it, never replays stale cards after a restart. |

### MotiBeam patch to ancs4linux
`deploy/notification-beam/ancs4linux-motibeam.patch`.
Upstream asks the phone for full-length title/message but parses each
DataSource BLE notification as a complete reply. iOS splits replies longer
than the ATT MTU across several notifications, so any long text (or two
replies back to back) was lost or mis-parsed. The patch buffers fragments
until a reply is complete. `tests/test_ancs_reassembly.py` (9 tests) failed 3/7 fragmentation cases on
upstream, passes 7/7 patched.

Further MotiBeam edits in the same patch (all found on the real iPhone):
- ANCS Date attribute + category + receive time passed through (latency metrics).
- PreExisting replay forwarded (`preexisting: true`) with a `SyncState`
  signal; Control Point requests serialised (one in flight, async, fresh
  before replay, 4 s timeout + one retry). Upstream's one-blocking-write-per-
  event flooded the phone on a 55-item replay: ATT 0x0E and a dropped link.
- `ServicesResolved` tracking, 5 s state polling, ATT watchdog (forced
  reconnect with 60 s -> 600 s backoff).
- Removal ids use the same id space as shown cards.
- LE advertisement carries `LocalName` and ANCS `SolicitUUIDs` so iOS lists
  the Pi in Settings › Bluetooth.
- `RegisterAdvertisement` is asynchronous. Upstream called it synchronously
  from inside the daemon's own D-Bus handler; bluetoothd's read-back of
  `/advertisement` then deadlocked for 25 s and BlueZ registered an **empty**
  advert (0 bytes in btmon), so the phone could never find the Pi.
- Forced Notification Source resubscribe (CCCD on -> off -> on) so iOS
  replays PreExisting after every reconnect (it skips the replay when a
  bonded client's CCCD was left enabled).
- V0.2.1 (2026-12-08): the replay fetches details only for ANCS categories
  in `MOTIBEAM_REPLAY_DETAIL_CATEGORIES` (observer environment, default
  `1,2,3,4` = incoming call, missed call, voicemail, social). Other
  categories are counted from the Notification Source event alone and
  sent in `SyncState` as `undetailed: {category: [ids]}`. Replay items need
  no app-name request; a uid already replayed in the session is not
  requested again. Live notifications are always fully fetched and go
  ahead of replay requests. A disconnect cancels the communicator (queue
  and in-flight request dropped; unfinished sync reported `aborted`).
  Result on the real phone: 174 -> 20 Control Point requests per sync,
  detail fetch 33 s -> 4-6 s.

## Install / upgrade (idempotent)

```bash
cd ~/wt-ancs            # or any checkout of branch notification-beam-ancs
sudo deploy/notification-beam/install.sh
```
It backs up `/var/lib/bluetooth`, `main.conf` and the legacy unit to
`~/backups/notification-beam-<timestamp>/`, installs ancs4linux into
`/opt/ancs4linux/venv` (reusing Debian's PyGObject, nothing compiled),
installs units + Restart=always drop-ins + D-Bus policy, copies the renderer
into `~/MotiBeam-SpatialOS/`, disables the legacy `motibeam-ancs.service`,
starts the new services, and turns adapter discoverable/pairable off.
It also sets `ControllerMode = le` in `/etc/bluetooth/main.conf`
(restarting bluetooth only if it changed). **It does not unpair the phone.**

### First pairing / re-pairing an iPhone (LE)
A phone bonded over classic BR/EDR gets no live notifications and must be
re-paired once:
1. Back up: `sudo tar czf ~/backups/bond-$(date +%F).tgz /var/lib/bluetooth`
2. iPhone: Settings › Bluetooth › MotiBeam Wall › (i) › Forget This Device.
3. Pi: `bluetoothctl remove <PHONE_MAC>` (if still listed).
4. Pi: `ancs4linux-ctl enable-advertising --hci-address <ADAPTER_MAC> --name "MotiBeam Wall"`
5. iPhone: Settings › Bluetooth › MotiBeam Wall › Pair › **Allow** notifications.
6. Check `~/.local/state/motibeam/delivery_metrics.jsonl` shows `ancs_subscribed`.
7. Pi: `ancs4linux-ctl disable-advertising --hci-address <ADAPTER_MAC>` then
   `bluetoothctl discoverable off; bluetoothctl pairable off`.

The renderer change takes effect when `spatial_os.py` next starts
(`sudo systemctl restart motibeam`).

The upstream `ancs4linux-desktop-integration` user service is deliberately
**not** installed: it would pop desktop toasts over the projector.

## Rollback

```bash
sudo ~/wt-ancs/deploy/notification-beam/rollback.sh
```
Stops ancs4linux + bridge, re-enables the legacy `~/ancs_listen.py`
service. Restore the old renderer from `~/backups/notification-beam-*/notification_cards.py` if wanted.

## Operating / diagnosing

```bash
cat /tmp/motibeam_notifications/status.json            # observer_present, shown, duplicates, filtered, dismissed
journalctl -u motibeam-notification-bridge -f          # app + ids only, never message text
journalctl -u ancs4linux-observer -f                   # "Asking for notifications: success." = subscribed
bluetoothctl info <PHONE_MAC> | grep -E "Connected|Paired"
```

| Symptom | Check / fix |
|---|---|
| No cards at all | `status.json` `observer_present` true? Phone `Connected: yes`? Observer log shows "success"? On iPhone: Settings › Bluetooth › MotiBeam Wall (i) › **Share System Notifications** must be ON. |
| Phone never reconnects | Advertising log should say "advertising for a bonded phone to reconnect". Toggle iPhone Bluetooth off/on. |
| Card text cut off | `max_preview_chars` in config (default 120). |
| Nothing at night | Quiet hours 22:00–07:00 by default. `"calls_bypass_quiet_hours": true` lets calls through. |
| Re-pair from scratch (needs approval — clears bond) | `bluetoothctl remove <PHONE_MAC>`, forget on iPhone, then `ancs4linux-ctl enable-advertising --hci-address <ADAPTER_MAC> --name "MotiBeam Wall"`, connect from iPhone, confirm code, then `ancs4linux-ctl disable-advertising --hci-address <ADAPTER_MAC>`. |

Config file `~/.config/motibeam/notification_beam.json` is re-read on every
notification; no restart needed.

## Approved V0.1 configuration (2026-12-07)

- **No Bluetooth call/media audio on the wall.** `wireplumber/90-motibeam-no-bt-audio.conf`
  (installed to `~/.config/wireplumber/wireplumber.conf.d/`) stops PipeWire registering
  HFP/A2DP, so the iPhone keeps call audio. Undo: `sudo deploy/notification-beam/restore-bt-audio.sh`.
- **Quiet hours 22:00-07:00 retained; `calls_bypass_quiet_hours: true`** (user-configurable
  in `~/.config/motibeam/notification_beam.json`).

## V0.2 persistent dashboard (approved 2026-12-07)

Design: `docs/NOTIFICATION_DASHBOARD_PLAN.md`. Status and evidence:
`docs/ENGINEERING_STATUS.md`.

**Pending** = still in the iPhone's Notification Centre (ANCS has no
read/unread). After every (re)subscribe iOS replays everything still there
(PreExisting). The patched observer forwards that replay and emits
`SyncState` started/complete; the bridge's `PendingStore` matches replayed
items to stored ones (app + title prefix + phone timestamp, because iOS
renumbers UIDs per connection) and prunes items cleared while away **only
when the replay is complete**.

Config keys (`~/.config/motibeam/notification_beam.json`, applied within 10 s,
no restart needed):

| Key | Default | Meaning |
|---|---|---|
| `dashboard_enabled` | `false` | Draw the panel (right column, below the clock) |
| `dashboard_privacy` | `"count"` | `count` = counts only; `names` = + sender names and times. Never message text |
| `dashboard_show_other_apps` | `false` | Include non-messaging apps (mail, Home, news...) |
| `dashboard_recent_minutes` | `30` | Age under which a group gets the "Recent" tag |
| `messaging_apps` | Messages, WhatsApp, Messenger, Signal, Telegram bundle ids | Only these count as "Pending messages" (case-insensitive bundle ids) |
| `dashboard_social_as_messages` | `false` | Count other ANCS Social apps (Facebook, Threads, Instagram...) as messages. Otherwise they are "Social alerts", hidden unless `dashboard_show_other_apps` |

Link states on the panel: `synced` (green, "Phone connected / Synced hh:mm"),
`syncing`/`reconnecting` ("Checking phone..."), `uncertain` (connected but no
complete replay since the bridge started), `disconnected` ("Phone not
connected since hh:mm"; counts grey out after 30 min). "All caught up" only
when `synced` **with high confidence** and nothing pending.

Sync confidence (V0.2.1). ANCS replay is best effort and UIDs are
session-scoped, so each finished replay is graded:

| Confidence | When | Effect |
|---|---|---|
| high | complete, forced resubscribe, no suspicious drop | items absent from the replay are pruned; "All caught up" allowed |
| medium | complete but not forced, or replay < 50 % of the >= 10 items held (unless the previous replay was just as small) | absent items survive one more replay; no "All caught up" |
| low | incomplete, aborted by a disconnect, or link not synced | nothing pruned; no "All caught up" |

Pending items are matched across sessions on device name + app + title
prefix + phone timestamp (not the BlueZ path, which follows the phone's
rotating address and changed across a Pi reboot).

Notifications that arrive during a link gap reach the Pi only in the replay.
If one is newer than the last confirmed sync and under 30 min old it still
gets a transient card (`shown` metric with `late: true`).

Files: `~/.local/state/motibeam/` is 0700, `dashboard_state.json` 0600.
Health: `motibeam-notif-health.timer` writes `health.jsonl` every 5 min;
`python3 tools/reliability_report.py --hours 24` summarises it.
Reconnect soak: `tools/reconnect_cycles.sh N` (Pi-initiated disconnects).

Rollback of the panel only: set `dashboard_enabled` to `false`.

## Delivery metrics (metadata only)

`~/.local/state/motibeam/delivery_metrics.jsonl`, one JSON object per line, persistent.
Events: `shown`, `duplicate`, `filtered` (reason), `removed` (on_wall_s), `removed_unshown`,
`bt_connected` (down_for_s), `bt_disconnected`, `ancs_subscribed`, `ancs_unsubscribed`,
`observer_up/down`, `bridge_start`. Fields include `latency_s` (iPhone Date attribute ->
wall spool, 1 s resolution, phone and Pi clocks both NTP), `pi_pipeline_ms` (ANCS event ->
spool), `title_chars`/`body_chars`. Never titles or bodies.
The renderer logs `[notif] displayed id=.. category=.. wall_lag_ms=..` to `/tmp/motibeam.log`.

```bash
python3 ~/wt-ancs/tools/delivery_report.py --since-minutes 60   # summary + timeline
bash ~/wt-ancs/tools/live_monitor.sh                            # live, metadata only
```

## Live iPhone findings, 2026-12-07 evening

1. **ATT bearer can close silently while the classic link stays up.**
   BlueZ then reports `Connected=true`, `ServicesResolved=false`. Upstream
   ancs4linux ignored `ServicesResolved` and kept a dead subscription. Fixed
   in the MotiBeam patch (tracking, 5 s state polling, forced-reconnect
   watchdog with backoff).
2. **Removal ids never matched card ids** (upstream bug). Fixed.
3. **iPhone sends no live ANCS events over the classic (BR/EDR) link.**
   With subscription and ATT up, two real texts produced zero HCI packets;
   only the one-off pre-existing dump arrives. **Resolved** by
   `ControllerMode = le` plus a fresh LE pairing (20:29). Every live event
   since has arrived.
4. **Pairing advert was empty** (upstream deadlock, see patch notes), so the
   iPhone could not list the Pi after Forget. Fixed.
5. **iOS category 12 = call in progress** (undocumented). Sent right after a
   call is answered; it was shown as a call card for the whole conversation.
   Now filtered (`reason=active_call`).
6. **Same caller ringing twice within 15 min was dropped as a duplicate.**
   Ringing calls are now exempt from content dedupe (per-id check only).

Diagnostic tools: `tools/ancs_tap.py` (raw ANCS event metadata, passive),
`tools/live_monitor.sh`, `tools/delivery_report.py`.

## Root causes found in the legacy listener (`ancs_listen.py` v6.1)

1. **No resubscribe after reconnect (main cause of missed notifications).**
   `st['ready']` was set once and never cleared; on the next iOS reconnect
   the listener kept stale characteristic paths and never called
   StartNotify again. Journal 2026-12-07: subscribed 15:55:19, phone
   reconnected 16:03:44, no resubscribe — everything after that was lost
   until the service restarted. iOS drops idle BLE links routinely.
2. **Backlog filtered by an 8 s timer instead of the ANCS PreExisting flag.**
   New alerts in the first 8 s after each (re)subscribe were silently
   marked seen; backlog arriving after 8 s showed as new.
3. **Renderer showed only the newest spool entry.** Two alerts inside one
   card period → the first was never seen on the wall.
4. **Removals ignored.** A call card stayed up after the call was answered.
5. **Adapter left discoverable + pairable with an accept-everything
   NoInputNoOutput agent** — any nearby device could bond.
6. Dedupe memory lived in `/tmp` (lost on reboot) and never expired.

## Test evidence (2026-12-07)

SIMULATED (no iPhone):
- `python3 tests/test_notification_beam.py` — 24/24 pass (bridge dedupe/filters/privacy/removal; renderer queue, call preemption, dismissal, no stale replay, legacy spool entries, malformed spool).
- `/opt/ancs4linux/venv/bin/python tests/test_ancs_reassembly.py` — 10/10 patched, 4/7 upstream.
- D-Bus end-to-end with `tests/fake_observer.py` (root, real observer stopped): message → wall, duplicate dropped, call → wall (green), removal → card down. Screenshots of the live projected UI via `grim` confirmed message card, call preempting it, message returning after call removal.
- `kill -9` of observer, advertising, bridge: each restarted by systemd within ~3 s.
- Full reboot: all services active + enabled, legacy listener stayed off, adapter not discoverable, reconnect advertising active, spatial_os back.

REAL iPhone (2026-12-07 20:29–20:49, LE bond, metadata from
`delivery_metrics.jsonl`; `tools/delivery_report.py --since-minutes 25`):

| Test | Result | iPhone -> Pi | Pi pipeline | Wall draw |
|---|---|---|---|---|
| LE pairing + ANCS subscription | PASS 20:29:16 | | | |
| Short text | PASS | 7.1 s | 260 ms | 167 ms |
| Long text (197-char preview, fragmented) | PASS | 4.0 s | 139 ms | 130 ms |
| Removal synced from iPhone | PASS (8 removals) | | | |
| Incoming call -> answered, card down | PASS | 0.5 s | 303 ms | 313 ms |
| Incoming call -> declined, card down | PASS after fix b55f3e3 | 0.6 s | 151 ms | 346 ms |
| Active-call card suppressed | PASS after fix cea5a0b | | | |
| iPhone BT off/on: reconnect + resubscribe | PASS: link back 55 s after drop (incl. ~30 s user wait), ATT +2 s, subscribed +4 s, no intervention | | | |
| Text after reconnect | PASS | 4.0 s | 244 ms | 25 ms |
| Call audio stays on iPhone | PASS (no BlueZ audio card; LE-only link) | | | |

Totals: 11 shown (4 calls, 7 messages), 0 lost, median iPhone->Pi 3.7 s
(max 7.1 s), median Pi pipeline 151 ms. iPhone->Pi includes iOS's own
delay before it emits the ANCS event.
Not yet covered on a real phone: Pi reboot with the LE bond, overnight
idle reconnects, quiet-hours behaviour, missed-call / voicemail category.

## Known limits / open items

- ancs4linux gives up a subscribe attempt after 120 s of failures until the
  next connect/property change (upstream TaskRestarter).
- Advertising daemon logs at DEBUG every 5 s (journal noise only).
- Card overlaps the clock area top-right (pre-existing layout).
- `status.json` `phone_connected` is not set for a device that first appears
  already connected (fresh pairing); cosmetic, metrics are correct.
