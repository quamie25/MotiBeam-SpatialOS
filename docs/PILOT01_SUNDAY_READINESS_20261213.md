# Pilot 01 (Mike Martin, MB-P001): Sunday 2026-12-13 readiness

**Verdict: NOT READY FOR HANDOFF.** The software is complete and passes every simulated check. The Pi 5 was installed once on the bench, but with the comparison build and no phone paired. No end-to-end test has run on the Pi 5: no real call, text, voicemail, reconnect or reboot with a phone. Mike's unit must not be called ready until section 4 is all PASS on the Pi 5.

Evidence levels used below:
- **HW**: done on hardware, with a record in this repository.
- **SIM**: simulation or sandbox only.
- **NONE**: not done.

Simulated results are never marked as hardware-tested.

## 1. What exists, by unit

| Item | Pi 4 (development unit, founder's iPhone) | Pi 5 MB-P001 (Mike's unit) |
|---|---|---|
| Software on the unit | Live checkpoint `7064b76` + privacy deploy `21dd093` (12-09 11:02); baseline bridge `5ff110d`; HCI logger `6c6a46f` | Bench install 12-09 13:30-19:31 on a **new** card (not the original); final bench commit `b0cad8e5`; **baseline** build (bridge `5ff110d`), not the residential build |
| Phone bonded | Founder's personal iPhone | **None** (bench only; Mike's phone has never been paired) |
| Calls / texts / missed / voicemail on the wall | **HW** (12-07 to 12-09 reliability reports) | **NONE** |
| Reboot recovery | **HW**: 12-09 11:09 reboot, phone back 11:09:58, ANCS subscribed 11:10:00 | **NONE** with a phone |
| Disconnect / reconnect | **HW**, with open issues: spontaneous drops and a ~30-minute absence pattern (`docs/BT_RELIABILITY_INVESTIGATION.md`); phone location uncertain 12-09 11:11-19:54 | **NONE** |
| "Your phone is connected again" announcement | **SIM** only (`tools/pilot_sim.py`) | **SIM** only |
| S330 output | Not the pilot path | **HW** (bench): output only works through ALSA `sysdefault:CARD=S330`; fix on `pilot01/rc3-s330-alsa` |
| S330 microphone blocked | n/a (Pi 4 USB microphone deauthorized 12-08) | **HW** (bench): capture lock and ACL clearing developed on the unit; a full `pilot_verify --post-reboot` result is **not recorded** |
| Not pairable after boot | Pairable after boot (known) | **HW** (bench): pairable-off unit plus the desktop panel's Bluetooth widget removed |
| Active Cooler, RTC battery | n/a | **Not recorded.** The release record in the manifest is blank. Cooling is a mandatory check |
| Card privacy mode | **`title` (shows the notification title, such as a sender name).** Not counts-only | `count` in the pilot config (`deploy/pi5/config/notification_beam.pilot.json`); verified only in the sandbox |
| Quiet hours 22:00-07:00, calls bypass | Configured | Configured in the pilot config; **SIM** tested (`tests/test_audible.py`, `pilot_sim`) |
| VNC / remote control | Lockdown script prepared; whether `remote_access.sh apply remote` ran on 12-09 is **not recorded** | Installer disables VNC and Pi Connect; `pilot_verify` FAILs on any 5900 listener. **SIM** (sandbox) |
| Remote wall viewer | `tools/remote_viewer` (branch `bt-reliability`): off unless started, HTTPS + password, LAN-only, read-only, runs on the Mac | Not installed on the unit. Same viewer would apply |

## 2. Checks run today (2026-12-13, in the cloud, no hardware)

| Check | Result | Level |
|---|---|---|
| `pytest tests` at `67f6ad3` | 126 passed, 3 skipped, 45 subtests passed | SIM |
| `tests/sandbox/run_pi5_install_sandbox.sh 67f6ad3` | 0 FAIL (including no bond touched, nothing copied into `.ssh` or Bluetooth state, ModemManager/VNC off, VERSION lists full commit ids) | SIM |
| `tools/pilot_sim.py` | Counts-only screens; "PRIVACY: no names or text anywhere"; generic phrases; quiet hours let only calls through; replay after out-of-range | SIM |

## 3. Which commit to install

