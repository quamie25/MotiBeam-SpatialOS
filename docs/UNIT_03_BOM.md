# Unit 03 bill of materials (proposal, not ordered)

This list is **not ordered.** Purchases need owner approval.
- Prices are retailer listings found on 2026-12-08 and may already be out of date. Check them before buying.
- "Check" means no current price was looked up.

Recommended base: **Raspberry Pi 5**.
- It matches the proposed Pilot 01 unit (unit 02), so one install path covers both.
- It has more headroom for a future WebRTC call screen.

| # | Item | Spec | Why | Indicative price |
|---|---|---|---|---|
| 1 | Raspberry Pi 5 | **8 GB** recommended (4 GB minimum for Notification Beam only) | Matches unit 02 (confirmed Pi 5 Rev 1.1, 8 GB; the wall uses about 0.8 GB). A Chromium WebRTC call screen needs headroom | 8 GB: about $80 ([Hackster listing](https://hackster.io/products/buy/109321)); 4 GB: check |
| 2 | Official 27 W USB-C PSU | 5.1 V / 5 A | Unit 02's supply negotiates 5 A at 5.14 V with no under-voltage; match it | about $12 ([Digi-Key](https://www.digikey.com/en/product-highlight/r/raspberry-pi/raspberry-pi-5)) |
| 3 | Active cooler or ventilated case | Official Pi 5 Active Cooler, or a case with a fan | **Confirmed need:** unit 02 has no fan, runs 67 °C at light load and peaked at 81.8 °C with soft-limit throttling in April. **Also buy one for unit 02** | check |
| 4 | microSD | 64 GB or more, A2 class, reputable brand | 8 GB is used on unit 01. **Buy one extra card for unit 02's clean install**, so its original card is kept as rollback | check |
| 5 | Projector | Match **unit 02's** projector if possible: EDID `WSX` "SGD SX8", 1920×1080 preferred, HDMI | Unit 02 is the pilot reference. Unit 01 uses a different, older 720p model (`MST` "Project TV"). Read the physical label before buying | check |
| 6 | Micro-HDMI to HDMI cable | 1–2 m | The Pi 4 and Pi 5 have micro-HDMI ports | check |
| 7 | Speaker | **Anker PowerConf S330** (as on unit 02), or a USB speaker **without** a microphone | Confirmed on unit 02: S330 playback works with capture closed. Its microphone must be blocked by the udev + WirePlumber rule. A speaker-only USB device is simpler for pilot units that never need calls. No 3.5 mm jack on the Pi 5; Bluetooth audio stays off | check |
| 8 | Local input for accept/decline | A wireless keyboard/remote like unit 02's Telink USB receiver, or a small USB keypad | CircleBeam consent must be a deliberate local action. Unit 01 currently has no input device attached | check |
| 9 | (optional) Real-time clock battery | Official Pi 5 RTC battery | Correct time after a power cut without network, which helps evidence timestamps | check |

**Not included, deliberately:**
- **Microphone and camera.** The accessibility pilot edition has none. A microphone is added only when CircleBeam v2 audio is approved. Then use a USB microphone with a **physical mute switch**, plus the per-call software consent in [CIRCLEBEAM_NETWORK_ARCHITECTURE.md](CIRCLEBEAM_NETWORK_ARCHITECTURE.md).
- **Cloud services:** none needed for unit 03 itself.

Rough core cost (items 1, 2 and 4, plus a cooler) is about $100–$120 before the projector, at the prices above.

## Unit 01 parts that are not reproducible yet

- Projector model: only the EDID is known. Read the physical label.
- Power supply model: software cannot see it. Read the label.
- Which speaker unit 01 actually uses for audible alerts: the HDMI projector speaker or the 3.5 mm jack. Check physically.

## Confirmed on unit 02 (Pi 5 audit 2026-12-08)

Pi 5 Rev 1.1, 8 GB; 128 GB card; 5 A supply; **no cooler**; SGD SX8 1080p projector; Anker S330 speakerphone; Telink wireless receiver; no camera.

**Parts to buy for unit 02 itself (approval needed):** one Active Cooler and one microSD for the clean install.
