# Bluetooth reconnect: logger and Apple-compatible advertising — implementation plan

Branch `bt-reliability` (from `notification-beam-ancs` 6781b88). Independent of
V0.2.2 (`v0.2.2-proposed`) and of the UI (`ui-next`). **Nothing here is
installed.** The 24-hour baseline (V0.2.1, build 5ff110d, started 2026-12-08
08:11) runs unchanged; every step below starts only after it ends and with
approval. Background and hypotheses: `docs/BT_RELIABILITY_INVESTIGATION.md`.

## What is on this branch

| File | What it is |
|---|---|
| `tools/hci_link_logger.py` | Link-event logger (HCI monitor channel): disconnect reason codes, connection parameters, encryption, **and the advertising commands the kernel sends the controller** (interval in slots and ms, advertising on/off). No addresses, no notification data, no advertising data. `--selftest` passes on the Mac and the Pi. |
| `deploy/notification-beam/systemd/motibeam-hci-logger.service` | Runs it as `motibeam` with only CAP_NET_RAW, Nice=10, read-only system. |
| `deploy/notification-beam/ancs4linux-adv-apple.patch` | Incremental patch on top of the deployed `ancs4linux-motibeam.patch`: two-phase reconnect advertising. |
| `deploy/notification-beam/systemd/ancs4linux-advertising-adv.conf` | Drop-in that selects the advertising mode (and is the fast rollback switch). |
| `tools/reliability_report.py` | New lines: failed connection attempts, absence buckets against the target, effective controller advertising interval and on-time. |

## Exact-interval analysis (Apple QA1931)

