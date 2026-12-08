# Voice input privacy containment (2026-12-08)

> **Unit roles (owner, 2026-12-08 evening):** the Pi 4 described here is the permanent development and demonstration unit, paired with the founder's personal iPhone. Pilot 01 will be the Pi 5 (`pilot01/pi5-install`). The pilot participant has never paired a phone with either unit. The 12-09 Pi 4 runbook is unchanged.

Branch `privacy/voice-input-off` (from `origin/pi4/i-call-dad` b12a9db; reviewed at 17dbf5f). Deploy branch: `pilot01/privacy-deploy` (rebased onto the live checkpoint 7064b76; deploy commit 21dd093). Not merged.
The code fix is **not yet deployed** to the pilot Pi; the live Pi is contained
by configuration only (below).

## Finding

The legacy CircleBeam wake-word listener was running on the pilot Pi 4 inside
the wall program (`spatial_os.py`). It held the USB microphone (card 3,
capture-only) open continuously, ran Vosk speech recognition on everything,
and printed every recognised phrase as `[Voice:HEARD] ...` to stdout. Stdout
went through `tee` to `/tmp/motibeam.log` (mode 0644, readable by every user)
and to the persistent systemd journal. There was no setting to switch it off.

The module actually loaded was **not** the repo's `voice_pipeline.py`:
`spatial_os.py` puts `/home/motibeam` first on `sys.path`, so a stale
untracked copy, `~/voice_pipeline.py` (April 2026), was imported instead.
That copy ignores `VOSK_MODEL_PATH` and opens `hw:3,0` directly.

## Live containment on the pilot Pi (times CST)

| Time | Action | Reversal |
|---|---|---|
| 13:56:47 | `/tmp/motibeam.log` verified a regular file owned by `motibeam`, then `chmod 600` | `chmod 644` |
| 13:57:34 | systemd drop-in `/etc/systemd/system/motibeam.service.d/90-voice-input-disabled.conf`: `MOTIBEAM_VOICE_INPUT_ENABLED=false` (read by the code fix) and `VOSK_MODEL_PATH` to a missing path (stops the repo pipeline only) | delete file, `daemon-reload` |
| 13:57:36 | USB microphone deauthorized (`authorized=0`): the capture device disappeared, so capture stopped at once | write `1` to the same attribute |
| 13:58:49–13:59:03 | **Controlled restart of `motibeam.service` only** (wall display down about 15–20 s). Needed because the orphaned listener thread then spun at 99 % of one CPU core. The log was copied first (owner-only) because the restart's `tee` truncates it. | n/a |
| 14:01 | udev rule `/etc/udev/rules.d/90-motibeam-no-voice-mic.rules` keeps the microphone (USB 4c4a:4155) deauthorized after a reboot | delete file, `udevadm control --reload` |

Not touched: `ancs4linux-advertising`, `ancs4linux-observer`,
`motibeam-notification-bridge`, `bluetoothd`, pairings, Wi-Fi.
All stayed active with `NRestarts=0` (active since 08:08).

### Verification after containment

- `/dev/snd` has no capture device (no `pcmC*D*c` node).
- No process has a capture device open: all `/proc/*/fd` checked.
- The new wall process reports `[Voice] Mic not ready ... running without voice`.
- Zero `[Voice:HEARD|MATCH|NO_MATCH]` lines in the new `/tmp/motibeam.log`; the file stays mode 600.
- Load average fell from about 1.6 to about 1.3, because Vosk is no longer running.

## Code fix (this branch)

- `voice_input.py`: the single switch. Voice input is on **only** when
  `"voice_input_enabled": true` (the JSON boolean) is set in
  `~/.config/motibeam/notification_beam.json`. Everything else means off:
  - the key absent (every existing installation);
  - `false`, `"true"`, `1` or any other value;
  - a missing or corrupt config file;
  - `MOTIBEAM_VOICE_INPUT_ENABLED` set to anything except `true`.

  The environment variable can only switch voice input off.
- `spatial_os.py`: no voice module is imported unless the switch is on. When it
  is on, the pipeline is constructed through `voice_input.start_voice`, which
  loads the repo's `voice_pipeline.py` by path, never a stray copy on
  `sys.path`. The render loop is unchanged.
- `voice_pipeline.py`:
  - `[Voice:HEARD]`, `[Voice:MATCH]` and `[Voice:NO_MATCH]` are removed. The
    only diagnostic is `[Voice] command=<ID> match_ms=<n>`. Unmatched speech
    logs nothing.
  - Stream errors log the exception type only.
  - `VoicePipeline.start()` re-checks the switch and refuses to open the
    microphone when it is off (defence in depth).

### Tests

`python3 -m unittest tests.test_voice_input -v`: 13 tests. They pass on the Mac
and on the Pi (run from a temporary folder, nothing installed). Fake `vosk` and
`sounddevice` modules count every attempt to open a capture stream.

- Absent, false, non-boolean or corrupt settings mean off. The environment
  variable can only switch it off.
