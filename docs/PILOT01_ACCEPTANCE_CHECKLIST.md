# Pilot 01 final acceptance checklist

Each line needs evidence: the command output, a photo or the report. **"M"** marks a mandatory automatic check; a FAIL blocks handover. Distinguish bench checks with the founder's test phone from checks at the participant's home.

## A. Before installation
- [ ] Original 128 GB card removed, labelled "do not erase", stored. Photo.
- [ ] Active Cooler fitted. RTC battery fitted on J5, if used.
- [ ] New card flashed by the owner (Imager): Raspberry Pi OS 64-bit desktop, user `motibeam`, Mac SSH key, new hostname.
- [ ] `git checkout <WALL>` of the reviewed commit; the commit id was written in the release record before installing.

## B. Installation (`install_pilot.sh`, see the release manifest)
- [ ] The installer printed "running the installer exported from reviewed commit <WALL>".
- [ ] Fresh-card confirmation typed from the serial shown; first boot of the card within 14 days.
- [ ] "INSTALL OK".
- [ ] `/opt/motibeam/VERSION`: wall, beam (profile), ancs4linux, eval tools, audible, interface. Copied into the release record.

## C. After reboot: binding run
`sudo python3 -I /opt/motibeam/wall/tools/pilot_verify.py --post-reboot --display native [--expect-rtc-battery] [--allow-audible] --compare-bt-with <pi4>`

| | Check | Expected |
|---|---|---|
| M | Rebooted since installation; config, units and installed commits unchanged | PASS |
| M | No failed units; wall started once (NRestarts=0) | PASS |
| M | **Exactly one wall process**; no autostart launcher; no second wall unit | PASS |
| M | **Microphone:** S330 capture node root-only; no ACL for `motibeam`; unprivileged open() refused (EACCES); no PipeWire source; no process holding a capture device | PASS |
| M | S330 is the default output by name | PASS |
| M | **Privacy settings:** wall cards `count`, dashboard `count`, social/other hidden; voice, presence, weather, CircleBeam off; audible silent (or the approved tone/generic, never names); config 600 | PASS |
| M | **Privacy on disk:** dashboard state holds no names; wall cards hold no names or text | PASS |
| M | **Device isolation:** controller address unique (not the chip default, different from the Pi 4); LE-only; not pairable; not discoverable; at most one bond; no second phone seen | PASS |
| M | Network: no 5555, 5900 or 111 listeners; VNC, rpcbind, CUPS, ModemManager off | PASS |
| M | **Active cooling:** fan connected, runs when warm; SoC below 75 °C; never throttled | PASS |
| M | RTC charging 3.0 V and RTC within 120 s (when the battery is fitted) | PASS |
| M | Display mode 1920×1080 (or 720p if chosen) | PASS |
| | `device_audit.py --repo /opt/motibeam/wall --unit motibeam-wall.service`: release manifest matches, no extra code | 0 FAIL |

## D. By eye and ear (bench)
- [ ] `--play-test`: one tone heard from the S330.
- [ ] From the seating position: tiles/counts, a card and the clock readable; nothing clipped. Photo.
- [ ] Interface is the approved one: accessibility for the residential build.
- [ ] Power-cut test (RTC): on a network first, then 10 minutes unpowered with no network; the clock is correct after boot.

## E. Founder test phone (bench; Pi 4 isolated with `pi4_bt_isolation.sh isolate`)
- [ ] Pairing window opened and closed; `ancs_subscribed` in the metrics.
- [ ] Incoming call, missed call, voicemail, text: each card shows only the generic wording; dashboard counts update.
- [ ] Recovered card after the phone was out of range: generic wording only.
- [ ] 24 h evaluation report meets the Pi 4 baseline criteria. Privacy-safe export gate PASS.
- [ ] Pi 4 restored (`pi4_bt_isolation.sh restore`); its notifications work again.

## F. Handover reset
- [ ] `reset_for_handover.sh` dry run reviewed; `--apply` with owner approval.
- [ ] `pilot_verify.py --expect-bonds 0`: 0 FAIL.

## G. Participant's home (residential, after approval)
- [ ] Unit placed; display legible from the participant's seat.
- [ ] The participant's own phone paired in a supervised window; window closed.
- [ ] `pilot_verify.py --expect-bonds 1 [--expect-rtc-battery]`: 0 FAIL.
- [ ] First real notification seen as generic wording. Participant or family told what is and isn't shown (no names, no text), and how to ask for changes.
- [ ] Signed off by: ______ Date: ______
