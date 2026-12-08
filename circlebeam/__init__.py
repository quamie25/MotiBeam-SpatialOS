"""CircleBeam v2: authenticated, encrypted signaling between approved MotiBeam units.

Phase A (same LAN, no cloud). Standard library only (ssl, socket, json) plus the
system `openssl` command for key generation. See
docs/CIRCLEBEAM_NETWORK_ARCHITECTURE.md and docs/CIRCLEBEAM_V2_SIGNALING.md.

- identity.py  per-device key + self-signed certificate, generated on the device
- contacts.py  mutually approved contacts (pinned certificates), revocation
- protocol.py  closed message schema: no free text, no personal data, replay window
- agent.py     mutual-TLS agent and call state machine; no audio, no auto-answer

Off by default: the switch is `"circlebeam_v2_enabled": true` in the MotiBeam
config (JSON boolean only); MOTIBEAM_CIRCLEBEAM_V2_ENABLED can only switch it off.
The legacy unauthenticated presence channel is not used or touched.
"""
