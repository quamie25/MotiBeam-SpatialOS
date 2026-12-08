# Privacy and provenance audit: pilot Pi 4 (2026-12-08 14:00–14:30 CST)

Read-only. Nothing was changed by this audit; the containment changes made
earlier are recorded in [PRIVACY_VOICE_INPUT.md](PRIVACY_VOICE_INPUT.md).
Tool: `tools/device_audit.py` (re-runnable; prints paths, counts, states and
ports only, never log or notification content).

## 1. Modules actually loaded by `spatial_os.py`

Each import was resolved with the wall's real `sys.path`, where
`spatial_os.py` puts `/home/motibeam` first. No project code was executed.

| Module | Resolves to | Intended | Status |
|---|---|---|---|
| `voice_pipeline` | `/home/motibeam/voice_pipeline.py` (untracked, April 2026) | repo `voice_pipeline.py` | **stray copy loaded** (contained: microphone deauthorized) |
| `presence_node` | `/home/motibeam/presence_node.py` (untracked, 110 lines, April 2026) | repo `presence_node.py` (314 lines, heartbeat/reconnect) | **stray copy loaded**, live |
| `notification_cards` | repo dir, **untracked** file | should be committed | not version-controlled |
| `spatial_os.py` | repo, **9 uncommitted lines** (notification-card hook) | should be committed | not version-controlled |
| `pygame`, `requests`, `numpy` | `/usr/lib/python3/dist-packages` (apt) | apt | OK |
| `vosk`, `sounddevice`, `websockets`, `scipy`, ... | `~/.local/lib/python3.13/site-packages` (pip --user) | not needed while voice is off | importable by the wall; should be blocked |

Other loose code in `/home/motibeam` that would be importable while the home
directory is on the path: `ancs_listen.py`, `ancs_probe.py`,
`presence_client.py`, `presence_server.py`, `test_voice.py`, `test_voice2.py`.

**Fix (branch `privacy/voice-input-off`):**
- `spatial_os.py` no longer adds the home directory to the path, and strips it
  if it is present.
- `voice_input.py` and `presence_node.py` are loaded by absolute path from the
  repository.
- `voice_pipeline.py` loads its own switch by path and ignores a planted
  `voice_input` in `sys.modules`.
- The deployment adds `PYTHONNOUSERSITE=1` to the wall service, so user
  site-packages are not importable. All wall dependencies are apt packages, as
  verified with `python3 -s`.
- Tests plant shadow copies of `voice_input`, `presence_node` and
  `voice_pipeline` on the path and prove none of them loads.

## 2. Audio

- Capture: no capture device exists (the USB microphone is deauthorized), and
  no process holds one.
- Playback: only the wall holds HDMI playback (`pcmC0D0p`).
- PipeWire `filter-chain` runs with no user configuration, so it has no effect.
- WirePlumber has Bluetooth audio disabled (`90-motibeam-no-bt-audio.conf`).

## 3. Camera

`vcgencmd`: camera supported=0, detected=0. The `/dev/video1x` nodes are the
SoC codec/ISP devices. No process holds a video or media device.

## 4. Network and presence data

| Listener | Process | Exposure | Assessment |
|---|---|---|---|
| TCP 5555 on 0.0.0.0 | wall (`presence_node`, stray copy) | LAN, **no authentication** | Connected to the Pi 5 (192.168.1.156:5555). Sends `PRESENCE_CALL`/`NUDGE`/`ACCEPT`/`DECLINE`/`END`, plus `WELLNESS_RESPONSE` (check-in answers) and `EDUCATION_ANSWER` when those screens are used. **Presence/health data leaves the device.** |
| TCP 5900 on all interfaces | `wayvnc` | LAN | Remote screen access. Covered by the earlier VNC hardening item. |
| TCP/UDP 111 on all interfaces | `rpcbind` (+ `nfs-blkmap`) | LAN | NFS is not used. Candidate to disable. |
| TCP 22 | `sshd` | LAN | Needed for maintenance. Keep it LAN-only. |
| UDP 5353 | `avahi-daemon` | LAN | mDNS. The presence code uses `.local` names. |
| 127.0.0.1:631 | `cupsd` | local only | Printing is not used. Candidate to disable. |

Outbound calls from the wall:
- `https://wttr.in/<town>` weather: sends the configured town name and the Pi's
  public IP to a third party.
- OpenWeather: only if `OPENWEATHER_API_KEY` is set (it is not).
- A UDP "connect" to 8.8.8.8 to find the local IP. This sends no packet.

The notification bridge and ANCS daemons make no network connections.

## 5. Services (running) to review

Not needed for the pilot and suggested to disable, each reversible with
`systemctl enable --now`. **Not changed: each needs approval.**
- `rpcbind` and `nfs-blkmap`
- `cups` and `cups-browsed`
- `ModemManager`: it probes serial devices
- `wayvnc` and `wayvnc-control`: restrict per the VNC item

Also present but not running: `cloud-init`, `glamor-test` and `rp1-test`
(stock). `~/.config/autostart/motibeam.desktop.bak` is inactive.

## 6. Logs that recorded private data

Counts only:

| Location | Lines |
|---|---|
| systemd journal (`motibeam.service`) | 211 |
| preserved original log | 211 |
| 08:25 evidence snapshot | 50 |
| `.bash_history` | 1 |

Notification titles and bodies: none in any log. The bridge logs app name,
category and latency only. The ANCS observer logs the phone's Bluetooth
address, which the evidence export pseudonymises.

## 7. Recommendations (in order)

1. Deploy the privacy branch (voice off, no home-directory imports,
   `PYTHONNOUSERSITE=1`). Planned for 12-09 after the baseline export.
2. Decide on the CircleBeam presence link for the pilot: off (the branch's
   default) or on with the repo version. If on, it still needs authentication,
   a LAN-only bind and the Pi 5 audit first.
3. Commit or remove the untracked notification-card hook. Move the loose
   home-directory scripts to an archive folder outside every import path.
4. Disable `rpcbind`/NFS, CUPS and ModemManager. Restrict VNC.
5. Replace the `wttr.in` call with no weather, or make it opt-in.
6. Use `docs/CLEAN_INSTALL.md` for every future pilot device.
