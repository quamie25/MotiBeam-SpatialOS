# V0.2.3 — Audible accessibility (prototype)

Branch `v0.2.3-audible` (from `ui-next` 34ff68c). **Not deployed, not merged.**
Nothing on the live Pi was changed; the Bluetooth baseline ran untouched. All
names and events in demos and tests are synthetic.

## 1. Audit (Pi 4, read-only, 2026-12-08)

| Item | Finding |
|---|---|
| Wired speaker | 3.5 mm jack, ALSA card 2 `bcm2835 Headphones`. PipeWire 1.4.2 default sink "Built-in Audio Stereo" (`hw:2`), volume 0.40. |
| Other outputs | HDMI cards 0/1 (unused for audio). |
| USB device card 3 | Jieli `UACDemoV1.0`: **capture only** (microphone), no playback. |
| Bluetooth audio | Disabled in WirePlumber (`90-motibeam-no-bt-audio.conf`: `monitor.bluez = disabled`). Phone call audio cannot be routed to the Pi; it stays on the iPhone. |
| Players | `pw-play` (PipeWire), `aplay`, `sox`. No `pactl`. |
| Offline speech engines | **None installed** (no espeak-ng, Piper, flite binary, pico2wave, festival). Only libraries pulled in by other packages (libflite1) and **pocketsphinx speech recognition** libraries. |
| Existing MotiBeam audio | `spatial_os.py` opens a pygame mixer on `hw:2,0` and plays three tones from `sounds/` for CircleBeam presence events (call / ping / nudge). Incoming-call tone hook exists but is a no-op. No notification audio exists. |
| Existing voice input | `voice_pipeline.py` (Vosk wake-word listener for CircleBeam "call dad" / "nudge dad"). **Live on the pilot Pi now**: `spatial_os.py` (pid 1582) holds the USB microphone open and Vosk transcribes continuously. See section 7. |
| Quiet hours / privacy | `~/.config/motibeam/notification_beam.json`: quiet hours 22:00–07:00, `calls_bypass_quiet_hours: true`, `dashboard_privacy: count`, `privacy_mode: full`. |

## 2. Design

```
bridge (metadata only) ──> Speaker (thread, never raises) ──> Announcer (pure rules)
  notification(uid, kind, sender?, preexisting)                 │
  removed(uid) · link(state) · sync_complete(counts)            ▼
                                     Backend: tone WAV (generated) / offline TTS ──> pw-play ──> 3.5 mm jack
```

* `audible/policy.py`: every rule below, no audio, time passed in (fully testable).
* `audible/player.py`: playback thread; event calls return at once; audio errors
  are counted and swallowed so the visual wall is never affected.
* `audible/backends.py`: output only. `MacBackend` (demo: `say`, `afplay`),
  `PiBackend` (espeak-ng or Piper → WAV → `pw-play` default sink), `RecordingBackend` (tests).
* `audible/tones.py`: non-musical tones generated in memory (no files).
* `audible/phrases.py`: wording; matches the wall ("Answer on your iPhone",
  "Check Bluetooth on your iPhone").

### Modes and settings (proposed additions to `notification_beam.json`)

| Key | Default | Meaning |
|---|---|---|
| `audio_mode` | `silent` | `silent` · `tone` · `generic` · `personal` |
| `audio_personal_opt_in` | `false` | Required for names, **and** `dashboard_privacy` must be `names`; otherwise personal falls back to generic |
| `audio_volume` | 0.6 | 0–1, on top of the sink volume |
| `audio_speech_rate` | 150 | words per minute (clamped 90–220) |
| `audio_tone_before_speech` | true | short attention tone before speech |
| `audio_events` | all on | per event: call, message, missed_call, voicemail, link |
| `audio_call_repeat_s` | 15 | repeat a ringing call once after 15 s (0 = once) |
| `audio_gather_s` / `audio_coalesce_s` | 4 / 20 | wait 4 s so a burst becomes "3 new messages" |
| `audio_link_loss_delay_s` | 120 | announce "not connected" only after 2 min continuously down |
| `audio_link_min_gap_s` | 1800 | at most one loss announcement per 30 min |
| `audio_summary_after_reconnect` | false | optional one-line count summary after a real absence |
| `audio_max_queue_age_s` | 120 | never speak stale alerts late |

