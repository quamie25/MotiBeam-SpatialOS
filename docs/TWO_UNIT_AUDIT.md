# Two-unit hardware and software audit (2026-12-08)

Neither unit was modified during this inventory.
- **Pi 4:** inspected read-only over SSH. Only `cat`, `vcgencmd`, `lsusb`, `aplay -l`, `ss`, `systemctl` and similar commands were run.
- **Pi 5:** observed passively from the network only. There is no SSH access yet.
- **Bluetooth baseline:** the 24 h baseline on the Pi 4 (build 5ff110d, ends 12-09 08:11 CST) was not touched.

Roles proposed by the owner:

| Unit | Address | Proposed role |
|---|---|---|
| Unit 01: Raspberry Pi 4 | 192.168.1.203 | Original engineering reference: full Spatial OS, development, demos |
| Unit 02: Raspberry Pi 5 | 192.168.1.156 (`motibeamos.local`) | Proposed Pilot 01 accessibility installation |
| Unit 03 | (to be purchased) | See [UNIT_03_BOM.md](UNIT_03_BOM.md) |

## 1. Side-by-side inventory

"Unknown" means it cannot be seen from the network. Every unknown is resolved by the read-only audit in section 4.

| Item | Unit 01 (Pi 4), observed | Unit 02 (Pi 5), observed passively | Matters because |
|---|---|---|---|
| Board | Raspberry Pi 4 Model B Rev 1.5 | Raspberry Pi (network vendor ID); a Pi 5 per the owner | Pi 5 has no 3.5 mm audio jack (see §3) |
| Memory | 4 GB (3,796 MB visible) | unknown | WebRTC in Chromium needs headroom (see BOM) |
| Storage | 128 GB microSD, 8 % used | unknown | Clean install on a fresh card keeps the original card as rollback |
| Firmware | EEPROM 2025-05-08 | unknown | |
| OS | Raspberry Pi OS (Debian 13 trixie), kernel 6.12.75 arm64, labwc desktop, autologin | Debian 13 trixie (SSH banner `OpenSSH_10.0p2 Debian-7`) | Same OS release, so one install procedure can serve both |
| Power | Throttle flags 0x0 (never under-voltage since boot), 62 °C. PSU model not identifiable by software | unknown | Pi 5 needs a 5 V / 5 A supply for full USB current |
| Projector | HDMI-A-1: EDID maker code `MST`, product 0x0030, 2014, name "Project TV", 1280×720 preferred (also advertises 4K input). HDMI-A-2 empty | unknown | Wall renders at 1280×720. A budget MStar-based mini projector; the owner should read the model label so unit 03 can match it |
| Speakers | HDMI audio (wall holds HDMI playback). 3.5 mm jack present. Bluetooth audio deliberately disabled in WirePlumber | unknown | Confirm physically which speaker is used for audible alerts |
| Microphone | USB Jieli UACDemoV1.0 (4c4a:4155), **deauthorized**, udev rule keeps it off | unknown: **must be checked** | Privacy containment, 12-08 |
| Camera | None (`vcgencmd`: supported=0, detected=0) | unknown | |
| Sensors / GPIO | No sensors connected. Overlays: `vc4-kms-v3d`, `dwc2` host, `hdmi_force_hotplug` | unknown | |
| Input | No keyboard device attached at audit time; controlled by keys when one is attached | unknown | Accept/decline needs a local input (remote, keypad) |
| Bluetooth | Cypress controller, HCI 5.0. Paired with the participant's iPhone (ANCS). Baseline running | unknown | **Never copy bonds** between units |
| Network | Wi-Fi; Ethernet down | Wi-Fi or Ethernet (RTT about 10 ms) | |
| Listening ports | 22 SSH; 5555 legacy CircleBeam (all interfaces, unauthenticated); 5900 wayvnc (auth on); 111 rpcbind; 631 CUPS (localhost); 5353 mDNS | 22 SSH; **5555** legacy CircleBeam; 5900 VNC (RFB 3.8); 111 rpcbind | Same hardening items apply to the Pi 5 |
| Wall program | `motibeam.service`, `spatial_os.py` from a checkout plus 9 uncommitted lines. Stray home-directory modules were loaded (fixed on `pilot01/privacy-deploy`, deploys 12-09) | unknown. `CLAUDE.md` says commit `6d17ff4` with two stashes | That commit has no `presence_node.py`, so the Pi 5 probably loads a stray copy too |
| Notification Beam | ANCS observer and advertising, bridge, cards. V0.2.1 | not installed, as far as is known | Pilot 01 on the Pi 5 needs a full install and its own baseline |
| CircleBeam | Legacy link to the Pi 5 **connected both ways** today; zero messages exchanged today | Accepts 5555 from the Pi 4 | See §2 |
| Remote access | wayvnc on; Raspberry Pi Connect installed, disabled | VNC on | |

