# CircleBeam v2: secure network architecture (proposal)

Status: **architecture only.** No code is written, nothing is deployed, and no cloud account or spending exists.
- The legacy channel (TCP 5555, unauthenticated) stays in the source tree.
- It stays **disabled** for every residential deployment.
- See [TWO_UNIT_AUDIT.md](TWO_UNIT_AUDIT.md) §2 for what the legacy code does and does not do.

## Requirements (from the owner)

- No continuous listening.
- No automatic microphone or camera activation.
- No unauthenticated residential communication.
- No unnecessary transmission of personal data.
- Scale from 2 to 3 to 10 households.
- Work across different home networks.

## 1. Overview

```
 Household A unit                                      Household B unit
 ┌──────────────────────┐   signaling (TLS, signed)    ┌──────────────────────┐
 │ wall (pygame)        │◄────────────┐   ┌───────────►│ wall (pygame)        │
 │ circlebeam-agent     │   Phase A: direct on LAN     │ circlebeam-agent     │
 │  - device key        │   Phase B: via rendezvous    │  - device key        │
 │  - contact list      │             │   │            │  - contact list      │
 │ call screen (WebRTC) │◄═══ media: DTLS-SRTP, P2P ══►│ call screen (WebRTC) │
 │ mic gate (root)      │      or via TURN relay       │ mic gate (root)      │
 └──────────────────────┘             │   │            └──────────────────────┘
                              ┌───────┴───┴────────┐
                              │ rendezvous server  │  forwards signed offers and
                              │ + TURN credentials │  ICE candidates between
                              └────────────────────┘  approved pairs only
```

## 2. Components

### 2.1 Device identity

- At install, each unit generates an **Ed25519 key pair** on the device.
- The private key lives in root-owned `/var/lib/motibeam/identity/` and is never copied, backed up off the device, or reused.
- Device ID = a hash of the public key. It is shown on screen as a short fingerprint (words or a QR code) for pairing.
- Reinstalling or replacing a unit gives it a new identity. Its contacts must re-approve it.

### 2.2 Contacts: mutual approval and revocation

1. **Pairing is mutual and in person, or assisted by the installer.**
   - Unit A shows a one-time pairing code.
   - Unit B's household enters or scans it.
   - Both screens show the other's fingerprint.
   - **Both** households confirm with a local key press.
2. Each unit stores its contact list locally: public key, display label, approved date.
   - The rendezvous server only learns that pair (A, B) is allowed, from a statement signed by both keys.
   - It never learns names.
3. **Revocation.** Either household removes a contact locally. Its unit then:
   - rejects that key at once (local enforcement, no server needed);
   - sends a signed revocation so the server stops forwarding.
4. A **lost or stolen unit** is revoked by each contact household, or by the operator via a signed revocation list.

### 2.3 Signaling

- **Messages:** `CALL_REQUEST`, `ACCEPT`, `DECLINE`, `END`, `NUDGE`, `OFFER/ANSWER/ICE`.
- Each message is signed by the sender's device key and carries a timestamp and nonce, so replays are rejected.
- **Phase A, same LAN, no cloud:**
  - Direct TLS connection with both device keys pinned (mutual authentication).
  - Uses Python's standard-library `ssl` and the system `openssl` for keys: **no new dependency.**
  - Listens on a new port. Accepts only contacts' keys.
- **Phase B, across networks:**
  - A small rendezvous server, reached over outbound WebSocket/TLS, so no inbound port is opened at any home.
  - Devices authenticate by signing a server challenge.
  - The server forwards messages only between approved pairs.
  - It stores no content and keeps metadata to a minimum: device ID, online or offline, and message counts for abuse limits.
- **Hosting choices (need approval and spending):**
  - a Cloudflare Worker with Durable Objects (pricing not checked here);
  - or a small VPS running the same code.

### 2.4 Media: WebRTC

WebRTC encrypts all media (DTLS-SRTP is mandatory) and handles NAT traversal (ICE/STUN/TURN). Engine options on a Pi:

| Option | Pros | Cons |
|---|---|---|
| **Chromium call page (recommended)** | Already part of Raspberry Pi OS desktop. Built-in echo cancellation and noise suppression, which matter with a projector speaker. Opus. No new Python dependency | The call screen is a browser window over the pygame wall. Needs a kiosk-mode window and a hand-off between wall and call screen. Higher memory use (hence 8 GB for unit 03) |
| aiortc (Python) | Stays inside the Python stack | New dependency (needs approval). No built-in echo cancellation, so likely echo through the projector speaker |
| GStreamer `webrtcbin` | apt packages, efficient | Complex pipeline code; echo cancellation needs extra work |

**Audio first.** Video is phase 2: no camera is fitted, and video raises bandwidth and consent questions.

### 2.5 NAT traversal: STUN and TURN

- **STUN** (find the public address) is free, from public servers or the TURN provider.
- **TURN** relays media when a direct path fails (strict NATs, some mobile hotspots).
  - Credentials are short-lived, issued per call by the rendezvous server. They are never stored on the unit.