Quiet hours and `calls_bypass_quiet_hours` are the bridge's existing settings.

### Events and wording

| Event | Generic | Personal (opt-in) | Tone (one pitch, 660 Hz) |
|---|---|---|---|
| Incoming call | Incoming call. Answer on your iPhone. | Incoming call from *name*. Answer on your iPhone. | 2 × 4 pulses |
| New message | New message. / *n* new messages. | New message from *name*. | 1 pulse |
| Missed call | Missed call. | Missed call from *name*. | 2 pulses |
| Voicemail | New voicemail. | New voicemail from *name*. | 2 pulses |
| Connection loss | Your iPhone is not connected. Check Bluetooth on your iPhone. | same | 1 long low pulse (440 Hz) |
| Connection restored | Your iPhone is connected again. | same | 2 short pulses |
| Summary (optional) | While your iPhone was away: 1 missed call and 3 messages. | same (counts only) | 1 pulse |

Message text is never spoken: the API has no parameter for it.

## 3. Requirement → implementation → test

| Requirement | How | Test (`tests/test_audible.py`) |
|---|---|---|
| Silent default | `audio_mode: silent` | `test_silent_is_default_and_plays_nothing` |
| Tone / generic / personal | modes | `test_tone_mode_plays_only_tones`, `test_generic_never_names`, `test_personal_needs_opt_in_and_names_privacy` |
| No message bodies | no body parameter; names cleaned, ≤ 40 chars | `test_no_message_body_can_be_spoken` |
| Volume and rate | passed to the engine, clamped | `test_volume_and_rate_applied_and_clamped` |
| Quiet hours | bridge rule; calls only if bypass | `test_quiet_hours` |
| No duplicates; bursts merged | uid set; 4 s gather | `test_no_duplicates`, `test_merge_close_messages`, `test_burst_is_gathered_into_one` |
| Never announce history on resync | `preexisting` never spoken; optional single summary | `test_resync_never_floods`, `test_optional_summary_once_after_real_absence` |
| Calls first | priority 0, interrupts speech, holds others while ringing | `test_call_first_and_holds_others_while_ringing`, `test_call_interrupts_speech_and_message_is_requeued`, `test_missed_call_follows_call`, `test_call_repeats_once_while_ringing` |
| Cancel on removal | queued item dropped; playing item stopped | `test_removed_before_playing_is_never_spoken`, `test_removed_while_playing_stops_and_is_not_requeued` |
| Unstable Bluetooth | 2 min delay, 30 min gap, restored only after an announced loss | `test_flapping_link_is_quiet` (10 drops of 60 s: silent), `test_loss_then_restored_once_and_rate_limited`, `test_restored_before_loss_announced_cancels_it` |
| Hidden kinds | social / other not announced | `test_hidden_kinds_not_announced` |
| Visual independence | thread; errors swallowed | `test_audio_failure_never_raises`, `test_event_error_never_raises`, `test_thread_start_stop` |
| No microphone, no recognition, no network | output-only code; source scan | `test_no_microphone_or_recognition_or_network` |
| No private data in logs | logs carry event kind only | `test_logs_contain_no_names_or_text` |
| Non-musical tones | one pitch per event, distinct pulse patterns | `test_valid_wavs_single_pitch_distinct` |

### Results (2026-12-08)

* `tests/test_audible.py`: **29/29 pass** on the Mac (Python 3.9) and on the Pi
  (Python 3.13, run from a temporary folder; nothing played, nothing installed).
* Mutation check: setting the loss delay to 30 s fails 3 tests; removing the
  resync rule fails 1. The tests do catch broken rules.
* Existing UI tests (`tests.test_ui_prototypes`) still pass.
* Preview window with `--audio generic`, driven headlessly with injected keys:
  T, C, M, D, N produce "New message.", "Incoming call…", "Missed call.",
  "Your iPhone is not connected…", "Your iPhone is connected again."
* Demo page: 21 clips render and load in the browser (0.3–4.3 s each, 476 KB).
* Pi: tone generation 83 ms; `pw-play` present; **no offline TTS engine**, so
  `PiBackend.available()` is false. **Nothing has been played on the Pi's speaker.**

Not tested (needs the Pi, after the baseline and with approval): audible
output through the wired speaker, loudness at the seating position, PipeWire
and `spatial_os.py`'s own mixer sharing `hw:2`, TTS latency on the Pi.