## 2. CircleBeam: what actually works

Source reviewed:
- repo `presence_node.py` (314 lines);
- the stray `~/presence_node.py` on the Pi 4 (110 lines);
- stray `presence_client.py` and `presence_server.py`;
- `receiver.py`;
- the CircleBeam screens in `spatial_os.py`.

| Capability | State | Evidence |
|---|---|---|
| Presence signaling: call, accept, decline, end | **Works on the same LAN only**, legacy protocol | JSON over TCP 5555 (`PRESENCE_CALL`, `ACCEPT`, `DECLINE`, `END`). Link observed connected both ways 12-08. Not exercised end-to-end today |
| Nudges | **Works on the same LAN**, legacy | `NUDGE` message |
| Wellness and education answers | Sent to the peer | `WELLNESS_RESPONSE` and `EDUCATION_ANSWER`. **Health-related data leaves the device unencrypted.** The stray module prints full messages, so the peer's logs may hold them |
| Audio | **Absent** | No audio send or receive code anywhere. "Call" means a screen state, not a voice channel |
| Video | **Absent** | No camera or video code |
| Contact management | **Hardcoded** | Peer addresses are `.local` hostnames and IPs in code. No add, approve or remove |
| Cross-network | **Absent** | mDNS and LAN addresses only; no NAT traversal |
| Authentication | **None** | Any LAN device can connect to 5555 and inject a call or nudge |
| Encryption | **None** | Plain JSON |
| Reliability | Two incompatible versions | Stray Pi 4 module: unframed `recv(1024)`. Repo module: newline-framed, 25 s heartbeat, 90 s watchdog, 2–32 s backoff. They connect today only because both ends apparently run legacy-style code. The Pi 5's version is unknown until audited |
| Separate Flask receiver | Present in repo | `receiver.py`, port 5000 (`/message`, `/get`). Not seen listening on either unit |

Conclusion:
- The legacy channel is a working LAN demo of call screens and nudges. It is **not** a communication system.
- It has no voice and no security, and it carries health-related answers in clear text.
- After the 12-09 Pi 4 deploy, presence is off by default, so this link drops. That is intended.
- The code is preserved. The legacy channel stays disabled for any residential deployment.

## 3. Differences that affect installation

