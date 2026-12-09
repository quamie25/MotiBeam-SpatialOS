# Pilot 01 installation on the Raspberry Pi 5

Branch `pilot01/pi5-install`. **Prepared offline, not run on hardware yet.**

> **Release P01-RC3 (tag `p01-rc3`).** Step-by-step for the operator: [PILOT01_OPERATOR_RUNBOOK.md](PILOT01_OPERATOR_RUNBOOK.md).
> - Builds, commits and install commands: [PILOT01_RELEASE_MANIFEST.md](PILOT01_RELEASE_MANIFEST.md).
> - Acceptance: [PILOT01_ACCEPTANCE_CHECKLIST.md](PILOT01_ACCEPTANCE_CHECKLIST.md).
> - Clock: [PILOT01_CLOCK.md](PILOT01_CLOCK.md).
> - Pilot cards and dashboard are **counts only**.
> - The installer requires a clean checkout at the reviewed full commit, `--beam baseline|residential`, and a typed fresh-card confirmation.
> - The binding acceptance run is `pilot_verify.py --post-reboot`. The installer has been rehearsed in a sandbox: fake Pi 5 root, stubbed system commands, the real upstream ancs4linux, 44 checks, three refusal cases.

**Unit roles** (owner, 12-08):
- **Pi 4:** permanent development and demonstration unit, paired with the founder's personal iPhone.
- **Pi 5:** Pilot 01 accessibility installation for the participant.
- The participant has not received equipment and has never paired a phone with either unit.
- Both units stay independently operational.

**Never copied to the pilot:** Bluetooth bonds, SSH keys, credentials, notification history, founder data. The installer refuses a card that already has a bond.

## 0. Before the hardware arrives (done)

| Item | File |
|---|---|
| Installer | `deploy/pi5/install_pilot.sh` |
| Pins | `deploy/pi5/pins.env`: wall commit (set at release), Notification Beam build `5ff110d` (same as the Pi 4 baseline), ancs4linux `a428bbd` + MotiBeam patch, exact pip versions in `ancs4linux-requirements.txt`, apt reference versions |
| Accessibility config | `deploy/pi5/config/notification_beam.pilot.json` |
| Wall unit (the only launcher) | `deploy/pi5/systemd/motibeam-wall.service` + `motibeam-wall.service.d/{90-privacy,91-pi5-audio}.conf` |
| S330 capture block | `deploy/pi5/udev/72-motibeam-s330-no-capture.rules`. Syntax checked on the Pi 5 with `udevadm verify` (pass), not installed |
| S330 by name, output only | ALSA `sysdefault:CARD=S330` (wall drop-in and audible backend); `deploy/pi5/wireplumber/80-motibeam-s330-output-only.conf` disables input nodes, plus `90-motibeam-no-bt-audio.conf` |
| Acceptance checks | `tools/pilot_verify.py` and `tools/device_audit.py --repo /opt/motibeam/wall --unit motibeam-wall.service` (now checks a release manifest) |
| Pairing window | `deploy/pi5/pairing_session.sh open|close|status` |
| Same-phone test helper (runs on the Pi 4) | `deploy/pi5/pi4_bt_isolation.sh isolate|restore|status` |
| Handover reset (dry run by default) | `deploy/pi5/reset_for_handover.sh` |
| Sandbox rehearsal | `bash tests/sandbox/run_pi5_install_sandbox.sh` |
| Wall audio selection test | `python3 -m unittest tests.test_audio_device` (mutation-checked against the old code) |

**Wall code change**, the only one: `MOTIBEAM_AUDIO_DEVICE`.
- When unset, the wall keeps `hw:2,0`, so the Pi 4 is unchanged.
- On the Pi 5 the drop-in sets it to `sysdefault:CARD=S330`: ALSA output on the S330 chosen by card id (plug over dmix). Not PipeWire: PipeWire skips the S330 because its capture node is locked. The ALSA card number is never used.
- The existing 19 + 4 wall tests still pass.

## 1. Requirements

