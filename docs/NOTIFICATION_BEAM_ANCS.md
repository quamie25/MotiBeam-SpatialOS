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
**It does not unpair the phone.** The existing bond is reused.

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
3. **OPEN: iPhone sends no live ANCS events over the classic (BR/EDR) link.**
   With subscription and ATT up, two real texts produced zero HCI packets,
   and a re-subscribe was rejected with ATT error 0x0E. Only the one-off
   pre-existing dump arrives. The current bond is a classic/dual-mode bond
   that the iPhone always reconnects over BR/EDR; with the Pi forced
   LE-only, the iPhone made no LE connection attempt (reverted).
   Proposed fix: fresh LE-only pairing (needs approval: forget on iPhone +
   `bluetoothctl remove`), with the controller persistently LE-only
   (`ControllerMode = le` in `/etc/bluetooth/main.conf`).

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
- `python3 tests/test_notification_beam.py` — 19/19 pass (bridge dedupe/filters/privacy/removal; renderer queue, call preemption, dismissal, no stale replay, legacy spool entries, malformed spool).
- `/opt/ancs4linux/venv/bin/python tests/test_ancs_reassembly.py` — 7/7 patched, 4/7 upstream.
- D-Bus end-to-end with `tests/fake_observer.py` (root, real observer stopped): message → wall, duplicate dropped, call → wall (green), removal → card down. Screenshots of the live projected UI via `grim` confirmed message card, call preempting it, message returning after call removal.
- `kill -9` of observer, advertising, bridge: each restarted by systemd within ~3 s.
- Full reboot: all services active + enabled, legacy listener stayed off, adapter not discoverable, reconnect advertising active, spatial_os back.

REAL iPhone: see the "Real iPhone validation" section of the session
report / next commit. Not claimed here until observed.

## Known limits / open items

- ancs4linux gives up a subscribe attempt after 120 s of failures until the
  next connect/property change (upstream TaskRestarter).
- Advertising daemon logs at DEBUG every 5 s (journal noise only).
- Card overlaps the clock area top-right (pre-existing layout).