1. **No 3.5 mm audio jack on the Pi 5.**
   - Audible notifications on the Pi 5 must use HDMI audio (the projector's speaker) or a USB speaker.
   - Bluetooth audio stays disabled: it competes with the ANCS link.
2. **Power.** The Pi 5 wants the official 27 W (5 V / 5 A) supply. The Pi 4 uses 15 W.
3. **Kernel and IO.** The Pi 5 uses the `rpi-2712` kernel and RP1 IO controller.
   - The USB path of any microphone differs, so the udev rule matches on the USB vendor/product ID, not on the path. The current rule already does this.
   - HDMI connector names and ALSA card numbers may differ. Do not hardcode `hw:N`.
4. **Bluetooth controller.** Same Cypress/Infineon family, but the ANCS reliability evidence from the Pi 4 **does not transfer**. The Pi 5 needs its own baseline.
5. **Same OS release (trixie).** The pinned package list in `CLEAN_INSTALL.md` should apply. This must be confirmed on the Pi 5.

## 4. Pi 5 audit: minimum access steps

Full procedure: [PI5_READONLY_AUDIT.md](PI5_READONLY_AUDIT.md). The audit changes nothing on the Pi 5.

Fastest option (B): the owner gives the Mac SSH key access once.

1. At the Pi 5 (keyboard, or the owner's own SSH session), append the Mac's **public** key to `~motibeam/.ssh/authorized_keys`. The owner types the password; Claude never sees it.
   - Not sure of the Pi 5 username? Check it at its login screen.
2. Claude copies `tools/device_audit.py` to `/tmp` and runs it read-only with `sudo python3 -I`.
3. Claude also runs these read-only inventory commands, the same set as on the Pi 4:
   `cat /proc/cpuinfo` (model line only), `free`, `lsblk`, `vcgencmd get_throttled`, the EDID read, `aplay -l`/`arecord -l`, `lsusb`, `vcgencmd get_camera`, `ss -ltnp`, `systemctl list-units --type=service --state=running`.
4. Claude counts (never prints) any lines in logs containing `WELLNESS_RESPONSE`, `EDUCATION_ANSWER` or `[Voice:HEARD]`. It then removes its `/tmp` files.

Option A, if no key access is wanted: the owner runs the same script from a USB stick and sends back the text report.

Estimated time: about 15 minutes once access exists.

**Before any change to the Pi 5:**
- take an image of its microSD card;
- or, better, install onto a **new** card and keep the original card untouched. This is the non-destructive route; see [PILOT_DEPLOYMENT_PLAN.md](PILOT_DEPLOYMENT_PLAN.md).

## 5. What to duplicate for more units

| Duplicate | Do not duplicate (per unit, generated on the unit) |
|---|---|
| Board class (Pi 5), PSU, projector model, speaker path, case and cooling | Bluetooth bonds and the phone pairing |
| OS release and pinned packages (`CLEAN_INSTALL.md`) | SSH host keys (fresh on first boot) |
| Wall and Notification Beam code from a git commit | SSH authorized keys and Wi-Fi credentials (per household) |
| Systemd units, privacy drop-ins, udev microphone rule | Device identity keys (future CircleBeam) |
| Profile config example (dev or pilot) | Notification logs, dashboards, evidence, reliability state |
| `device_audit.py` acceptance gate | Household names, contacts, town or weather location |

## 6. Fastest realistic path to both units working together

Times are engineering estimates, not commitments.

| Step | What | Who | Time | Blocked on |
|---|---|---|---|---|
| 1 | 12-09: finish the Pi 4 baseline, export, privacy deploy (runbook unchanged) | Claude | morning of 12-09 | nothing |
| 2 | Pi 5 access (option B) and read-only audit | Owner adds the key (5 min); Claude runs the audit (15 min) | same day | owner |
| 3 | Pi 5: keep the original card; clean install of the pilot profile on a new card | Claude, with the owner swapping cards | 1 day | new microSD (purchase approval) |
| 4 | **M1: secure call request, accept, decline, end and nudge between both units on the LAN** (v2 Phase A, no new dependencies) | Claude | 3–5 working days | step 2 |
| 5 | **M2: two-way audio on the LAN** (Chromium WebRTC call page, microphone gate) | Claude, then two people for testing | +1 week | microphone and consent design approval; a microphone with a mute switch per unit |
| 6 | **M3: across networks** (rendezvous plus TURN) | Claude | +1–2 weeks | hosting and spending approval |

In parallel, Pilot 01 moves to the Pi 5 through gates G0–G7 in [PILOT_DEPLOYMENT_PLAN.md](PILOT_DEPLOYMENT_PLAN.md), which include a 24 h Bluetooth baseline on the Pi 5. The participant stays on the Pi 4 until then.