| # | Requirement | How | State |
|---|---|---|---|
| 1 | Complete automated installation | `install_pilot.sh`, 11 idempotent steps | Sandbox PASS; hardware pending |
| 2 | Version-controlled accessibility config | `config/notification_beam.pilot.json`: wall cards and dashboard counts only, voice/presence/weather/CircleBeam v2 off, audible silent | Done |
| 3 | Single systemd startup | `motibeam-wall.service` (system unit, `graphical.target`); code root-owned in `/opt/motibeam/wall` with a SHA-256 `RELEASE` manifest | Sandbox PASS |
| 4 | No duplicate startup | Installer moves any desktop autostart entry aside and disables the legacy units. `pilot_verify` FAILs unless exactly one wall process and no other launcher exist | Sandbox PASS (launcher moved aside); process count on hardware |
| 5 | Native 1080p, subject to validation | Default `--display native`: EDID-preferred 1920×1080 on the SGD SX8, any `video=` override removed. `--display 720p` forces 1280×720. `pilot_verify` checks the current mode; legibility is checked by eye | Prepared; **visual validation on hardware** |
| 6 | S330 identified by name | ALSA card id `S330`; wall and audible use `sysdefault:CARD=S330`. `pilot_verify` checks that the name is listed by `aplay -L` and that the S330 is absent from PipeWire | Bench 12-09 |
| 7 | Capture restricted, playback kept | Layer 1: udev makes the S330 **capture** node root-only (mode 0000, no group, `uaccess` tag removed, assigned to a seat that never exists so no desktop ACL is granted at boot, login or replug, earlier ACLs cleared); playback nodes untouched. Layer 2: WirePlumber disables input nodes. Layer 3: the S330's mute button | Bench 12-09 |
| 8 | Unprivileged apps cannot record | `pilot_verify`: mode, owner and ACL of every S330 capture node. **Only if** those show it closed, an `open()` as `motibeam` must return EACCES, and only then an `arecord` as `motibeam` must be refused with zero bytes read. Also: no process holds a capture device; S330 absent from PipeWire. `--audio-only` repeats this after a login and a replug | Bench 12-09 |
| 9 | Bluetooth identity | `pilot_verify`: controller address ≠ the chip's boot default; `--compare-bt-with motibeam@192.168.1.203` reports only same/different. Addresses are never printed or stored | **Checked 12-08 on the current Pi 5 card: unique, and different from the Pi 4.** Re-check after install |
| 10 | Notification Beam | ancs4linux (pinned and patched; patch markers asserted), bridge and health timer from `5ff110d`, LE-only controller, not pairable outside a window, Bluetooth audio profiles off | Sandbox PASS; hardware |
| 11 | Accessibility dashboard | `dashboard_enabled: true`, counts only, cards `title`. Rendered by `notification_cards.py` in the wall commit | Config done; on-screen check on hardware |
| 12 | Optional audible notifications | Separate candidate `audible/pilot-integration`: a service that follows the bridge's metadata log. Tones and generic phrases only, never names; no network or device access; the bridge is unchanged. `--with-audible` (that wall commit) installs it; it stays idle while `audio_mode` is silent. Spoken phrases need `espeak-ng` (approval pending), otherwise tones | Candidate |
| 13 | Legacy CircleBeam and unneeded services off | Presence off by config and drop-in; no stray code on a fresh card. `remote_access.sh apply remote` + `apply unused` (state saved for rollback). `pilot_verify` FAILs on any 5555/5900/111 listener or legacy connection | Sandbox PASS |
| 14 | Independent 24 h evaluation | §4 | Procedure ready |
| 15 | Install and rollback docs | This file | Done |

## 2. Install day

1. **Original card.**
   - Shut the Pi 5 down.
   - Remove the 128 GB card, label it "Pi 5 original, rollback, do not erase", and store it.
   - Fit the Active Cooler.
2. **Flash the new card** (owner, Raspberry Pi Imager): Raspberry Pi OS 64-bit **with desktop** (trixie).
   - User `motibeam`.
   - The Mac's SSH public key.
   - A new hostname, for example `motibeam-pilot01`.
   - Wi-Fi typed by the owner.
3. **First boot.** `sudo apt update && sudo apt full-upgrade`, reboot. Check that `id -u motibeam` prints 1000.
4. **Release.**
   - The owner reviews `pilot01/pi5-install`. Its reviewed commit becomes `WALL_COMMIT`.
   - On the Pi 5: `git clone https://github.com/quamie25/MotiBeam-SpatialOS.git ~/install && cd ~/install && git checkout <REVIEWED_COMMIT>`.
5. **Install:**
   ```bash
   sudo deploy/pi5/install_pilot.sh --wall-commit <REVIEWED_FULL_COMMIT> --beam baseline --display native --rtc-battery
   ```
   It finishes by running `pilot_verify.py` and `device_audit.py`. "INSTALL OK" means no FAIL line.
6. **Reboot**, so the display mode, udev and WirePlumber rules apply from boot. Then:
   ```bash
   sudo python3 -I /opt/motibeam/wall/tools/pilot_verify.py --post-reboot --display native --expect-rtc-battery --compare-bt-with motibeam@192.168.1.203 --play-test
   ```
   - `--play-test` plays one short tone. Confirm that it is heard from the S330.
   - `--compare-bt-with` needs SSH from the Pi 5 to the Pi 4. Without it, leave the option out; the identity check against the chip default still runs.
