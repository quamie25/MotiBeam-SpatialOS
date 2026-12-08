# Two-unit hardware and software audit (2026-12-08)

Neither unit was modified during this inventory.

- **Pi 4 (unit 01):** inspected read-only over SSH. The 24 h Bluetooth baseline (build 5ff110d, ends 12-09 08:11 CST) was not touched.
- **Pi 5 (unit 02):** read-only SSH audit, 12-08 17:07–17:20 CST, using the key the owner installed.
  - Every script was piped over SSH, so no file was written to the Pi 5.
  - Nothing was installed, deleted, restarted, enabled or reconfigured.
  - No microphone or camera was opened. Audio state was read from `/proc/asound` and `wpctl status` only.
  - Logs were **counted, never printed**: line counts, marker counts and tag counts only.
  - Tool: `tools/device_audit.py` (run as `sudo python3 -I -` from stdin) plus inventory commands.

| Unit | Address | Proposed role |
|---|---|---|
| Unit 01: Raspberry Pi 4 | 192.168.1.203 | **Permanent development and demonstration unit.** Paired with the founder's personal iPhone (the test phone) |
| Unit 02: Raspberry Pi 5 | 192.168.1.156 (`motibeamos.local`) | **Pilot 01 accessibility installation** (owner decision 12-08). The participant has not received equipment and has never paired a phone with either unit |
| Unit 03 | (to be purchased) | See [UNIT_03_BOM.md](UNIT_03_BOM.md) |

## 1. Side-by-side inventory (confirmed)

