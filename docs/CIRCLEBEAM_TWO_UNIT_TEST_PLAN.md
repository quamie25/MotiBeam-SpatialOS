# CircleBeam two-unit test plan (unit 01 Pi 4 ↔ unit 02 Pi 5)

Status: **plan.** No test here has been run.
- Each test records whether it ran with a **real** person at each unit or was **simulated** (scripted keys, headless).
- A test is reported as passing only with its evidence attached.

## What is functional today vs. what needs development

| Demo step | Today | Needed |
|---|---|---|
| 1. Pi 4 contacts Pi 5 | Legacy LAN only, unauthenticated, **disabled** for residential use. After 12-09 presence is off on the Pi 4 | v2 Phase A signaling (authenticated, LAN) |
| 2. Pi 5 shows the incoming request | Legacy call screen exists in `spatial_os.py` | Wire the call screen to the v2 agent |
| 3. Accept or decline | Legacy `ACCEPT`/`DECLINE` screens and keys exist | Same, via the v2 agent; a local input device on each unit |
| 4. Two-way audio after consent | **Absent**: no audio code at all | WebRTC call page, microphone gate, a microphone on each unit (approval) |
| 5. End the call | Legacy `END` screen | v2 `END`, plus a test that the microphone is deauthorized afterwards |
| 6. Across different networks | **Absent** (LAN only) | Phase B rendezvous plus STUN/TURN (hosting approval) |

## Preconditions

- **P1** Pi 5 read-only audit done ([PI5_READONLY_AUDIT.md](PI5_READONLY_AUDIT.md)). The original card is kept.
- **P2** Both units on known commits. `device_audit.py` shows no FAIL for the chosen profile.
- **P3** No Bluetooth reliability measurement is running on a unit under test, or the test window is annotated in `docs/test_annotations.json`.
- **P4** For audio tests (T4 and later): owner approval of the microphone and gate design. A USB microphone with a physical mute on each unit.

## Tests

| ID | Test | Real or simulated | Pass criteria | Evidence |
|---|---|---|---|---|
| T0 | Units reachable; identities generated | n/a | Distinct device fingerprints and distinct SSH host keys | Fingerprints (public only) |
| T1 | Pairing: mutual approval | Real, at both units | Contact appears only after **both** confirm. Pairing with only one side confirmed fails | Agent log (IDs only), photos optional |
| T2 | Call request, Pi 4 → Pi 5 | Real | Pi 5 shows the request within 2 s; caller label correct | Timestamps from both logs |
| T3a | Decline | Real | Both screens return to home; the microphone was never authorized | Mic-gate log; `arecord -l` shows no capture device |
| T3b | Accept | Real | Call screen on both. Microphone authorized **only after** the local Accept press. Indicator visible | Mic-gate log with times; screen check |
| T4 | Two-way audio, same LAN | Real, two people | Audible both ways, no disturbing echo with the projector speaker, latency below 400 ms by ear | Call log: duration, relay = no |
| T5 | End | Real | `END` on either side closes both. Microphone deauthorized within 2 s on both | Mic-gate log; `/dev/snd` shows no capture node |
| T6 | Negative: unknown device | Simulated (a laptop on the LAN) | Unsigned or unknown-key connection refused; nothing shown on screen | Agent log reject count |
| T7 | Negative: replayed ACCEPT | Simulated | Rejected | Agent log |
| T8 | Negative: no auto-answer | Real | An unanswered request times out after 30 s. The microphone is never authorized | Mic-gate log |
| T9 | Crash safety | Simulated (kill the agent mid-call) | Microphone deauthorized by `ExecStopPost`; the wall stays up | journal, `/dev/snd` |
| T10 | Revocation | Real | After the Pi 5 removes the Pi 4, a call from the Pi 4 is refused at once, with no server involved | Agent log |
| T11 | Across networks | Real; Pi 5 on a different network, e.g. a phone hotspot | Call connects. Relay used or not is recorded. Audio both ways | Call log; relay bytes from the provider dashboard |
| T12 | Nudge | Real | Nudge shown on the peer within 2 s; no microphone involvement | Agent log |
| T13 | Privacy log check | Simulated scan | No audio, transcript, names or message text in any log | `device_audit.py` counts |
| T14 | Notification Beam unaffected | Real | iPhone notifications continue on the unit serving the participant during and after calls. Bluetooth services `NRestarts` unchanged | Bridge log counts; `systemctl show` |

## Order and milestones

1. **M1, signaling on the LAN (no audio):** T0–T3, T5–T8, T10, T12, T13. Needs v2 Phase A only.
2. **M2, audio on the LAN:** T3b, T4, T5, T9, T14. Needs the Chromium call page, the microphone gate and microphone approval.
3. **M3, across networks:** T11, plus M1/M2 repeated across networks. Needs Phase B hosting approval.
