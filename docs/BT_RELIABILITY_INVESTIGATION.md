# Bluetooth reliability investigation (read-only, 12-08)

Scope: why the phone link drops and why some absences last 25-30 minutes.
Method: existing logs only (bridge metrics, observer, advertising and
bluetoothd journals, kernel log, Wi-Fi state, debugfs read-outs) plus
published guidance. **Nothing on the Pi was changed**; build 5ff110d and the
24 h baseline are untouched. No addresses or message content below.

## Evidence

### 1. The Pi re-advertises promptly and continuously (REAL)
The advertising daemon's `ReconnectAdvertiser` checks every 5 s and puts a
connectable advert up whenever the bonded phone's GATT link is down. Journal
times: the advert came up 3-5 s after every drop and stayed up until the
phone returned (e.g. 08:38:12 -> 09:08:12 and 07:06:18 -> 07:36:28 without a
gap). The long absences are therefore the phone not connecting to a Pi that
was advertising the whole time.

### 2. The reconnect advert uses a slow, non-Apple interval (REAL)
`AdvertisementData` sets no `MinInterval`/`MaxInterval`, so the kernel's
default applies: `adv_min_interval = adv_max_interval = 2048` slots =
**1280 ms** (debugfs). Apple's guidance for peripherals ([QA1931]): advertise
at **20 ms for at least 30 s**, then use exactly one of 152.5, 211.25, 318.75,
417.5, 546.25, 760, 852.5, 1022.5 or 1285 ms. Apple says that small deviations
from these values can greatly increase the time to discovery. 1280 ms is
neither the fast phase nor on the list, and iOS scans with low duty cycles
when the phone is idle or the screen is off.
**Assessment: the most likely cause of the long (minutes to 30 min) absences.
High plausibility, not yet proven.**

### 3. Some reconnects fail within seconds (REAL)
09:03:14-09:03:19, 10:13:05-10:13:09 and 10:24:42-10:24:52: the phone
connected but dropped before services resolved (the advert never went down).
At 09:03:19 bluetoothd logged a failed write to the phone's Battery Service
(BlueZ's battery client plugin, which MotiBeam does not use). That is the only
such error since boot, so the link between the two is unproven. The reason codes
are not recorded (bluetoothd logs reasons only in debug mode).

### 4. Drops cluster with phone use, not with the Pi (REAL)
* Overnight 21:50 -> 05:15: no drop for 7.4 h.
* Since boot: no kernel Bluetooth, UART or firmware errors; no undervoltage or
  throttling (`get_throttled=0x0`); no service restarts during the baseline.
* SSH/Wi-Fi traffic: 3 of 7 drops since 06:50 had an SSH login within 30 s,
  about chance for that busy period, and the 05:15-05:56 drops had none.
  Not supported.
* Wi-Fi: 5 GHz, power save off; `bgscan simple:30:-65:300` is scanning about
  every 5 min (scan-cache ages 10:23:09, 10:28:13), so it is on the long
  interval. The drops do not line up with the scans. Not supported as a main cause.

### 5. Published reports for the same chip (offline)
The Pi 4's CYW43455 shares one antenna between Wi-Fi and Bluetooth. Reports
describe BLE links ending with reason 0x08 (connection timeout) under Wi-Fi
load, and coexistence tuning in firmware/nvram ([kernel 208637], [Infineon],
[raspberrypi/linux 3689]). This is consistent with but not shown by our data;
the logger will tell.

## Hypotheses, ranked

| # | Hypothesis | Explains | Evidence | Test after the baseline |
|---|---|---|---|---|
| H1 | Slow, non-Apple advertising interval delays iOS rediscovery | long absences | strong circumstantial | fast 20 ms advert for 30 s, then exactly 152.5 ms; compare reconnect-time distribution |
| H2 | Supervision timeouts (range, body, shared radio) end the link | the drops | plausible, unmeasured | logger: reason 0x08 vs 0x13 (phone ended it), connection interval and timeout |
| H3 | Reconnects fail during security / GATT setup | 5-10 s connects | 3 events | logger reasons on those; then test with BlueZ's unused battery plugin disabled |
| H4 | Phone-side behaviour (Low Power Mode, Bluetooth toggles, distance) | some absences | 07:06 coincided with settings | check the test phone's settings (founder's phone); note phone location in physical tests |

## Plan after the baseline (one change at a time, each reversible)

1. **Install the HCI link logger** (prepared on `v0.2.2-proposed`): reason
   codes, connection interval, latency and supervision timeout for every
   connect, update and drop. No behaviour change. Run for at least 12 h.
2. **Advertising interval (H1)**: ancs4linux patch to give the reconnect
   advert `MinInterval = MaxInterval = 20 ms` for 30 s after a drop, then
   152.5 ms exactly. Revert by restoring the current patch. The Pi is mains
   powered, so the power cost doesn't matter. Measure the time from drop to
   reconnect.
3. **Connection parameters (H2)**, only if the logger shows timeouts with a
   short supervision timeout: request Apple-compliant parameters after
   connect (e.g. interval 30-45 ms, latency 0, supervision timeout 6 s:
   45 ms x 1 x 3 < 6 s; 2 s <= 6 s <= 6 s). iOS may refuse or override this
   ([Apple forums 822187]); the logger shows the result.
4. **BlueZ battery client plugin (H3)**, only if failed reconnects show a
   matching reason: start bluetoothd with `--noplugin=battery` (a drop-in,
   reversible). MotiBeam does not use the phone's battery level.
5. **Coexistence**: keep Wi-Fi on 5 GHz and power save off. If 0x08 dominates
   while Wi-Fi is busy, evaluate the Raspberry Pi coexistence firmware/nvram
   settings, or Ethernet for the pilot install.

Success measure for the pilot: spontaneous-drop absences with a median
under 1 min and none over 10 min while the phone is in the home.

[QA1931]: https://developer.apple.com/library/archive/qa/qa1931/_index.html
[kernel 208637]: https://bugzilla.kernel.org/show_bug.cgi?id=208637
[Infineon]: https://community.infineon.com/t5/Other-Technologies-General/Bluetooth-disconnection-when-using-Wi-Fi-on-bcm43430/m-p/404020
[raspberrypi/linux 3689]: https://github.com/raspberrypi/linux/issues/3689
[Apple forums 822187]: https://developer.apple.com/forums/thread/822187