| Item | Unit 01 (Pi 4) | Unit 02 (Pi 5) | Matters because |
|---|---|---|---|
| Board | Raspberry Pi 4 Model B Rev 1.5 | **Raspberry Pi 5 Model B Rev 1.1** | |
| Memory | 4 GB | **8 GB** (0.8 GB used, 7.1 GB available) | Headroom for a future Chromium WebRTC call screen |
| Storage | 128 GB microSD, 8 % used | 128 GB microSD, 8 % used (7.9 GB); 2 GB zram swap | |
| Firmware | EEPROM 2025-05-08 | **EEPROM update available**. Not applied | Apply only during the clean install, with approval |
| Power | Throttle 0x0; supply model not readable | Throttle 0x0 this boot. **Supply negotiated 5,000 mA** (5 A capable, so the official 27 W class). EXT5V = 5.14 V. `usb_max_current_enable=1` | Pi 5 power is adequate |
| Cooling / temperature | Passive, 62 °C | **No fan detected** (no fan hwmon or cooling device). **67 °C** at idle-to-light load (wall at about 48 % of one core). The owner's thermal log (2026-04-20 to 04-23, 8,417 rows) shows avg 72 °C and **max 81.8 °C**, with throttle flags 0xe0000/0xe0008: the soft temperature limit and frequency capping occurred | **Add an Active Cooler before pilot use.** It sits in projector heat |
| OS | Debian 13 trixie, kernel 6.12.75 (`rpi-v8`), labwc, autologin | Debian 13 trixie, **kernel 6.12.47** (`rpi-2712`), labwc and X sessions installed, autologin | Same release. The Pi 5 is behind on updates |
| Python | 3.13.5; pygame 2.6.1, requests, numpy (apt); vosk and others in `~/.local` | 3.13.5; pygame 2.6.1, requests 2.32.3, numpy 2.2.4, flask 3.1.1, dbus 1.4.0, gi 3.50.0 (all apt). **User site empty. Vosk, sounddevice, websockets, scipy not installed.** Unused venv `~/motibeam-env` holds pygame only | The Pi 5 cannot run speech recognition as installed |
| Key apt versions vs `CLEAN_INSTALL.md` pins | Pinned set | bluez 5.82-1.1+rpt1 (pin matches); pipewire 1.4.2-1+rpt**1** (pin rpt3); wireplumber 0.5.8-2 (match); python3-requests …-5 (pin …-5+deb13u1); **chromium 142** installed | Bring to the pinned versions during the clean install |
| Projector | EDID `MST` "Project TV" (2014), 1280×720 preferred | **EDID `WSX` "SGD SX8" (2016), 1920×1080 preferred**, 70×39 cm. Framebuffer 1920×1080; `config.txt` also forces `hdmi_mode=85` (720p) and a 1280×720 framebuffer (conflicting lines) | Two different projector models. The wall scales to the framebuffer (`6d17ff4`) |
| Speaker / speakerphone | HDMI; 3.5 mm jack; Jieli USB microphone (deauthorized) | **Anker PowerConf S330** (USB 291a:3308, full speed, ALSA card 2). Default PipeWire sink **and** source. HDMI sink muted. No 3.5 mm jack on the Pi 5 | See §3: playback is independent of capture |
| Microphone | Deauthorized at USB level plus udev rule | **S330 microphone present and authorized**. Capture PCM `pcmC2D0c` **closed**; ALSA capture status Stop; **no process holds a capture device**. No udev block | Needs a capture block that keeps playback; see §3 |
| Camera | None | **None** (`rpicam-hello`: no cameras). `/dev/video19+` are SoC codec/ISP nodes; none open | |
| Input | None attached | **Telink USB receiver** (wireless keyboard/mouse/remote) and the S330's HID buttons (volume, mute) | The Telink receiver can serve as the local Accept/Decline input |
| Bluetooth | BCM4345C0 family, HCI 5.0. Paired with the founder's personal iPhone; baseline running | **Same chip (BCM4345C0, firmware 003.001.025).** `bluetooth.service` **disabled and inactive**; controller DOWN; **0 pairings**. The kernel reported the Broadcom **default** device address at boot | ANCS needs Bluetooth enabled. **Verify a unique controller address after enabling**: two units must not share the default |
| Network | Wi-Fi; Ethernet down | Wi-Fi; Ethernet down | |
| Listening ports | 22; 5555 legacy CircleBeam; 5900 wayvnc; 111 rpcbind; 631 local | **22; 5555 legacy CircleBeam (python3, all interfaces); 5900 wayvnc; 111 rpcbind**; mDNS | Same hardening as the Pi 4 |
| Running services to review | wayvnc, rpcbind/nfs-blkmap, CUPS, ModemManager | **Same set**: wayvnc + wayvnc-control, rpcbind + nfs-blkmap, cups + cups-browsed, ModemManager | |
| Wall program | `motibeam.service` → `spatial_os.py` (9 uncommitted lines), `tee /tmp/motibeam.log` | **Started from the desktop autostart** (`~/.config/autostart/motibeam.desktop`, SDL x11 loop). Stdout goes to `~/.xsession-errors` (mode 600, 24 MB since 12-05, almost all `[FRAME]` lines). **`motibeam.service` is disabled but stuck in `Restart=always`**: NRestarts = 25,804, because the autostart instance holds the single-instance lock. Each attempt rewrites `/tmp/motibeam.log` (mode 644, one line) | Two launchers. The pilot install keeps exactly one (systemd) |
| Repo | Checkout + uncommitted hook; reconciled in `pilot01/live-checkpoint-20261208` | `~/motibeam-spatial-os` on **`pi5/play-tone` @ 7ec2bbb** (2026-12-05), **on GitHub**. Tracked code **matches the commit** (no modifications, no stashes). **41 untracked files**, all `spatial_os.py` backup copies plus `launch_motibeam.sh` | Reproducible from git. Backups stay on the original card |
| Stray code | `~/voice_pipeline.py`, `~/presence_node.py` and others were loaded (fixed on the deploy branch) | `spatial_os.py` does `sys.path.insert(0, '/home/motibeam')`, so **`presence_node` loads from `~/presence_node.py`** (110 lines, April 2026), not the repo's. Also loose: `presence_node_patch.py`, `presence_server.py`. `voice_pipeline` resolves to the repo copy | Same defect as the Pi 4; fixed by the deploy branch's loader |
| Other installs on the card | | Disabled units `motibeam-app.service` and `motibeam-spatial-os.service` point to a missing `~/MotiBeam-OS`. Old backups: `MotiBeam-OS-backup-20251126-0719` (1.8 MB), `motibeam-spatial-os_backup_20251210_155112` (59 MB), two tarballs (19 MB, 4 KB) | Leave on the original card; do not carry over |
| Notification Beam | V0.2.1 running (ANCS observer, advertising, bridge, cards) | **Not installed** (no ancs4linux, no bridge) | Full install and its own baseline needed |
| CircleBeam | Legacy link connected to the Pi 5 | **Legacy listener on 5555 with an established connection from the Pi 4.** Log tags since 12-05: 173 `[Presence]`, 33 `[CALL]`, 15 `[STATE]` (contents not displayed) | The link drops when the Pi 4 deploys presence-off on 12-09; the Pi 5 keeps listening |