`p01-rc3` (`a70161a`) is **not** suitable for the Pi 5: there, S330 sound goes to HDMI and the unit is pairable after every boot, both found on the 12-09 bench. Use:

- **`67f6ad32c3b78bf3ad163e6abe1fd1d94c0765ab`** (`pilot01/precheck-sudo`) = bench commit `b0cad8e5` + the precheck fix: the Bluetooth bond check now fails closed when sudo cannot run. It is untagged. Installing it is the owner's release decision; record it in the manifest's release table.

Build:
- **Sunday bench demonstration:** residential build, which is what Mike would use:
  `--beam residential --interface accessibility --display native --with-audible --with-speech` (add `--rtc-battery` only if the RTC battery is fitted).
- The manifest says the residential build is **not approved for the participant's home** until bench acceptance and a 24 h evaluation pass. That decision is still open.

## 4. Commissioning on Sunday (exact steps)

Do these in order and stop at the first FAIL. "Mac" lines can be pasted into Terminal; credentials are typed only by you.

### 4.1 Card safety (You)
1. Identify the card now in the Pi 5. It is the 12-09 bench card if `ssh motibeam@mb-p001.local 'cat /var/lib/motibeam/install-record.json | head -5'` answers.
2. The **original 128 GB card** (labelled "MB Pi 5 ORIGINAL - rollback - do not erase - 12-09") must be in its bag, not in any reader. If you cannot find it or the label, stop: do not flash anything until you have a recoverable copy.
3. If the Pi 5 still boots the original card (hostname `motibeamOS`, `~/motibeam-spatial-os` present): follow runbook steps 2-6 (`docs/PILOT01_OPERATOR_RUNBOOK.md`) to flash a new card first. `precheck.sh` refuses the original card by its markers.

### 4.2 Hardware (You, power off)
- Active Cooler on the **FAN** header; RTC battery on **J5** (optional); SGD SX8 projector on **HDMI-A-1** (next to USB-C); Anker S330 USB; Telink remote dongle; official 27 W supply.

### 4.3 Pre-check (Mac)
```bash
ssh -t motibeam@mb-p001.local 'cd ~/install 2>/dev/null || git clone -q https://github.com/quamie25/MotiBeam-SpatialOS.git ~/install; cd ~/install && git fetch -q origin && git checkout -q 67f6ad32c3b78bf3ad163e6abe1fd1d94c0765ab && git status --short && git rev-parse HEAD && bash deploy/pi5/precheck.sh'
```
Required:
- `PRECHECK COMPLETE`;
- "Active Cooler connected (… rpm …)", "Anker S330 present", "display connected on HDMI-A-1", "never throttled", "no Bluetooth bonds (checked as root)".

On the 12-09 bench card the "first booted" line will show about 4 days, which is OK (14-day limit).

### 4.4 Install the residential build (You type `FRESH-xxxx` when asked)
```bash
ssh -t motibeam@mb-p001.local 'cd ~/install && sudo deploy/pi5/install_pilot.sh --wall-commit $(git rev-parse HEAD) --beam residential --interface accessibility --display native --with-audible --with-speech'
```
- Add `--rtc-battery` if the battery is fitted.
- Expect `INSTALL OK`. A re-run on the 12-09 card is allowed because its install record exists.

### 4.5 Reboot and mandatory verification
```bash
ssh motibeam@mb-p001.local 'sudo reboot'
# wait 2 minutes
ssh motibeam@mb-p001.local 'sudo python3 -I /opt/motibeam/wall/tools/pilot_verify.py --post-reboot --display native --allow-audible --play-test'
```
- Add `--expect-rtc-battery` if the battery is fitted.
- Required: **0 FAIL**. This covers exactly one wall process, the microphone blocked, S330 output, counts-only privacy on disk, LE-only, not pairable, no VNC/5900, cooling below 75 °C, never throttled, and display mode.

### 4.6 Audio, cooling, display (runbook step 10)
```bash
ssh motibeam@mb-p001.local 'python3 -I /opt/motibeam/wall/motibeam_audible.py --demo tone'
ssh motibeam@mb-p001.local 'python3 -I /opt/motibeam/wall/motibeam_audible.py --demo generic'
ssh -t motibeam@mb-p001.local 'sudo python3 -I /opt/motibeam/wall/tools/pilot_verify.py --audio-only'
ssh motibeam@mb-p001.local 'timeout 180 sh -c "for i in 1 2 3 4; do (while :; do :; done) & done; wait"; vcgencmd measure_temp; vcgencmd get_throttled; cat /sys/class/hwmon/hwmon*/fan1_input'
```