Apple: advertise at **20 ms for at least 30 s**, then at exactly one of 152.5,
211.25, 318.75, 417.5, 546.25, 760, 852.5, 1022.5 or 1285 ms ("deviations
greatly increase discovery time").

What the stack can express, verified in source (BlueZ 5.82, kernel 6.12):

* The controller (BCM4345C0) has no LE extended advertising, so the kernel uses
  legacy LE Set Advertising Parameters: 16-bit intervals in **0.625 ms slots**.
  Every Apple value above is an exact number of slots (152.5 ms = 244).
* BlueZ's `LEAdvertisement1.MinInterval/MaxInterval` are **uint32
  milliseconds**, converted with `ms / 0.625` and **truncated** to slots.
  Only Apple values that are whole milliseconds *and* whole slots survive:
  **20 ms (32), 760 ms (1216), 1285 ms (2056)**.
* **152.5 ms cannot be expressed through D-Bus.** 152 ms becomes 243 slots
  (151.875 ms). 153 ms becomes 244 slots only by truncating 244.8, which is
  silent rounding; it is rejected. Neither is used.
* 152.5 ms is reachable **only** through the kernel default interval: an
  advert *without* interval properties uses `le_adv_min/max_interval`, which
  bluetoothd sets from `/etc/bluetooth/main.conf` `[LE]
  MinAdvertisementInterval` / `MaxAdvertisementInterval`. Those values are
  **slots**, so `244` is exactly 152.5 ms. This changes the default for every
  advert on the adapter and needs a bluetoothd restart, which drops the phone
  link once.
* The current 1280 ms is the kernel default (2048 slots, debugfs
  `adv_min_interval`/`adv_max_interval`). It is not an Apple value. The logger
  records the interval actually sent to the controller, so this is confirmed
  or corrected on the first drop after the logger is installed.

The patch refuses any interval that is not exact (`exact_slots()` raises at
start-up), so a typo cannot silently fall back to a rounded value.

## The advertising change (patch)

* When the bonded phone's GATT link goes down: register `/reconnect_fast`
  (**20 ms**, 32 slots) for **30 s**, then unregister it and register
  `/reconnect_slow` (**760 ms**, 1216 slots) until the phone is back.
* Only one advert is registered at a time (two would make BlueZ rotate
  between them and halve each rate). The slow advert is registered from the
  unregister callback.
* Each new drop starts with the fast phase again. On reconnect the advert is
  removed, as today.
* Same advert content as today (LocalName, ANCS solicitation): only the timing
  changes.
* Settings (drop-in): `MOTIBEAM_ADV_MODE=apple|default`,
  `MOTIBEAM_ADV_FAST_MS=20`, `MOTIBEAM_ADV_FAST_S=30`,
  `MOTIBEAM_ADV_SLOW_MS=760|1285|0`. `default` is today's behaviour exactly.
  `0` means "no interval property", i.e. the kernel default from `main.conf`
  (the 152.5 ms route).

Why 760 ms first: it is exact through the normal interface, changes nothing
else on the adapter, and needs no bluetoothd restart. 152.5 ms (main.conf) is
the faster option and is kept as a separate, later step; 1285 ms is the
low-power fallback if 760 ms shows a radio or Wi-Fi cost.

**Verified offline (Pi, ancs4linux venv, mocks only, no D-Bus):** the exported
D-Bus interface keeps all original properties and adds `MinInterval` /
`MaxInterval` (`u`); phase sequence fast → (30 s) → unregister fast, register
slow → reconnect removes it → next drop starts fast again; never two adverts at
once; 152, 153 and 1280 are refused; `default` mode and `SLOW_MS=0` select the
old `/reconnect` advert. The patch applies cleanly to the deployed base
(a428bbd + ancs4linux-motibeam.patch). **Not yet tested against the real
adapter or a real iPhone.**

## Implementation sequence (each step after approval)

Results of each phase are reported separately with
`reliability_report.py --since … --until …`; phases do not overlap.

0. **Baseline ends** (about 2026-12-09 08:12). Archive evidence, produce the
   24 h report. No change before this.
1. **Logger only** (at least 12 h). Install the logger; nothing else changes.
   This measures reason codes and confirms the effective advertising interval
   (expected 1280 ms) under the current behaviour.
   ```
   sudo install -D -m644 tools/hci_link_logger.py /opt/motibeam/hci_link_logger.py
   sudo cp deploy/notification-beam/systemd/motibeam-hci-logger.service /etc/systemd/system/
   sudo systemctl daemon-reload && sudo systemctl enable --now motibeam-hci-logger
   ```
2. **Advertising change: 20 ms → 760 ms** (at least 12 h, ideally 24 h).
   Backup first, then install from the tested worktree on the Pi
   (`~/wt-ancs4linux-adv`, branch `motibeam-adv-apple`), restart only the
   advertising daemon (the observer and bridge keep running; restarting the
   advertiser does not touch an up link).
   ```
   sudo tar czf ~/backups/ancs4linux-site-$(date +%Y%m%d-%H%M).tgz -C /opt/ancs4linux/venv/lib/python3.13/site-packages ancs4linux
   git -C ~/wt-ancs4linux-adv checkout -q motibeam-adv-apple
   sudo /opt/ancs4linux/venv/bin/python -m pip install -q --no-deps --upgrade ~/wt-ancs4linux-adv
   sudo install -D -m644 deploy/notification-beam/systemd/ancs4linux-advertising-adv.conf \
     /etc/systemd/system/ancs4linux-advertising.service.d/adv.conf
   sudo systemctl daemon-reload && sudo systemctl restart ancs4linux-advertising
   ```
   Check: journal shows `reconnect advert: 20 ms for 30 s, then 760 ms`; on the
   next drop the logger shows 32/32 slots, then 1216/1216 slots.
3. **Optional: 152.5 ms** (only if step 2 helps but absences are still over
   the target). Back up `main.conf`; set `[LE] MinAdvertisementInterval=244`,
   `MaxAdvertisementInterval=244`; set `MOTIBEAM_ADV_SLOW_MS=0`; restart
   bluetoothd once (drops the link; the phone must reconnect); verify 244/244
   slots in the logger and debugfs.
4. Later, only if measurements support it (each a separate phase): connection
   parameters, battery plugin, Wi-Fi coexistence. Supervision timeout, the
   battery plugin and Wi-Fi are **not** changed without data.

## Measurements per phase

| Measure | Source |
|---|---|
| Disconnect frequency | `bt_disconnected` (report, spontaneous vs deliberate) |
| Disconnect reason codes | logger `disconnect.reason_name`, joined ±5 s |
| Reconnection latency | `down_for_s` distribution; absence buckets < 1 min / 1–10 min / > 10 min |
| Notification availability | time-weighted ANCS-subscribed %, connect → subscribed latency |
| Failed connection attempts | connect dropped within 15 s without ANCS subscribing |
| Dashboard synchronisation | connect → sync complete, complete vs incomplete syncs |
| CPU and radio impact | health samples (CPU, RSS per unit); logger advertising on-time %; Wi-Fi signal and throughput spot check during the fast phase |

Success target (from the investigation): median absence under 1 minute and no
absence over 10 minutes, with no rise in failed attempts or Wi-Fi problems.

## Rollback

| What | Fast | Full |
|---|---|---|
| Advertising change | Set `MOTIBEAM_ADV_MODE=default` in the drop-in, `daemon-reload`, restart `ancs4linux-advertising`: identical to today's behaviour. | `sudo rm /etc/systemd/system/ancs4linux-advertising.service.d/adv.conf`; `git -C ~/wt-ancs4linux-adv checkout motibeam-base-5ff110d`; `sudo …/pip install --no-deps --upgrade ~/wt-ancs4linux-adv`; restart `ancs4linux-advertising` (or untar the site-packages backup). |
| main.conf (step 3) | Restore the backup, restart bluetoothd. | Same. |
| Logger | `sudo systemctl disable --now motibeam-hci-logger` | Also remove the unit and `/opt/motibeam/hci_link_logger.py`. |

None of these touches the bond, pairing, the observer, the bridge or the wall UI.

## Risks

* 20 ms advertising for 30 s per drop raises radio activity on a chip shared
  with Wi-Fi (BCM4345C0). Bounded (30 s per drop) and measured; 1285 ms is the
  fallback for the slow phase.
* The advertising change alone may not fix drops the phone initiates
  (Low Power Mode, phone in a pocket, iOS background policy). The logger's
  reason codes separate phone-initiated (0x13) from timeouts (0x08).
* Untested against real hardware until step 2; first real result is the next
  natural drop.