## 1a. Privacy checks on the Pi 5 (counts only; contents not displayed)

| Check | Result |
|---|---|
| Microphone capture open now | **No.** No process holds a capture device; S330 capture PCM closed |
| Speech recognition possible | **No, as installed.** Vosk is not importable by the wall's Python (system or user site). The repo `voice_pipeline.py` is reachable by import and contains transcript prints (3), so this must stay off structurally, not only by a missing library |
| `[Voice:HEARD]` / `[Voice:MATCH]` transcript lines | **0** in `~/.xsession-errors`, `~/motibeam_boot.log`, `/tmp/motibeam.log` and the persistent journal |
| `[Voice]` status lines | 2 since 12-05: one start-type and one failure-type message (not displayed) |
| `WELLNESS_RESPONSE` / `EDUCATION_ANSWER` lines | **0** in all of the above and the journal |
| Camera open | No; no camera fitted |
| Tracebacks in the session log | 0 |
| Log permissions | `~/.xsession-errors` 600 (good). `/tmp/motibeam.log` 644 but holds only the restart loop's one-line lock message |

`device_audit.py` result: 6 FAIL lines.
- The 4 FAILs about home-directory imports, the stray module and port 5555 (listener and connection) are all caused by the old code, which has no switches.
- 1 FAIL is the log mode.
- The remaining WARN lines cover unset privacy environment, no udev microphone block, and the services to review. The no-capture and no-transcript checks pass.

## 2. CircleBeam: what actually works

Source reviewed:
- repo `presence_node.py` (314 lines);
- the stray `~/presence_node.py` (110 lines on each Pi);
- stray `presence_client.py` and `presence_server.py`;
- `receiver.py`;
- the CircleBeam screens in `spatial_os.py`.

| Capability | State | Evidence |
|---|---|---|
| Presence signaling: call, accept, decline, end | **Works on the same LAN only**, legacy protocol | JSON over TCP 5555. The Pi 4 → Pi 5 connection was observed established on 12-08 from both ends |
| Incoming-call tone | Works on the Pi 5 | `pi5/play-tone` (7ec2bbb): `_play_tone` through pygame mixer on `hw:2,0` (the S330) |
| Nudges | **Works on the same LAN**, legacy | `NUDGE` |
| Wellness and education answers | Sent to the peer in clear text | None recorded in the Pi 5's logs or journal (0 markers) |
| Audio | **Absent** | No call audio code. The S330 microphone is not used by CircleBeam |
| Video | **Absent** | No camera |
| Contact management | **Hardcoded** | `peer_host="raspberrypi.local"` / `"motibeamos.local"` chosen by Pi role |
| Cross-network | **Absent** | mDNS/LAN only |
| Authentication / encryption | **None** | |
| Compatibility | Both Pis run the same 110-line stray module (home-directory import), which is why they interoperate | The repo's framed 314-line module is not what either unit runs |

Conclusion (unchanged):
- The legacy channel is a working LAN demo of call screens, tones and nudges. It is not a communication system.
- The code is preserved. It stays disabled for residential use.

## 3. Pi 5 audio: Anker S330

Observed configuration:
- **Playback.** pygame opens `hw:2,0`, ALSA playback, S24_3LE, 48 kHz; the stream was RUNNING.
  - PipeWire also routes the wall's stream (`python3.13`) to the S330 playback ports.
  - The HDMI sink is muted.
- **Capture.** It is a separate PCM (`pcmC2D0c`, S16_LE stereo, 48 kHz) on a separate USB interface (`3-1.4:1.3`). It was **closed** while playback ran.
  - PipeWire lists the S330 as the default source, but has not opened it.