## 4. Demonstration (Mac, synthetic)

```bash
open ~/src/wt-audio/docs/ui_preview/audible.html
```
Screens beside tone / generic / names clips for every event. Links back to
the unchanged screen gallery (`index.html`).

```bash
cd ~/src/wt-audio && python3 -m audible.demo --live generic --summary
```
Narrated run through the Mac speaker (also `tone`, `personal`; `--dry` prints only):
text, a burst merged, a call that holds a text and becomes a missed call, a
voicemail cleared on the phone before it is read, a 60 s drop (silent), a
5 min drop (announced once), reconnect with 12 replayed alerts (not read out)
and the optional summary.

```bash
cd ~/src/wt-audio && ~/src/.venv-ui/bin/python -m ui.preview --window --audio generic
```
The interactive wall with sound: T text, C call, M missed call, D disconnected
(announced after 3 s in the demo; 2 min in the real setting), N normal.

## 5. Implementation recommendations

1. **Speech engine (needs approval to install, per repo rule 8).** Generic mode
   uses a small fixed set of sentences (about 30 clips including counts 2–9;
   larger counts can say "several"): render them once, offline, to WAV files
   on the Pi and play them; no engine runs at notification time. The optional
   summary varies, so it needs the engine (or stays off). Personal mode
   needs an engine at runtime. Options: `espeak-ng` (Debian package, tiny,
   robotic voice) or Piper (neural, much clearer; a medium voice is roughly 60 MB and is
   reported to run faster than real time on a Pi 4, to be measured; check the
   chosen voice's licence). Recommend Piper for
   clarity for an older listener, espeak-ng as fallback.
2. **Integration: in the bridge, about 15 guarded lines**, so names never touch
   disk: `Speaker` started in `Bridge.__init__`; `handle_show` → after the
   duplicate check, `notification(nid, kind or "call", title if names allowed,
   preexisting)`; `handle_dismiss` → `removed(nid)`; `Bridge.link` →
   `link(state)`; `handle_sync` complete → `sync_complete(store.counts())`;
   config reload → `set_config(cfg)`. The Speaker never raises.
3. **Pilot defaults:** start with `tone` or `generic`, rate 140–150, volume set
   in the room with the participant at the seating position; keep
   `calls_bypass_quiet_hours: true` (already set). Personal only with the
   participant's and family's consent.
4. **Order:** after the Bluetooth stages, as its own stage (audio changes no
   Bluetooth behaviour, but keep measurements separate): render phrases →
   speaker check at low volume → enable `tone` → enable `generic`.
5. **Rollback:** `audio_mode: silent` (live config reload, no restart).

## 6. Risks

* Clarity at 80: synthetic speech can be hard to follow; slower rate, short
  fixed sentences and the attention tone help; verify in the room.
* Interruption fatigue: bursts merged, history never read, short drops silent;
  the household can turn off individual events.
* The jack is shared with `spatial_os.py`'s mixer: verify both can play.
* Unverified on hardware until installed.

## 7. Finding: microphone and voice recognition are live on the pilot Pi

Read-only observation, 2026-12-08 ~11:20. `spatial_os.py` (pid 1582, running
since 06:50) holds the USB microphone (card 3) open and runs Vosk speech
recognition continuously (`voice_pipeline.py`, the CircleBeam "call dad" /
"nudge dad" wake-word feature). It writes every transcript to
`/tmp/motibeam.log` as `[Voice:HEARD] …`: 148 lines (up to 5 words, 17
distinct) since 06:50. The file is readable by every user on the Pi (0644).
There is no setting to turn the listener off (`VOICE_ENABLED` is true whenever
`voice_pipeline` imports). Transcript contents were not read beyond the count.

This is an existing, intended feature, not part of V0.2.3 (which never uses
the microphone). It conflicts with "do not begin voice functionality yet" and
logs room speech in the participant's home. Not changed during the baseline.
Options for review: (a) disable the listener for the pilot (an
off-by-default switch in `spatial_os.py`), (b) keep it but stop logging
transcripts (log matched commands only), (c) remove the existing transcripts
from `/tmp/motibeam.log`. Each needs a `spatial_os.py` restart or file change
on the live Pi, so after the baseline and with approval.
