# Remote wall viewer (read-only)

Watch the projected MotiBeam wall live from the Mac or from an iPhone on the
same Wi-Fi. It shows the real screen (clock, dashboard, notification cards,
pending counts, connection and sync indicators) as captured on the Pi; it is
not a simulated dashboard.

```
iPhone Safari / Mac browser --HTTPS + password (LAN only)--> Mac relay (wall_relay.py)
Mac relay --SSH (key auth, encrypted)--> Pi: nice -n 10 python3 capture loop -> grim -l 1 (PNG)
```

* Nothing is installed or changed on the Pi. The capture loop exists only while
  someone has the page open; it ends 20 s after the last viewer leaves, or
  immediately when the SSH session closes.
* Frames are held in memory only (the latest one). Nothing is written to disk
  on either machine and the relay keeps no access log.
* Read-only: GET only, no keyboard or mouse input. (wayvnc, which does allow
  input, is not used.)
* Encrypted and authenticated: HTTPS (self-signed certificate created on the
  Mac) plus a user name and random password. Requests from non-private
  addresses are refused. No port forwarding, no cloud service.
* The Pi logs only when monitoring starts and stops, with the frame rate, to
  `~/.local/state/motibeam/monitoring.jsonl`. `tools/reliability_report.py`
  lists those periods and flags link drops inside them, so CPU, temperature
  and link figures stay interpretable.

## Commands (on the Mac)

```bash
~/Desktop/MotiBeam/tools/remote_viewer/wallview start      # LAN: Mac and iPhone, 1 fps
~/Desktop/MotiBeam/tools/remote_viewer/wallview start 2    # 2 fps (0.2-3 allowed)
~/Desktop/MotiBeam/tools/remote_viewer/wallview local      # this Mac only (127.0.0.1)
~/Desktop/MotiBeam/tools/remote_viewer/wallview stop
~/Desktop/MotiBeam/tools/remote_viewer/wallview status
~/Desktop/MotiBeam/tools/remote_viewer/wallview url
~/Desktop/MotiBeam/tools/remote_viewer/wallview password
```

The viewer is off unless started. It does not start at login. The first
`start` creates `~/.config/motibeam-wallview/` (mode 700) with the password,
certificate and key. These are never committed. If the file
`~/.config/motibeam-wallview/max_fps` exists, the frame rate is capped to its
value (used to limit load during reliability evaluations).

Requirements: SSH key login from the Mac to `motibeam@192.168.1.203` (already
set up), `python3` and `openssl` on the Mac. Override the Pi with
`WALLVIEW_HOST=user@host`.

## Opening it

**Mac:** `https://localhost:8765/`. Accept the certificate warning once (Safari:
Show Details, then "visit this website"; Chrome: Advanced, then Proceed). Sign
in with user `motibeam` and the password from `wallview password`.

**iPhone:** on the same Wi-Fi, open `https://<Mac LAN IP>:8765/` (printed by
`wallview url`) in Safari. Tap Show Details, then "visit this website", then
sign in. For full screen without Safari bars: Share, then Add to Home Screen,
and open it from the icon. The Mac must be awake with the relay running.

Optional, to remove the certificate warning on iPhone: AirDrop
`~/.config/motibeam-wallview/cert.pem` to the phone, install the profile
(Settings, Profile Downloaded), then enable it under Settings, General, About,
Certificate Trust Settings. The certificate is regenerated if the Mac's LAN IP
changes; repeat the step then.

The status bar above the picture shows the connection (Live, Waiting for
frames, Reconnecting to Pi, Offline), the time the frame was captured and its
age, the resolution and the frame rate. The page recovers on its own after Wi-Fi
or Pi interruptions. "Full screen" hides the bar; tap the picture to show it.

## Measured impact on the Pi (Pi 4, 1280x720, 12-08)

| Frame rate | CPU (all cores) | Temperature | Memory | Wi-Fi |
|---|---|---|---|---|
| idle (no viewer) | 25.7 % | 64.8 C | - | - |
| 1 fps | +4.6 points | +0.9 C | 33 MB | ~1 Mbit/s |
| 2 fps | +8.3 points | +2.1 C | 36 MB | ~2 Mbit/s |
| 3 fps | +14.3 points | +3.6 C (max 70.1 C) | 48 MB | ~3 Mbit/s |

Each frame is a ~125 KB PNG (`grim -l 1`, about 0.1 s CPU). JPEG is not
available in this grim build; scaling to half size cost more CPU (0.34 s) than
it saved. The Pi's Bluetooth and Wi-Fi share one radio, so higher frame rates
add radio traffic; 1 fps is the default and recommended.

## Removal / rollback

```bash
~/Desktop/MotiBeam/tools/remote_viewer/wallview stop
rm -rf ~/.config/motibeam-wallview
```

Then delete this folder. On the Pi, optionally
`rm ~/.local/state/motibeam/monitoring.jsonl` (metadata only). No Pi services,
packages or settings were changed.
