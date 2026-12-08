# Read-only audit procedure: CircleBeam Pi 5 (192.168.1.156)

Purpose: find out whether the second Pi captures audio or video, stores
transcripts, loads unversioned code, or exposes network services. **The
procedure changes nothing on the Pi 5.** It prints paths, counts, states and
ports only, never log or message content.

Status: **run 2026-12-08 17:07–17:20 CST** with option B (owner-installed key).
Scripts were piped over SSH, so nothing was written to the Pi 5. Findings are in
[TWO_UNIT_AUDIT.md](TWO_UNIT_AUDIT.md).

## Option A: the owner runs it at the Pi 5 (keyboard or their own SSH)

1. Copy `tools/device_audit.py` from branch `privacy/voice-input-off` onto
   the Pi 5, for example on a USB stick or with
   `scp tools/device_audit.py motibeam@192.168.1.156:/tmp/`. Read it first: it
   only reads files and runs `git status`, `ss`, `systemctl` and `journalctl`.
2. Run:

   ```bash
   sudo python3 -I /tmp/device_audit.py --repo ~/motibeam-spatial-os > /tmp/pi5_audit.txt; echo rc=$?
   ```

3. Send back `/tmp/pi5_audit.txt`. It contains no message or transcript
   content. Then delete the two files in `/tmp`.

## Option B: Claude runs it over SSH (needs one approval)

The owner adds the Mac's public key to the Pi 5's
`~motibeam/.ssh/authorized_keys`, typing the password themselves. Claude then
runs exactly the command above via `scp` and `ssh`, and removes the files
afterwards. No other command is run without approval.

## What the report answers

| Question | Report lines |
|---|---|
| Is a microphone or camera open now? | `microphone capture open`, `camera/video device open` |
| Is voice recognition configured on? | `config voice_input_enabled`, capture libraries referenced |
| Are transcripts stored? | `transcript marker lines in file` / `in systemd journal` (counts) |
| Is unversioned code loaded? | `module loaded from outside the repo`, `uncommitted`/`untracked code` |
| What does it expose or connect to? | `listening on network`, `established TCP` |
| Unneeded services? | `service to review` |

## Expected findings to check specifically

- The Pi 5 accepts unauthenticated TCP 5555 from the pilot Pi and receives
  `WELLNESS_RESPONSE` and `EDUCATION_ANSWER` data. Does it log or store them?
  The report shows the log files that contain markers. To answer the
  wellness/education question without reading content, a follow-up counts the
  lines containing `WELLNESS_RESPONSE` or `EDUCATION_ANSWER` in the wall log
  and journal.
- Per `CLAUDE.md`, the Pi 5 runs commit `6d17ff4` and has two stashes. The
  report shows uncommitted code.
- If the Pi 5 has its own microphone and an older `voice_pipeline.py`, the same
  containment applies: deauthorize the microphone, add a udev rule and deploy
  the switch. This would be done only with approval.