### 4.7 Phone tests
**Phone choice.** Use Mike's own iPhone only if Mike is present and consents. Otherwise use the founder's phone, which means the Pi 4 must be isolated first. A bonded phone pairs to one unit at a time.

```bash
# On the Pi 4, only if the founder's phone is used. The script is not in the
# Pi 4's own checkout (21dd093), so copy it from the Pi 5's verified install:
scp motibeam@mb-p001.local:/opt/motibeam/wall/deploy/pi5/pi4_bt_isolation.sh /tmp/ && scp /tmp/pi4_bt_isolation.sh motibeam@192.168.1.203:/tmp/
ssh -t motibeam@192.168.1.203 'bash /tmp/pi4_bt_isolation.sh isolate'
# On the Pi 5: supervised pairing window
ssh -t motibeam@mb-p001.local 'sudo bash /opt/motibeam/wall/deploy/pi5/pairing_session.sh open'
#   pair on the iPhone: Settings > Bluetooth > "MotiBeam Pilot 01" > Pair > allow notifications
ssh -t motibeam@mb-p001.local 'sudo bash /opt/motibeam/wall/deploy/pi5/pairing_session.sh close'
```

Then run these by hand, recording the time and a photo of the wall for each:

| # | Test | Pass condition |
|---|---|---|
| P1 | Call the iPhone from another phone; answer | "Incoming call" card within 5 s; generic wording; no caller name or number; tone/phrase if audible mode allows |
| P2 | Call again; do not answer | "Missed call" card and Missed count +1 |
| P3 | Leave a voicemail | "Voicemail" count +1 **if iOS raises a voicemail notification** (carrier-dependent; record "not observable" otherwise) |
| P4 | Send a text | "New message" card, Messages count +1, no sender or text |
| P5 | At 22:00-07:00 or with quiet hours temporarily tested | Texts silent; incoming call still announced (calls bypass) |
| P6 | Turn the iPhone's Bluetooth off for 2 min, then on | "Disconnected" indicator; reconnect without touching the Pi; time to `ancs_subscribed` recorded; "connected again" phrase |
| P7 | Walk out of range 5 min with a text sent meanwhile; return | Recovered card shows generic wording only |
| P8 | Pull power for 30 s; restore | Wall back without a keyboard; phone reconnects; counts correct; `pilot_verify --post-reboot` 0 FAIL |
| P9 | Privacy on disk after the tests | `sudo python3 -I /opt/motibeam/wall/tools/pilot_verify.py` privacy lines PASS (no names or text in state or spool) |

### 4.8 Before the unit leaves the bench
- If the founder's phone was used:
  - run `sudo bash /opt/motibeam/wall/deploy/pi5/reset_for_handover.sh` on the Pi 5 (dry run first, then `--apply` with your approval), then `pilot_verify.py --expect-bonds 0` must report 0 FAIL;
  - restore the Pi 4 with `ssh -t motibeam@192.168.1.203 'bash /tmp/pi4_bt_isolation.sh restore'` and check that it gets notifications again.
- Mike's phone is paired in his home, in a supervised window (checklist G).

## 5. Pi 4 as the Sunday fallback

The Pi 4 is suitable for a **demonstration only**, not for handoff:
- **Wrong phone:** it is bonded to the founder's personal iPhone. Pairing Mike's phone to it would mix two people's data on one development unit.
- **Privacy mode:** its cards are in `title` mode, so real sender names from the founder's phone could appear in front of Mike. Before any demo, switch its cards to `count` (owner decision; a config change plus a wall restart). Or demonstrate with test calls and texts from a second phone whose contact name is neutral.
- **Projector:** it does not run the accessibility interface or the S330 audio path, and drives whatever projector is attached to it.

If the Pi 5 fails at 4.3-4.6, demonstrate on the Pi 4 under these conditions and schedule the Pi 5 commissioning separately.

## 6. Remote support security