7. **Display validation**, from the seating position:
   - home grid, a test card and the dashboard counts are readable;
   - the clock is not clipped.
   - If text is too small at 1080p, re-run the installer with `--display 720p` and reboot.
8. **Thermal.** After 30 minutes of wall activity: `vcgencmd measure_temp` below 75 °C and `get_throttled` = 0x0.

## 3. Bench pairing with the founder's test iPhone

This runs only after the Pi 4's 24 h baseline and logger-only stage. Steps 1 and 5 run on the Pi 4; steps 2–4 run on the Pi 5.

1. On the Pi 4: `deploy/pi5/pi4_bt_isolation.sh isolate`.
   - This stops the Pi 4's Bluetooth for the test window only. The bond is kept and Bluetooth is still enabled at boot.
   - Add the window to `docs/test_annotations.json`.
2. On the Pi 5: `sudo deploy/pi5/pairing_session.sh open`.
3. On the iPhone: Settings › Bluetooth › **MotiBeam Pilot 01** › Pair › **Allow** notifications.
4. On the Pi 5: `sudo deploy/pi5/pairing_session.sh close`. Check that `delivery_metrics.jsonl` shows `ancs_subscribed`, and that a test text appears with generic wording only (no sender, no text).
5. When the Pi 5 tests are done, on the Pi 4: `deploy/pi5/pi4_bt_isolation.sh restore`.

A second test iPhone would remove the need to isolate the Pi 4.

## 4. Independent 24 h evaluation (Pi 5)

All commands below run on the Pi 5.

1. Start: `date +%s > ~/.local/state/motibeam/eval24_start`. Health snapshots run every 5 minutes from the installed timer.
2. The phone stays with the founder as in normal use: real notifications plus the scripted physical scenarios from `ENGINEERING_STATUS.md`. Away periods are noted in `docs/test_annotations.json`.
3. Report:
   ```bash
   python3 /opt/motibeam/tools/reliability_report.py --since $(cat ~/.local/state/motibeam/eval24_start) --out ~/RELIABILITY_pi5.md
   ```
   Then make the privacy-safe export (`/opt/motibeam/tools/privacy_safe_export.py`, gate PASS) before anything leaves the unit. Compare with the Pi 4 baseline report.
4. The Pi 4 stays isolated for the same 24 h. Restore it afterwards.

**Pass criteria:** same as the Pi 4 baseline:
- link availability;
- every notification delivered or accounted for;
- automatic reconnect after the phone moves away and returns;
- no service restarts;
- no FAIL in `pilot_verify` at the start and end.

## 5. Handover

1. Dry run, then with owner approval: `sudo deploy/pi5/reset_for_handover.sh --apply`. It removes:
   - the founder's bond;
   - the notification spool, dashboard and evaluation state;
   - logs and history.

   It then resets the config to the versioned default and rotates the journal.
2. Run `pilot_verify.py --expect-bonds 0`. Expected: no FAIL.
3. At the participant's home:
   - open a pairing window;
   - the participant pairs **their own** phone;
   - close the window;
   - show the first notification and the dashboard.

## 6. Rollback

| Level | How |
|---|---|
| Whole unit | Power off, put the original 128 GB card back. That card has never been written by this work |
| Re-install | Re-flash the new card and repeat §2 with the previous `WALL_COMMIT` |
| Wall only | `sudo systemctl disable --now motibeam-wall` (Notification Beam keeps running) |
| Network services | `bash /opt/motibeam/wall/deploy/pilot01/remote_access.sh rollback ~/backups/remote-access-<set>-<time>.state` |
| S330 capture block | Delete `/etc/udev/rules.d/72-motibeam-s330-no-capture.rules` and `/etc/wireplumber/wireplumber.conf.d/80-motibeam-s330-output-only.conf`, `udevadm control --reload`, replug the S330, `systemctl --user restart wireplumber`. Needs owner approval: it re-enables the microphone |
| Display | Re-run the installer with the other `--display` value, or restore `cmdline.txt` from `/var/backups/motibeam-install-*/` |

## 7. Not verified yet (hardware needed)

Everything that depends on the real device:
- the udev and WirePlumber rules' effect on the real S330;
- the wall under systemd with labwc/Xwayland on the Pi 5;
- ancs4linux and LE pairing on the Pi 5;
- 1080p legibility;
- temperatures with the cooler.

The sandbox proves the installer's logic, file layout, refusals and idempotence, not device behaviour.
