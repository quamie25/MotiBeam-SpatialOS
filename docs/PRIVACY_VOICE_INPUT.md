# Voice input privacy containment (2026-12-08)

Branch `privacy/voice-input-off` (from `origin/pi4/i-call-dad` b12a9db). Not merged.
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

## Proposed deployment (needs approval; another wall restart of about 20 s)

1. Back up `spatial_os.py`, `voice_pipeline.py` and `~/voice_pipeline.py`.
2. Apply this branch's three-file patch to the Pi working tree. It applies on
   top of the uncommitted notification-card hook: the hunks don't overlap.
3. Rename the stale `~/voice_pipeline.py` and its `__pycache__` entry to
   `*.disabled-20261208`, so nothing can import it.
4. Restart `motibeam.service` only. Check the log shows
   `[Voice] input disabled (env_off)` and that no capture device is open.
5. Keep the udev rule and the drop-in as belt and braces.

## Transcript copies (counts only; contents not displayed)

| Location | Transcript lines | Access | Proposed action |
|---|---|---|---|
| Preserved copy of the original log (`~/backups/privacy-containment-*/`) | 211 | 600, in a 700 directory | delete (redacted copy kept as engineering evidence) |
| Persistent systemd journal, `motibeam.service` | 211 | root + `adm` group | rotate and vacuum **after** tomorrow's baseline evidence export (this removes all journal history, so export and redact first) |
| `~/backups/evidence-baseline-20261208-082502/journal_boot0.txt` (this morning's evidence snapshot) | 50 | 600 | remove those lines in place |
| `~/.bash_history` | 1 (type not inspected) | 600 | remove that line |
| Live `/tmp/motibeam.log` | 0 (truncated by the restart after the copy was made) | 600 | none |
| Code, `CLAUDE.md`, `.pyc` | marker strings only, no transcripts | n/a | none |
| Mac (`~/src`, project folder, backups, Downloads) | 0 | n/a | none |
| Pi 5 receiver (192.168.1.156) | **not checked**: no SSH access | n/a | check needed |

Cleanup script (dry run by default; prints counts only):
`~/backups/privacy-containment-*/cleanup_transcripts.sh`, with `--apply` for the
files and `--apply --journal` for the journal. Nothing has been deleted.

## Other microphone code on the Pi (not running)

`~/test_voice.py` and `~/test_voice2.py` are manual Vosk test scripts. `~/.asoundrc`
routes the default capture device to the USB microphone. None of these runs
automatically. With the microphone deauthorized, none can capture.
