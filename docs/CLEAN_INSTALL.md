# Clean installation procedure: MotiBeam Notification Beam pilot device

Goal: a pilot device that runs **only approved, version-controlled production
components**. Nothing is loaded from a home directory, nothing is installed
with `pip --user`, and voice input and the presence link are off.
Every step is reproducible from git commits and apt package versions.

Reference device: pilot Pi 4, 2026-12-08.

## 0. Bill of materials (pin these)

| Component | Source | Pinned version (2026-12-08) |
|---|---|---|
| OS | Raspberry Pi OS (Debian 13 trixie), 64-bit | kernel 6.12.75+rpt-rpi-v8, Python 3.13.5 |
| apt packages | Raspberry Pi / Debian repos | `bluez=5.82-1.1+rpt1`, `pipewire=1.4.2-1+rpt3`, `wireplumber=0.5.8-2`, `python3-pygame=2.6.1-1+b2`, `python3-requests=2.32.3+dfsg-5+deb13u1`, `python3-numpy=1:2.2.4+ds-1`, `python3-dbus=1.4.0-1`, `python3-gi=3.50.0-4+b1` |
| ancs4linux (patched) | MotiBeam patch on the upstream fork, Pi worktree branch `motibeam-base-5ff110d` (3b66e84) | venv at `/opt/ancs4linux/venv`, built `--no-deps` from that commit |
| Notification bridge and health snapshot | this repo, `deploy/notification-beam/` (branch `bt-reliability` / `ui-next`), commit 5ff110d | `/opt/motibeam/` with `VERSION` = commit |
| Wall program | this repo, release commit (after the privacy branch is reviewed and merged by the owner) | `/opt/motibeam/wall/` (read-only, root-owned) |
| systemd units and drop-ins | `deploy/notification-beam/systemd/` and `deploy/privacy/motibeam.service.d/90-privacy.conf` | copied, never edited in place |
| udev microphone block | `deploy/privacy/90-motibeam-no-voice-mic.rules` | only on devices without approved voice input |
| Configuration | `~/.config/motibeam/notification_beam.json` (an example file still has to be added to the repo: open item) | per household; `voice_input_enabled` and `presence_enabled` absent or `false` |

Not installed on pilot devices: Vosk, its model, `sounddevice`, `pip --user`
packages, the CircleBeam test scripts, VNC (unless approved), CUPS, NFS and
ModemManager.

## 1. Image

1. Flash Raspberry Pi OS 64-bit with Raspberry Pi Imager. Set the hostname, a
   strong password and an SSH key. Wi-Fi is per site.
2. Disable unneeded services:

   ```bash
   sudo systemctl disable --now rpcbind.socket rpcbind nfs-blkmap cups cups-browsed ModemManager
   ```

3. Pin the apt packages above. Hold `bluez`, `pipewire` and `wireplumber`:
   `sudo apt-mark hold bluez pipewire wireplumber`.

## 2. Components (from git only)

```bash
git clone https://github.com/quamie25/MotiBeam-SpatialOS.git /tmp/src && cd /tmp/src
git checkout <RELEASE_COMMIT>
git status --porcelain            # must be empty
```

- Install the wall program by copying a clean export. The working copy is
  never used:
  `git archive <RELEASE_COMMIT> | sudo tar -x -C /opt/motibeam/wall`, then
  `sudo chown -R root:root /opt/motibeam/wall`. The `motibeam` user can read
  it but not change it.
- Install the bridge and health snapshot into `/opt/motibeam/` the same way,
  and write `VERSION`.
- Build ancs4linux into `/opt/ancs4linux/venv` from its pinned commit
  (`pip install --no-deps`).
- Copy the systemd units and drop-ins. The wall unit must set
  `WorkingDirectory=/opt/motibeam/wall`,
  `Environment=PYTHONNOUSERSITE=1`, `Environment=MOTIBEAM_VOICE_INPUT_ENABLED=false`
  and `Environment=MOTIBEAM_PRESENCE_ENABLED=false`.
- Log `/tmp/motibeam.log` with mode 600. Better, drop the `tee` and use the
  journal only.
- Install the udev rule and the WirePlumber no-Bluetooth-audio rule. Copy the
  example config.

Nothing goes into `/home/motibeam` except `~/.config/motibeam/` (config) and
`~/.local/state/motibeam/` (state).

## 3. Verify before pairing

```bash
sudo python3 -I /opt/motibeam/wall/tools/device_audit.py --repo /opt/motibeam/wall --expect-commit <RELEASE_COMMIT>
```

Acceptance: exit code 0 and no FAIL. Every line in the following list must
read PASS:
- home directory not on the import path;
- no module resolves to a stray copy;
- microphone capture open: none;
- camera/video device open: none;
- config `voice_input_enabled` and `presence_enabled`: absent or false;
- no transcript lines.

The only allowed WARN lines are services that the owner approved.

## 4. Pair and accept

Then follow the existing pairing and acceptance procedure: bond the iPhone,
confirm ANCS subscription, send a test text, run a reconnect cycle, and run a
reboot test. Run `device_audit.py` again after the reboot.

## 5. Upgrades

Only by repeating step 2 with a new release commit, followed by step 3. Never
edit files on the device. Never `git pull` in a working copy on the device.
Never `pip install --user`.

## Migrating the current pilot Pi to this layout

The current device runs from a working copy
(`~/MotiBeam-SpatialOS`, branch `pi4/i-call-dad`, uncommitted hunks) and loads
code from the home directory. The privacy branch removes the home-directory
loading. A full migration (wall program into `/opt/motibeam/wall`, loose
scripts archived) is a separate change for after the Bluetooth stages. It
needs approval and one wall restart.

## Rollback procedures (all rehearsed or reversible by construction)

| Change | Rollback | Verified |
|---|---|---|
| Privacy deploy (`deploy/pilot01/deploy_privacy.sh`) | `rollback_privacy.sh <backup dir>`: restores the previous commit, the exact working tree (including uncommitted hunks), the config, the drop-ins and the archived home scripts, then restarts the wall | Sandbox rehearsal 2026-12-08: git status and file hashes identical after rollback; only `daemon-reload` and a wall restart were issued |
| Remote access (`remote_access.sh apply remote\|unused`) | `remote_access.sh rollback <state file>`: re-enables and starts exactly the units that were enabled and active before | Stubbed rehearsal 2026-12-08 |
| Microphone block | delete `/etc/udev/rules.d/90-motibeam-no-voice-mic.rules`, reload udev, write `1` to the device's `authorized` | by construction; needs owner approval |
| Whole device | re-flash and repeat this procedure with the previous release commit; configuration from the backup | n/a |

Configuration for a new pilot unit: start from
`deploy/pilot01/notification_beam.pilot01.example.json`.
- `voice_input_enabled`, `presence_enabled` and `weather_enabled` are false.
- The dashboard shows counts only.
- Cards use `privacy_mode: "title"` (sender or app and title, no message body).
  The household can choose `"full"` with informed consent. Pilot 01 currently
  runs `"full"`, the bridge default. The deploy leaves it unchanged; changing
  it is the owner's decision.
