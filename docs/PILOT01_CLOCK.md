# Pilot 01: correct time after a power cut, without the participant's Wi-Fi

## Why it matters

The wall clock, quiet hours (22:00–07:00, calls excepted), "Latest 9:32 AM" times and the evaluation logs all use the Pi's clock. Notifications themselves do not depend on it, because the phone sends them as they happen.

## What the Pi 5 already does (checked on the Pi 5, 2026-12-08, read-only)

| Fact | Evidence |
|---|---|
| The Pi 5 has a built-in real-time clock (`rpi-rtc`, `rtc0`) | `/sys/class/rtc/rtc0/name` |
| At boot the kernel sets the system clock from it | `CONFIG_RTC_HCTOSYS=y`; boot log line "setting system clock to …" |
| While the clock is network-synchronised, the kernel writes it back to the RTC every ~11 minutes | `CONFIG_RTC_SYSTOHC=y`, `NTPSynchronized=yes` |
| RTC and system time agree | 0 s apart |
| No battery charging configured | `charging_voltage` 0 |

**Without a battery**, the RTC keeps time across a reboot, but **not** across a power cut. After an outage with no network, the clock would come back wrong.

## Recommended solution: official Raspberry Pi RTC battery

- **Part:** the official rechargeable lithium-manganese coin cell with a pre-fitted JST plug. It plugs into the **J5 (BAT)** connector, next to the USB-C power connector. The owner is handling procurement; nothing has been ordered by this work.
- **Charging:** off by default. `install_pilot.sh --rtc-battery` adds `dtparam=rtc_bbat_vchg=3000000` to `/boot/firmware/config.txt`, backing up the old file first. **Only with the rechargeable cell.** Raspberry Pi advises against primary (non-rechargeable) cells and lithium-ion cells.
- **Retention:** Raspberry Pi gives retention in months when the unit is unpowered. A wall unit is normally powered, so the cell recharges.
- **Setting the time:** the RTC takes the correct time automatically while the unit is on a network: at the bench, and on the phone's hotspot or a visitor network during installation. After that, no network is needed.
- **Drift with no network ever:** the RTC crystal is not temperature-compensated. Expect a few seconds to about a minute per month; this is an estimate, not measured. Re-sync at each service visit, e.g. 2 minutes on a phone hotspot. `pilot_verify` shows whether the clock is network-synchronised.

**Acceptance** (`pilot_verify.py --expect-rtc-battery`, FAIL-level):
- charging voltage is 3.0 V;
- RTC within 120 s of system time.

**Bench test before handover:**
1. Sync on the network.
2. Disconnect the network and power for 10 minutes.
3. Power on with no network.
4. The wall clock must be correct, and `dmesg` shows "setting system clock".

## Alternatives considered

| Option | Verdict |
|---|---|
| No battery; rely on the participant's Wi-Fi | Rejected: the requirement is no dependence on home Wi-Fi |
| `fake-hwclock` (saves the time at shutdown) | Not enough: after a power cut the clock restarts from the last saved time, which is behind by the length of the outage |
| Time from the iPhone over Bluetooth (the Current Time Service iOS offers to bonded accessories) | Possible later, with no hardware. But it is new Bluetooth code in the notification path; evaluate after the pilot |
| GPS or cellular time | Extra hardware and indoor reception problems; not needed |