| Item | Status |
|---|---|
| Dashboard / wall not exposed publicly | No inbound service on the Pi 5 except SSH (`pilot_verify` FAILs on 5555/5900/111). **SIM**; HW confirmation is 4.5 |
| VNC | Off on the Pi 5 by the installer. Pi 4 lockdown not recorded as applied: check with `ss -ltn | grep 5900` |
| Remote viewer | Mac-side, off unless started, HTTPS + password, private addresses only, read-only. Never port-forward it |
| SSH | Pi 5 card: public-key only (Imager setting); verify `sshd -T | grep passwordauthentication` = no. Pi 4: passwords still allowed (open risk) |

## 7. Handoff checklist (status 2026-12-13, before any Sunday hardware work)

| # | Item | Status |
|---|---|---|
| 1 | Original Pi 5 card preserved, recoverable | UNVERIFIED (runbook says stored 12-09; confirm by sight) |
| 2 | New card, Active Cooler, RTC | UNVERIFIED |
| 3 | Software tests and installer sandbox at `67f6ad3` | PASS (SIM) |
| 4 | Residential build installed on the Pi 5, `INSTALL OK` | NOT DONE |
| 5 | `pilot_verify --post-reboot` 0 FAIL on the Pi 5 | NOT DONE |
| 6 | S330 output heard; microphone blocked after re-login and replug | PARTIAL (bench 12-09, baseline build) |
| 7 | Projection legible from Mike's seat; accessibility interface | NOT DONE (SIM screenshots only) |
| 8 | Real call, missed call, text on the Pi 5 | NOT DONE |
| 9 | Voicemail indicator | NOT DONE (may be not observable) |
| 10 | Quiet hours with call bypass, on hardware | NOT DONE (SIM PASS) |
| 11 | Disconnect / reconnect, out-of-range recovery | NOT DONE on the Pi 5; Pi 4 HW with open reliability issues |
| 12 | Power-cut recovery with phone | NOT DONE on the Pi 5 |
| 13 | Counts-only privacy on disk | SIM PASS; HW NOT DONE |
| 14 | VNC off, no public exposure, SSH key-only | SIM PASS; HW NOT DONE |
| 15 | 24 h evaluation and residential approval | NOT DONE |
| 16 | Mike's phone paired in a supervised window; first real notification | NOT DONE |

**Handoff allowed only when 1-14 are PASS on the Pi 5, 15 is decided, and 16 is done in Mike's home.**

## 8. Quick-start for Mike (give him this once the unit passes)

**Your MotiBeam wall**
- The wall shows the time and date, and three counts: **missed calls**, **new messages** and **voicemail**.
- When your phone rings, the wall says **"Incoming call"**. It never shows who is calling or what a message says. Answer on your iPhone as usual.
- Counts go down when you check or clear them on your iPhone.
- **Green "iPhone connected"** means it is working. If it says **disconnected**, keep your iPhone nearby with Bluetooth on; it reconnects by itself.
- **Quiet hours, 10 pm to 7 am:** the wall stays quiet, except for incoming calls.
- **If the wall is blank or stuck:** unplug the small box's power for 10 seconds and plug it back in. It comes back by itself in about 2 minutes.
- The speaker plays sounds only. Its microphone is switched off and nothing you say is recorded.
- Nothing is sent to the internet, and nobody can watch your wall remotely unless you agree to a support session.
- **Help:** call ________ (support contact) at ________.

## 9. Decisions of 2026-12-13

1. **Approved:** commit `67f6ad32c3b78bf3ad163e6abe1fd1d94c0765ab` for Pi 5 **bench** commissioning, only after the original microSD is confirmed preserved (4.1).
2. **Not approved:** residential handoff or unattended installation. First, every mandatory physical acceptance test and the 24 h reliability evaluation.
3. **Approved:** the Pi 4 as a **supervised demonstration fallback only**, after its cards are switched to counts-only (9.1). It is never Mike's production unit.

### 9.1 Pi 4 counts-only switch (before any demonstration)

In the Pi 4's bridge (`5ff110d`), `privacy_mode: "count"` turns each card into the app name plus "1 notification": no sender, no text. The bridge re-reads the config without a restart. The Pi 4's call overlay comes only from CircleBeam presence, which is off, and its demo contacts are fictional. iPhone calls reach the wall only as bridge cards.