- **USB interfaces:**
  - `:1.0` and `:1.2`: audio control;
  - `:1.1`: playback stream (out, plus its feedback endpoint);
  - `:1.3`: capture stream;
  - `:1.4`: HID buttons.

**Playback can run independently of capture: confirmed by observation** (capture closed while playback ran). Unlike the Pi 4's separate Jieli microphone, the S330 microphone and speaker are **one USB device**. Deauthorizing the whole device, as on the Pi 4, would also remove the speaker.

Capture-block options for the pilot. None are applied; each needs approval and a bench test.

| Option | Blocks | Keeps playback | Notes |
|---|---|---|---|
| A. udev rule: S330 capture node (`pcmC*D*c`, vendor 291a) owned by root with mode 0000 | Every non-root process, including PipeWire and the wall | Yes (playback node untouched) | Recommended layer 1. Re-applied at every boot and replug |
| B. WirePlumber rule: S330 profile `output:analog-stereo` only, no source node | PipeWire clients | Yes | Recommended layer 2. Does not stop direct ALSA access, hence A |
| C. USB **interface** deauthorization of `:1.3` only | Kernel level, all users | **Unverified.** `snd-usb-audio` may tear down the whole card when one interface goes | Bench test only, with approval, at a time the participant is not relying on the unit |
| D. The S330's physical mute button | Hardware | Yes | Visible red indicator; not a software guarantee |

Pilot recommendation: A + B, then verify the following.
- The capture node cannot be opened by `motibeam`.
- The wall's tones still play.
- `device_audit.py` reports no openable capture device.

Also tell the participant about D.

## 4. Compatibility with the Pi 4 notification architecture

| Component (Pi 4) | Pi 5 status | Work needed |
|---|---|---|
| BlueZ 5.82 + BCM4345C0 controller | Same version and chip | Enable `bluetooth.service`; confirm a unique controller address; apply the same `main.conf`/WirePlumber Bluetooth-audio-off settings |
| ancs4linux (patched, `/opt/ancs4linux/venv`, `--no-deps`) | Not installed. Its dependencies `python3-dbus` and `python3-gi` are installed | Install from the pinned commit per `CLEAN_INSTALL.md` |
| Notification bridge + `notification_cards.py` | Not installed | Install from the deploy commit |
| `spatial_os.py` wall | Older branch (`pi5/play-tone`), with stray-module loading | Install the deploy commit; keep the Pi 5 tone behaviour by merging `7ec2bbb`'s tone change into a reviewed branch (owner review) |
| Privacy drop-in (voice/presence/weather off, `PYTHONNOUSERSITE`, `UMask`) | Absent | Install |
| Audible alerts | S330 via `hw:2,0` (hardcoded card number) | Select the device by name, not by number |
| Display | 1920×1080 projector; conflicting `config.txt` lines | Choose one mode; check the cards' legibility at the projection distance |
| `device_audit.py` gate | Runs unchanged on the Pi 5 | Add the S330 capture-block check |

No blocker found. The Pi 5 has the same OS release, the same BlueZ, the same Bluetooth chip family and the same Python stack.

## 5. What the Pilot 01 accessibility installation can reuse from the Pi 5

| Reuse | Reason |
|---|---|
| Pi 5 8 GB board | Confirmed healthy; power adequate |
| Power supply | Negotiates 5 A; 5.14 V; no under-voltage this boot |
| Projector (SGD SX8, 1080p) | Working on HDMI-A-1 |
| Anker S330, **as speaker** | Playback independent of capture; capture blocked per §3 |
| Telink wireless receiver | Local input for navigation and future Accept/Decline |
| OS release and apt Python stack | Same as the Pi 4; versions brought to the pins |
| Bluetooth controller | Same family as the Pi 4; needs its own baseline |

| Do not reuse | Reason |
|---|---|
| Current software install on the card | Old branch, home-directory imports, legacy presence on 5555, two launchers with a restart loop, 41 backup copies, old unrelated services |
| The current microSD card as the pilot card | Keep it untouched as the rollback and as the original prototype |
| Backups, tarballs, thermal log, session logs | Original-prototype material; stays on the original card |