- Media stays encrypted end to end through the TURN relay. The relay cannot decrypt it.

### 2.6 Local consent: microphone and camera gate

- The microphone **stays deauthorized** at the USB level by default, using the existing udev rule.
- A small root helper (`motibeam-mic-gate`) is the only thing that can authorize it. It does so only when:
  - the household pressed **Accept** (or **Call**) on the local input for this call; and
  - the call agent holds an active, authenticated call session.
- An on-screen indicator ("Microphone ON") is shown for the whole call. The USB microphone should have a physical mute switch.
- The helper deauthorizes the microphone again on:
  - `END`;
  - peer drop;
  - a 2-minute no-media timeout;
  - a hard call-length limit;
  - agent crash (systemd `ExecStopPost=`);
  - boot (the udev rule).
- **Never:** auto-answer, wake word, background capture, recording, transcripts.
- The camera follows the same model if video is approved later.

### 2.7 Data minimisation

- No recording.
- No transcripts.
- Content never passes through the server in readable form.
- Unit logs carry: call ID, contact pseudonym, start/end, outcome, duration, relay yes/no. Never audio or names.
- Wellness and education answers are **not** sent to contacts unless that household opts in per contact. When they are, they go only over the authenticated, encrypted signaling channel.

## 3. Scaling

| Households | Signaling | TURN | Operations |
|---|---|---|---|
| 2 (units 01 and 02) | Phase A on one LAN; no server | Not needed on one LAN | Manual pairing on the bench |
| 3 (adds unit 03) | Phase B rendezvous, if unit 03 is in another home | Needed for some calls | Pairing at install. One revocation drill |
| 10 | Same server; about 45 contact pairs at most (fully connected) | Shared relay | Signed revocation list. Server health check. Per-unit key inventory |

## 4. Bandwidth and cost (estimates)

**Bandwidth per direction, including packet overhead:**
- Opus voice: about 50 kbit/s, about 22 MB per hour.
- 720p video: about 1.5 Mbit/s, about 0.7 GB per hour.

**Most home-to-home calls connect directly** and cost nothing to relay. Worst case: every call relayed.

| Scenario, 10 households | Relayed traffic / month | Cloudflare TURN ($0.05/GB egress, first 1,000 GB/month free, shared with its SFU) | Twilio TURN ($0.40/GB in US/EU, counts bytes sent + received; STUN free) |
|---|---|---|---|
| Audio, 15 h per household per month, all relayed | about 7 GB | **$0** (inside free tier) | about $5 |
| Audio + video, 15 h per household per month, all relayed | about 210 GB egress | **$0** (inside free tier) | about $170 |

**Other costs:**
- Rendezvous server: not priced here (Worker or small VPS). Needs approval.
- Self-hosted `coturn` on a VPS is an alternative to a managed TURN service. Not priced here.

**Sources** (retrieved 2026-12-08; check before committing):
- [Cloudflare Realtime TURN FAQ](https://developers.cloudflare.com/realtime/turn/faq/)
- [Cloudflare Realtime pricing](https://developers.cloudflare.com/realtime/pricing/)
- [Twilio Network Traversal pricing](https://www.twilio.com/en-us/stun-turn/pricing)
- [Twilio STUN/TURN FAQ](https://www.twilio.com/docs/stun-turn/faq)

## 5. Threats and mitigations

| Threat | Mitigation |
|---|---|
| Rogue device on the household LAN injects calls | Pinned contact keys; unsigned messages dropped |
| Eavesdropping on media | DTLS-SRTP end to end, including through TURN |
| Rendezvous server compromise | Cannot decrypt media or forge device signatures. It can drop messages or see metadata: keep it minimal |
| Replay of an old `ACCEPT` | Timestamp, nonce and call-ID binding |
| Stolen unit | Revocation by contacts; the key never leaves the device |
| Unintended listening | USB-level microphone gate, per-call local accept, indicator, auto-close, no auto-answer |
| Spam calls | Contacts only; per-contact rate limit; local "do not disturb" via quiet hours |

## 6. Migration

1. Keep legacy presence **off**. Its code stays in the tree.
2. Build `circlebeam-agent` as a separate module and service, behind a new switch `circlebeam_v2_enabled` (same JSON-`true`-only rule).
3. The wall's CircleBeam screens talk to the agent through a local socket instead of `presence_node`. Render code stays as owner-approved.
4. Remove the legacy channel only after v2 passes [CIRCLEBEAM_TWO_UNIT_TEST_PLAN.md](CIRCLEBEAM_TWO_UNIT_TEST_PLAN.md), and only with approval.

## 7. Decisions for the owner

1. Chromium as the call-media engine: recommended. The alternative, aiortc, is a new dependency.
2. Approve a microphone with a physical mute plus the USB gate for **development units only** first.
3. Phase B hosting choice and spending: Cloudflare (free tier covers the estimates) or a VPS.
4. Whether wellness answers are ever shared with contacts.
