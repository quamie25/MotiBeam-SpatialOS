# Two-profile installation and Pilot 01 deployment plan

Status: **plan only.** Nothing here has been run on either unit. The 12-09 Pi 4 runbook is unchanged
([PRIVACY_VOICE_INPUT.md](PRIVACY_VOICE_INPUT.md)).

## 1. One install, two profiles

There is a single version-controlled install, `CLEAN_INSTALL.md`:
- pinned OS and package versions;
- code from a git commit into root-owned `/opt/motibeam`;
- systemd units and drop-ins from `deploy/`;
- `device_audit.py` as the acceptance gate.

A **profile** is one config file plus one systemd drop-in. It never means a code fork.

| Setting | Development edition (unit 01, Pi 4) | Accessibility pilot edition (unit 02 Pi 5; units 03–10) |
|---|---|---|
| `privacy_mode` (cards) | `full` allowed on the bench | `title` (no message body unless the household opts in) |
| `voice_input_enabled` | `false` by default. `true` only for a bench test with owner approval, and only with the transcript-free pipeline | `false`, enforced by the drop-in |
| `presence_enabled` (legacy 5555) | `false`. Allowed `true` only on an isolated bench network with owner approval, never on a household LAN | `false`, enforced |
| CircleBeam v2 (future, authenticated) | Enabled for development once built | Off until it passes the test plan and the owner approves |
| `weather_enabled` | Optional | `false` |
| Microphone | Deauthorized (udev rule). Re-enable only for an approved test | Hardware deauthorized, or no microphone fitted |
| Camera | None | None |
| `PYTHONNOUSERSITE=1`, `UMask=0077` | Yes | Yes |
| Remote access | SSH (keys); VNC allowed on the bench | SSH (keys) only; VNC and Pi Connect off (`remote_access.sh apply remote`) |
| rpcbind, CUPS, ModemManager | May stay | Off (`remote_access.sh apply unused`, reversible) |
| Extra realms (education, wellness, games) | All | Owner chooses per household |

Implementation (small, prepared later):
- `deploy/profiles/{dev,pilot}/notification_beam.example.json` and `deploy/profiles/{dev,pilot}/90-profile.conf`.
- The existing `deploy/pilot01/` files become the pilot profile.
- `device_audit.py --profile pilot` turns each pilot row above into a PASS/FAIL line.
- The switches already exist; no new switch logic is needed except for CircleBeam v2.

## 2. Never copy between devices

- Bluetooth bonds (`/var/lib/bluetooth/*`) and the iPhone pairing. Each unit pairs fresh; the participant does this on their own phone.
- SSH host keys. The image must regenerate them on first boot; check that fingerprints differ between units.
- `authorized_keys`, Wi-Fi credentials, any password.
- Future CircleBeam device keys. These are generated on the unit and never exported.
- Notification logs, the dashboard state, `~/.local/state/motibeam/*`, evidence folders, `.bash_history`.
- Household config: town, contacts, names, quiet hours.

Mechanism:
- Install from git plus config **examples**, never from a disk image of a used unit.
- If a golden image is ever used, it is built from a fresh OS and cleaned before capture: `/etc/ssh/ssh_host_*` removed, `/var/lib/bluetooth` empty, `/etc/machine-id` truncated, no home data.

## 3. Preserve the original prototypes

- **Unit 01 (Pi 4):** stays on its card. The 12-09 deploy has a byte-identical rollback, and the live checkpoint is on `pilot01/live-checkpoint-20261208`.
- **Unit 02 (Pi 5):**
  - do not reinstall over its current card;
  - after the read-only audit, power it off and remove the original card;
  - label the card and store it;
  - install the pilot edition on a **new** microSD.
  - Rollback is "put the old card back". A new card is a small purchase, so it needs approval.

## 4. Pilot 01 on the Pi 5: path and gates

Unit roles (owner decision 12-08): the Pi 4 is the permanent development and demonstration unit, paired with the founder's personal iPhone. The Pi 5 is the Pilot 01 installation. The participant has never paired a phone with either unit. Both units stay independently operational.

| Gate | Work | Evidence to pass |
|---|---|---|
| G0 | Pi 5 read-only audit | **Done 2026-12-08** ([TWO_UNIT_AUDIT.md](TWO_UNIT_AUDIT.md)): microphone not open, 0 transcript and 0 wellness lines, no camera; stray `presence_node` loaded and legacy 5555 listening; Bluetooth off, never paired; no fan |
| G1 | Original card removed and stored; fresh card; **Active Cooler fitted** (no fan today; 81.8 °C peak in April) | Card labelled; cooler fitted |
| G2 | Clean install, pilot profile: one systemd launcher (no desktop autostart), privacy drop-in, **S330 capture block** (udev capture-node mode 0000 + WirePlumber output-only profile; see TWO_UNIT_AUDIT §3) | `device_audit.py --profile pilot`: no FAIL; no 5555; capture node not openable by `motibeam`; SSH host-key fingerprint differs from the Pi 4 |
| G3 | Pi 5 compatibility | Wall legible on the 1080p SGD SX8 projector (one display mode in `config.txt`). Tones play on the S330 selected by name, not `hw:2,0`. `bluetooth.service` enabled; **controller address unique** (it reported the Broadcom default at boot). `ancs4linux` services start. Throttle 0x0 and under 75 °C under load |
| G4 | Bench pairing with the founder's test iPhone. The Pi 4's Bluetooth is **temporarily isolated** (service stopped, bond kept) for same-phone tests only, after the Pi 4 baseline and logger-only stage | ANCS subscribed; test notifications appear with titles only |
| G5 | Independent 24 h reliability evaluation on the Pi 5, same report tool as the Pi 4 | Report in `docs/RELIABILITY_*_pi5.md`, compared with the Pi 4 baseline. Pi 4 Bluetooth restored afterwards |
| G6 | Pre-handover reset: remove the founder's phone bond from the Pi 5; clear notification history, dashboard state and evaluation logs (`deploy/pi5/reset_for_handover.sh`) | `device_audit.py` and the reset script report 0 bonds and no history |
| G7 | Restart and reboot validation | Same as runbook steps 6–7, on the Pi 5 |
| G8 | Handover at the participant's home: the participant pairs their own phone (fresh bond) | Supervised; first notification shown |

## 5. The Pi 4 and the 12-09 deploy (decided)

The 12-09 runbook runs unchanged on the Pi 4 (owner, 12-08). Every change in it is a privacy fix both profiles need. The Pi 4 stays the permanent development and demonstration unit, paired with the founder's personal iPhone. Its Bluetooth is never permanently disabled; it is only stopped temporarily, bond kept, during same-phone tests of the Pi 5.

## 6. Prepared installation (2026-12-08)

The Pi 5 installation is prepared offline on branch `pilot01/pi5-install`. See `docs/PI5_PILOT_INSTALL.md` there for:
- the installer;
- acceptance checks;
- pairing;
- the 24 h evaluation;
- handover reset;
- rollback.

It was rehearsed in a sandbox (44 checks); hardware steps are pending the cooler and the new card.

Secure CircleBeam signaling (Phase A, simulated endpoints) is on branch `circlebeam/v2-signaling`. It is off by default and not wired into the wall.
