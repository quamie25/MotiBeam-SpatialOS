# CircleBeam v2 signaling: Phase A prototype (simulated endpoints)

Branch `circlebeam/v2-signaling`. **Not wired into the wall, not deployed to any unit, off by default.**
Architecture: [CIRCLEBEAM_NETWORK_ARCHITECTURE.md](CIRCLEBEAM_NETWORK_ARCHITECTURE.md) (on `planning/two-unit`).

## What exists

| Module | Does |
|---|---|
| `circlebeam/identity.py` | ECDSA P-256 key + self-signed certificate generated **on the device** with the system `openssl`; key 600 in a 700 directory; identity = SHA-256 of the certificate; random CN (no household data) |
| `circlebeam/contacts.py` | Approved contacts = pinned certificates. `approve()` requires the 12-character code both screens show. `revoke()` is immediate and persistent. Labels stay local |
| `circlebeam/protocol.py` | Closed schema: `HELLO PING PONG CALL_REQUEST ACCEPT DECLINE END NUDGE`. Fields: `type id ts call_id reason` only. **No free text**, so no names, messages, wellness or education answers can cross households. 1 KB line limit, ±120 s clock window, replay cache |
| `circlebeam/agent.py` | Mutual TLS (1.2+, both certificates required and pinned, trust store rebuilt per connection), call state machine, ring timeout, busy handling, per-peer call rate limit, 30 messages/min limit. `on_media_consent(active, call_id)` hook for the future microphone gate. No audio code |

Standard library only (`ssl`, `socket`, `json`, `threading`); no new dependency.
Off unless `"circlebeam_v2_enabled": true` (JSON boolean) is in the config; `MOTIBEAM_CIRCLEBEAM_V2_ENABLED` can only switch it off. Refuses to listen on all interfaces unless explicitly allowed. Does not use the legacy port.

## Tests: `python3 -m unittest tests.test_circlebeam_v2 -v` (25 tests)

Isolated simulated endpoints on 127.0.0.1, each with its own temporary identity, contacts and config.

| Property | Test |
|---|---|
| Identity private and unique | key 600 / dir 700; fingerprints differ; stable on reload |
| Approval needs the on-screen code | wrong code refused |
| **Mutual approval** | one-sided approval cannot link; both sides approved links |
| **No unauthenticated connections** | unknown device, plain TCP, and a TLS client with no certificate are all refused, with no user-visible event |
| Revocation | removes from the trust store (persisted); live link closed; reconnect refused; a revocation landing during a handshake (stale trust store) is refused by the post-handshake check |
| **No auto-answer** | unanswered call times out; media consent never granted |
| Consent only after a local action | callee consent only after Accept; caller only after the callee accepts; both withdrawn on End or peer drop |
| Decline, busy, nudge | as specified |
| **No cross-household data** | messages with `text`/`name`/`answer`/`wellness` fields, or legacy types `WELLNESS_RESPONSE`/`EDUCATION_ANSWER`/`PRESENCE_CALL`, are rejected and the link closed |
| Replay and stale clock | rejected (unit and end-to-end) |
| Switch | off by default, env can only switch off, missing config = off |
| Static | no audio/camera imports or capture commands; TLS required; no `CERT_NONE` |

Results 2026-12-08:
- Mac (LibreSSL, TLS 1.2): 24/24, three runs.
- Pi 5 Python 3.13 / OpenSSL 3.5 (TLS 1.3): 24/24, two runs, executed in a RAM folder that was then deleted (nothing installed, no service touched).

Mutation checks (each must make a test fail):
- server accepting certificate-less clients: 13 failures;
- auto-answer: 3;
- free-text fields allowed: 2;
- replay check removed: 2;
- consent before accept: 4;
- switch ignored: 1;
- revoked contacts left in the trust store: 1.

- post-handshake approval check removed: 1. This gap was found at the 12-08 review and closed on 12-08 by the revocation-race test.

2026-12-08 evening: 25/25 on the Mac and on the Pi 5 (TLS 1.3, RAM folder, removed afterwards).

## Residential pilot

CircleBeam stays **off on the Pilot 01 installation** until both of these are validated:
- the wall integration;
- the consent controls (pairing UI, microphone gate, on-screen indicator).

`pilot_verify.py` FAILs if `circlebeam_v2_enabled` is true. The package is not part of the pilot release.

## Not done yet (next steps, each needs review)

1. Local wall integration: the CircleBeam screens talk to the agent through a local socket. Render code is unchanged except for owner-approved screens.
2. Pairing UI: show your own code, and enter or confirm the peer's code.
3. Microphone gate helper (root): authorizes the USB capture interface only between `on_media_consent(True)` and `(False)`, with an on-screen indicator and auto-close.
4. Media: Chromium WebRTC call page (M2).
5. Phase B rendezvous and TURN for calls across networks (M3; hosting approval).