```bash
# 1. Back up, switch cards and dashboard to counts, hide other apps (Pi 4)
ssh motibeam@192.168.1.203 'set -e; C=~/.config/motibeam/notification_beam.json; B=~/backups/demo-count-$(date +%Y%m%d-%H%M%S).json; mkdir -p ~/backups; cp -a "$C" "$B"; python3 - "$C" <<"PY"
import json, os, sys
p = sys.argv[1]; d = json.load(open(p))
d.update(privacy_mode="count", dashboard_privacy="count", dashboard_show_other_apps=False)
t = p + ".tmp"; json.dump(d, open(t, "w"), indent=2); os.replace(t, p)
PY
chmod 600 "$C"; echo "backup: $B"; python3 -c "import json;d=json.load(open(\"$C\"));print({k:d.get(k) for k in (\"privacy_mode\",\"dashboard_privacy\",\"dashboard_show_other_apps\")})"'
# Expected: {'privacy_mode': 'count', 'dashboard_privacy': 'count', 'dashboard_show_other_apps': False}
```

2. On the founder's iPhone: clear Notification Centre, so no older notification is replayed with its old wording.
3. Restart the wall program only: `ssh motibeam@192.168.1.203 'sudo systemctl restart motibeam.service'`. Bluetooth is untouched. Add the time to `docs/test_annotations.json` as a non-measurement window.
4. Check before Mike sees it: send a text from a second phone. The card must read "Messages / 1 notification", with no name or text. Place a call: the card must show no caller name. **If anything personal appears, stop the demonstration.**
5. During the demonstration:
   - Do Not Disturb on the founder's phone except for the test phone's number.
   - Projector facing away from Mike until step 4 passes.
6. Roll back afterwards (optional):
   `ssh motibeam@192.168.1.203 'cp -a ~/backups/demo-count-<stamp>.json ~/.config/motibeam/notification_beam.json'`

## 10. Commissioning results log (fill in from real evidence only)

Each row needs: the time, the command output or a photo, and PASS / FAIL / NOT RUN. SIM results do not count here.

| # | Check (section) | Evidence | Result |
|---|---|---|---|
| R1 | Original card preserved, labelled, not in any reader (4.1) | photo | |
| R2 | Pre-check `PRECHECK COMPLETE`; fan rpm, S330, HDMI-A-1, no bonds (4.3) | output | |
| R3 | `INSTALL OK` at `67f6ad3`, residential build, bench (4.4) | output | |
| R4 | `pilot_verify --post-reboot` 0 FAIL (4.5) | output | |
| R5 | S330 tone and generic phrase heard from the seat; `--audio-only` all PASS after re-login and replug (4.6) | output + by ear | |
| R6 | Cooling: fan > 0 rpm, < 75 °C, throttled 0x0 after 3 min load (4.6) | output | |
| R7 | Projector: tiles and clock readable from the seat, nothing clipped (4.6) | photo | |
| R8 | iPhone paired in a supervised window, window closed, `ancs_subscribed` (4.7) | output | |
| R9 | P1 incoming call | photo + time | |
| R10 | P2 missed call | photo | |
| R11 | P3 voicemail (or "not observable") | photo | |
| R12 | P4 text | photo | |
| R13 | P5 quiet hours: text silent, call announced | by ear + photo | |
| R14 | P6 Bluetooth off/on: reconnect time, "connected again" | time + output | |
| R15 | P7 out of range: recovered card generic | photo | |
| R16 | P8 power cut: wall, phone and counts back; `--post-reboot` 0 FAIL | output | |
| R17 | P9 privacy on disk PASS; no VNC or 5900; SSH key-only | output | |
| R18 | 24 h evaluation meets the Pi 4 baseline criteria | report | |
| D1 | Pi 4 counts-only verified before the demonstration (9.1 step 4) | photo | |

**Verdict rules:**
- **GO (bench accepted; residential still needs a separate approval):** R1–R18 all PASS. R11 "not observable" is acceptable if recorded.
- **DEMO ONLY:**
  - *Pi 5 demonstration, supervised:* R1–R7 and at least R8, R9 and R12 PASS, and nothing fails on privacy (R17 or any card wording).
  - *Pi 4 demonstration:* D1 PASS.
- **NO-GO:** any FAIL in R1, R4, R6 or R17; any card showing a name or message text; or R2 not complete. Mike's unit is NO-GO for handoff until R18 and the residential approval exist, whatever the bench results.