- When off, `start_voice` and `VoicePipeline.start()` open no stream, and no
  voice module is imported.
- When on, the log contains only the command ID, never the spoken words (a
  secret word is checked for). Unmatched speech logs nothing.
- Static checks:
  - no `print` of transcript variables;
  - every voice or audio-capture import in `spatial_os.py` sits behind `VOICE_ENABLED`;
  - no direct `VoicePipeline(` construction.

Mutation-checked: making absent mean on, restoring the `[Voice:HEARD]` print,
and adding an unguarded import each make the tests fail.

The audible prototype (`v0.2.3-audible`) has a matching test,
`tests/test_audible_no_mic.py`. It fails if any audible module imports a
capture or recognition library, or if any command line names a recording tool.

## 12-09 runbook (owner decision 12-08: presence OFF on the pilot Pi)

Every step falls **between** the end of the baseline and the start of the
Bluetooth logger-only stage. Each step that changes the Pi has a rollback.

| # | Step | Command / evidence | Rollback |
|---|---|---|---|
| 1 | 08:13 baseline ends; raw snapshot; 24 h report (full, pre 08:11:43–13:57:36, post 13:59:03–end) | `tools/reliability_report.py` (bt-reliability) | n/a |
| 2 | Privacy-safe evidence export | `tools/privacy_safe_export.py` → gate PASS required | delete export dir |
| 3 | Deploy privacy commit (wall restart only) | `deploy/pilot01/deploy_privacy.sh <COMMIT>`: refuses before the baseline ends, without an export, or with Bluetooth down | `deploy/pilot01/rollback_privacy.sh <backup>` (rehearsed 12-08: byte-identical restore) |
| 4 | Tests on the Pi (real fonts and dependencies, `nice -n 19`) | `python3 -m unittest tests.test_voice_input`; `SDL_VIDEODRIVER=dummy python3 -m unittest tests.test_presence_off_navigation` | n/a |
| 5 | Remote control off (VNC; Pi Connect masked). SSH kept | `deploy/pilot01/remote_access.sh apply remote` | `remote_access.sh rollback <state>` |
| 6 | Restart validation | `device_audit.py --expect-commit <COMMIT>`: no FAIL; no listener on 5555, no connection to :5555; microphone none; env switches PASS; wall visible through the existing LAN viewer (no screenshots saved); dashboard state file updating; a test text shown | step 3 rollback |
| 7 | Approved reboot test (annotated non-measurement window) | the same audit after boot; the microphone stays deauthorized; the iPhone reconnects automatically (link `synced`, ANCS subscribed); dashboard back; time to first notification recorded | n/a |
| 8 | Only then: Bluetooth logger-only stage 1 (≥ 12 h) | per `BT_ADVERTISING_PLAN.md` | per plan |

Not in this window (prepared, needs a go-ahead):
`remote_access.sh apply unused` (rpcbind/NFS, CUPS, ModemManager) and moving
the wall into `/opt/motibeam/wall` (`CLEAN_INSTALL.md`).

## Transcript copies (counts only; contents not displayed)

| Location | Transcript lines | Access | Proposed action |
|---|---|---|---|
| Preserved copy of the original log (`~/backups/privacy-containment-*/`) | 211 | 600, in a 700 directory | delete (redacted copy kept as engineering evidence) |
| Persistent systemd journal, `motibeam.service` | 211 | root + `adm` group (the `motibeam` user is in `adm`) | **Kept: the journal is not deleted.** It cannot be edited line by line, and it holds the Bluetooth baseline evidence. Options for a separate decision: (a) take `motibeam` out of the `adm` group so only root can read it; (b) let journald's size limit age it out (about 50 MB used of a much larger limit, so this would take months); (c) after the export, remove only the archived file covering 06:49–14:00, which also removes that period's Bluetooth logs (the redacted export keeps them). |
| `~/backups/evidence-baseline-20261208-082502/journal_boot0.txt` (this morning's evidence snapshot) | 50 | 600 | remove those lines in place |
| `~/.bash_history` | 1 (type not inspected) | 600 | remove that line |
| Live `/tmp/motibeam.log` | 0 (truncated by the restart after the copy was made) | 600 | none |
| Code, `CLAUDE.md`, `.pyc` | marker strings only, no transcripts | n/a | none |
| Mac (`~/src`, project folder, backups, Downloads) | 0 | n/a | none |
| Pi 5 receiver (192.168.1.156) | **not checked**: no SSH access | n/a | check needed |

Cleanup script (dry run by default; prints paths and counts only):
`~/backups/privacy-containment-*/cleanup_transcripts.sh`. With `--apply` it
changes files only. It **never** touches the systemd journal: the owner
instructed not to delete the entire journal, and the journal cannot be edited
selectively. Nothing has been deleted; `--apply` needs separate owner
authorization.

## Other microphone code on the Pi (not running)

`~/test_voice.py` and `~/test_voice2.py` are manual Vosk test scripts. `~/.asoundrc`
routes the default capture device to the USB microphone. None of these runs
automatically. With the microphone deauthorized, none can capture.