| Add | Reason |
|---|---|
| Active Cooler | No fan. Up to 81.8 °C with soft-limit flags in April |
| New microSD | Clean install without touching the original card |

## 6. Readiness comparison

| Area | Unit 01 (Pi 4) today | Unit 02 (Pi 5) today |
|---|---|---|
| Hardware | Ready | Ready **except cooling** |
| Power | OK | OK (5 A) |
| Notification Beam (ANCS) | **Running, V0.2.1, 24 h baseline ending 12-09** | Not installed; Bluetooth off; never paired |
| Privacy: microphone | Hardware deauthorized + udev | Not open, no recognition library. **No hardware or udev block yet** |
| Privacy: stray modules / user site | Fix deploys 12-09 | Same defect present |
| Privacy: legacy presence on 5555 | Turns off 12-09 | Still listening (old code has no switch) |
| Transcripts stored | 211 journal lines (kept, per owner) + copies listed in `PRIVACY_VOICE_INPUT.md` | **0 found** |
| Remote access hardening | Prepared, applies 12-09 | Same services running; not prepared on the unit |
| Reproducibility | Checkpoint + deploy branch | Code matches a pushed commit; install not reproducible (autostart + disabled-but-looping service) |
| **Overall** | Development unit, working; founder's test phone | **Needs clean install, cooler, capture block, Bluetooth bring-up and a 24 h baseline** |

## 7. Recommended implementation sequence

| # | Step | Approval needed | Est. |
|---|---|---|---|
| 1 | 12-09: Pi 4 runbook unchanged (baseline report, export, privacy deploy, tests, remote lockdown, reboot test) | Already approved | morning |
| 2 | Order an Active Cooler and a new microSD for the Pi 5 (and unit 03 parts, [UNIT_03_BOM.md](UNIT_03_BOM.md)) | **Purchase** | — |
| 3 | Pi 5: shut down; label and store the original card; fit the cooler and the new card | Shutdown of the Pi 5 | 30 min |
| 4 | Clean install, pilot profile, on the new card (deploy commit; ancs4linux pinned; privacy drop-in; S330 capture block A+B; one launcher). EEPROM update | Install on the new card | ½–1 day |
| 5 | Acceptance: `device_audit.py` with no FAIL; tones on the S330; capture node not openable; unique Bluetooth address; under 75 °C under load | — | 1 h |
| 6 | Bench-pair the founder's test iPhone to the Pi 5; titles-only cards. Pi 4 Bluetooth **temporarily isolated** (stopped, not unpaired) only during same-phone tests | — | 1 h |
| 7 | 24 h Bluetooth baseline on the Pi 5 | — | 24 h |
| 8 | Handover: the participant pairs **their own** phone to the Pi 5 at installation (fresh bond). The founder's phone stays paired to the Pi 4, which stays fully operational | Owner + participant | 1 h |
| 9 | Before handover: remove the founder's phone bond from the Pi 5 and reset its evaluation state (founder data never ships). Pi 4 continues as the development unit; CircleBeam v2 M1 between the units ([CIRCLEBEAM_TWO_UNIT_TEST_PLAN.md](CIRCLEBEAM_TWO_UNIT_TEST_PLAN.md)) | Dev profile | 3–5 days |

## 8. What to duplicate for more units

| Duplicate | Do not duplicate (per unit, generated on the unit) |
|---|---|
| Pi 5 8 GB + 5 A PSU + Active Cooler; projector model; S330 or another USB speaker | Bluetooth bonds and the phone pairing |
| OS release and pinned packages (`CLEAN_INSTALL.md`) | SSH host keys (fresh on first boot) |
| Wall and Notification Beam code from a git commit | SSH authorized keys and Wi-Fi credentials |
| Systemd units, privacy drop-ins, udev capture block | Device identity keys (future CircleBeam) |
| Profile config example (dev or pilot) | Notification logs, dashboards, evidence, reliability state |
| `device_audit.py` acceptance gate | Household names, contacts, town or weather location |
