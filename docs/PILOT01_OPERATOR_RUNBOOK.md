# Pilot 01 operator runbook: Pi 5 fresh install (MB-P001)

One page to follow in order. It assumes release P01-RC3 (git tag `p01-rc3`); full commit ids are in [PILOT01_RELEASE_MANIFEST.md](PILOT01_RELEASE_MANIFEST.md).

Mark every step done, with time.
- **You** = steps that need your hands.
- **Mac** = commands Claude can run or you can paste.

**Rules for the whole day:**
- The Pi 4 schedule comes first: baseline report, privacy export, privacy deploy, verification, logger-only stage. Nothing here touches the Pi 4.
- The original 128 GB card is never written, formatted or "repaired".
- Credentials are typed by you, only into Imager or a password manager, never into chat or the repository.

## 0. Prepared on 12-08 (no storage touched)

| Item | State |
|---|---|
| Release P01-RC3: installer, accessibility interface, residential notification build, audible service | Branch `pilot01/rc3-integrated`, tag `p01-rc3`; sandbox install 0 FAIL |
| SSH public key for Imager | `~/.ssh/id_ed25519.pub` (ED25519) on the Mac |
| Raspberry Pi Imager | **Not installed on the Mac.** Install in step 3 |
| Pre-install checks | `deploy/pi5/precheck.sh` (read-only). Run on the old card on 12-08: it correctly flagged it as the original card. Run it with `ssh -t` (or on the Pi): the Bluetooth bond check asks for the sudo password. Proceed only after it ends `PRECHECK COMPLETE`; `PRECHECK INCOMPLETE` / `UNABLE TO VERIFY` means the bonds were not checked |
| Sandboxed audio playback to the S330 | Tested on the Pi 5 on 12-08 through PipeWire; from 12-09 playback is ALSA `sysdefault:CARD=S330` (see the manifest's bench amendment) |

## 1. Shopping (You)

- **Raspberry Pi 5 Active Cooler** (official).
- **128 GB microSD, A2 class**, from a known brand. Keep the receipt.
- **Raspberry Pi RTC battery** (official, rechargeable, JST plug). Not a CR2032.

## 2. Preserve the original card (You, about 10 min)

1. Mac: `ssh motibeam@192.168.1.156 'sudo shutdown -h now'`. Wait for the green LED to stop flashing (about 20 s), then unplug the power.
2. Take the microSD card out of the Pi 5. Do not insert it into the Mac: macOS may offer to "initialise" it.
3. Put it in an anti-static bag or the new card's case. Label it **"MB Pi 5 ORIGINAL - rollback - do not erase - 12-09"**. Photo, then store it away from the new card.
4. Write the time in the release record (manifest, last table).

## 3. Mac preparation (You, about 10 min)

1. Install Raspberry Pi Imager from raspberrypi.com/software, or `brew install --cask raspberry-pi-imager`. It is a download, so it needs your OK.
2. Check the SSH key: `ssh-keygen -lf ~/.ssh/id_ed25519.pub` shows "ED25519".
3. Choose and store, in your password manager:
   - the `motibeam` password for MB-P001 (new, not reused);
   - the bench Wi-Fi.

## 4. Hardware fitting (You, about 15 min, power off)

1. **Active Cooler:**
   - peel the thermal pad films;
   - push both spring pins through the board holes until they click;
   - plug the fan cable into the **FAN** connector (4-pin, between the USB ports and the board edge).
2. **RTC battery:** plug into **J5 (BAT)** next to the USB-C power connector; stick the pad to the cooler or the case.
3. Peripherals:
   - projector on the HDMI port **next to USB-C** (HDMI-A-1);
   - S330 USB;
   - Telink remote dongle.

## 5. Flash the new card (You, Imager, about 15 min)

**Check the target three times:**
- it must be the new 128 GB card;
- it must not be the Mac's disk or any other drive;
- the original card must not be in any reader.

| Imager choice | Value |
|---|---|
| Device | Raspberry Pi 5 |
| Operating system | **Raspberry Pi OS (64-bit)**, the recommended desktop image (Debian 13 "trixie"). Not Lite, not Full, not Legacy |
| Storage | the new 128 GB card |
| Hostname | `mb-p001` |
| Username / password | `motibeam` / the new password |
| Wi-Fi | bench SSID and password; country US |
| Locale | America/Chicago, keyboard us |
| SSH | **Enable**, "Allow public-key authentication only", key from `~/.ssh/id_ed25519.pub` |
| Raspberry Pi Connect | off |
| Telemetry | off |

Eject, insert the card in the Pi 5, power on. First boot takes about 3 minutes; the desktop appears on the projector.

## 6. First login and update (Mac)

```bash
ssh-keygen -R mb-p001.local; ssh motibeam@mb-p001.local 'id -u; hostname'
```
Expected: `1000` and `mb-p001`.

```bash
ssh motibeam@mb-p001.local 'sudo apt update && sudo apt full-upgrade -y && sudo reboot'
```

## 7. Pre-install check (Mac)

```bash
ssh -t motibeam@mb-p001.local 'git clone -q https://github.com/quamie25/MotiBeam-SpatialOS.git ~/install && cd ~/install && git checkout -q p01-rc3 && git rev-parse HEAD && bash deploy/pi5/precheck.sh'
```

Expected:
- the printed commit equals the RC3 id in the manifest and the release report;
- every line OK except "packages the installer will add";
- Active Cooler connected, S330 present, display connected, first boot 0 days ago;
- write down the serial's last 4 characters.

## 8. Install (You type the confirmation, about 20 min)

```bash
ssh -t motibeam@mb-p001.local 'cd ~/install && sudo deploy/pi5/install_pilot.sh --wall-commit $(git rev-parse HEAD) --beam residential --interface accessibility --display native --rtc-battery --with-audible --with-speech'
```

- When asked, type `FRESH-` plus the last 4 serial characters shown.
- Expected ending: **INSTALL OK**. Any FAIL line: stop and send the output.
- For the comparison evaluation instead, use `--beam baseline --interface spatial` (manifest: bench evaluation build).

## 9. Reboot and binding acceptance (Mac)

```bash
ssh motibeam@mb-p001.local 'sudo reboot'
```

Wait 2 minutes, then:

```bash
ssh motibeam@mb-p001.local 'sudo python3 -I /opt/motibeam/wall/tools/pilot_verify.py --post-reboot --display native --expect-rtc-battery --allow-audible --play-test'
```

Expected: no FAIL. The Bluetooth identity comparison with the Pi 4 is a separate check, `--compare-bt-with`, run later.

## 10. Cooler, RTC and S330 by hand

1. **Cooler:** run 3 minutes of load, then read the fan:
   ```bash
   ssh motibeam@mb-p001.local 'timeout 180 sh -c "for i in 1 2 3 4; do (while :; do :; done) & done; wait"; vcgencmd measure_temp; cat /sys/class/hwmon/hwmon*/fan1_input'
   ```
   Expected: fan above 0 rpm, temperature below 75 °C, `vcgencmd get_throttled` = 0x0.
2. **RTC:**
   ```bash
   ssh motibeam@mb-p001.local 'grep . /sys/class/rtc/rtc0/charging_voltage; sudo dmesg | grep "setting system clock"'
   ```
   Expected: 3000000. The power-cut test (checklist D) is done before the 24 h evaluation. Network time is switched off rather than Wi-Fi, so SSH still works and nothing can correct the clock before it is read:
   1. `sudo timedatectl set-ntp false`, then `sudo poweroff`; unplug when the green LED stops.
   2. Leave it unplugged for 10 minutes.
   3. Power on. Before anything else: `timedatectl show -p NTPSynchronized --value` must be `no`, the kernel log must show the clock set from the RTC, and the Pi's `date +%s` must match the Mac's within a few seconds.
   4. `sudo timedatectl set-ntp true`.
3. **S330 sound:** run each, listening from the seat:
   ```bash
   ssh motibeam@mb-p001.local 'python3 -I /opt/motibeam/wall/motibeam_audible.py --demo tone'
   ```
   ```bash
   ssh motibeam@mb-p001.local 'python3 -I /opt/motibeam/wall/motibeam_audible.py --demo generic'
   ```
   - **You:** each alert is heard. The voice is understandable at the volume used.
   - The S330 microphone indicator never lights. The microphone stays blocked (verified in step 9).
   - Repeat the microphone checks after a desktop logout and login at the Pi, and after unplugging and reconnecting the S330:
     ```bash
     ssh -t motibeam@mb-p001.local 'sudo python3 -I /opt/motibeam/wall/tools/pilot_verify.py --audio-only'
     ```
     Every line must be PASS, including "unprivileged record attempt reads zero samples".
4. **Display:** from the seating position, the three tiles and the clock are readable. Photo for checklist D. If the text is too small, re-run step 8 with `--display 720p`.

## 11. Not before 12-10 morning: phone tests

The Pi 4 logger-only stage runs at least 12 hours after the 12-09 deploy. Only after that:
1. On the Pi 4: `pi4_bt_isolation.sh isolate`.
2. Pair your phone to MB-P001 (`pairing_session.sh open`, then `close`).
3. Run the checklist E scenarios.
4. Start the 24 h evaluation.

The audible mode for the evaluation (silent, tone or generic) is your decision. Changing it after step 9 changes the config, so record a fresh install record or note it.

## If something goes wrong

| Problem | Action |
|---|---|
| Any FAIL in steps 8–9 | Stop; send the output; the unit is not accepted |
| Need to go back | Power off, put the original card back: the unit is exactly as on 12-08 |
| Imager shows the wrong drive | Cancel; remove every other card or USB drive; start again |
