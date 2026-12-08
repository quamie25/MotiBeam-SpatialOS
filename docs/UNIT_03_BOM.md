# Unit 03 bill of materials (proposal, not ordered)

This list is **not ordered.** Purchases need owner approval.
- Prices are retailer listings found on 2026-12-08 and may already be out of date. Check them before buying.
- "Check" means no current price was looked up.

Recommended base: **Raspberry Pi 5**.
- It matches the proposed Pilot 01 unit (unit 02), so one install path covers both.
- It has more headroom for a future WebRTC call screen.

| # | Item | Spec | Why | Indicative price |
|---|---|---|---|---|
| 1 | Raspberry Pi 5 | **8 GB** recommended (4 GB minimum for Notification Beam only) | A Chromium WebRTC call screen alongside the wall needs headroom. The Pi 4 runs the wall in 4 GB today | 8 GB: about $80 ([Hackster listing](https://hackster.io/products/buy/109321)); 4 GB: check |
| 2 | Official 27 W USB-C PSU | 5.1 V / 5 A | The Pi 5 limits USB current on weaker supplies. Unit 01 has never throttled on its supply; keep that standard | about $12 ([Digi-Key](https://www.digikey.com/en/product-highlight/r/raspberry-pi/raspberry-pi-5)) |
| 3 | Active cooler or ventilated case | Official Pi 5 Active Cooler, or a case with a fan | The unit sits in the projector's warm air. Unit 01 runs at 62 °C | check |
| 4 | microSD | 64 GB or more, A2 class, reputable brand | 8 GB is used on unit 01. **Buy one extra card for unit 02's clean install**, so its original card is kept as rollback | check |
| 5 | Projector | The **same model as unit 01** if possible: native 1280×720, HDMI input, built-in speaker | Unit 01's projector reports maker code `MST`, name "Project TV", 1280×720. **Read the model label on unit 01's projector before buying** | check |
| 6 | Micro-HDMI to HDMI cable | 1–2 m | The Pi 4 and Pi 5 have micro-HDMI ports | check |
| 7 | Speaker | Use the projector's HDMI speaker. If it is too quiet, add a small **USB** powered speaker | **The Pi 5 has no 3.5 mm audio jack.** Bluetooth audio stays off (it competes with the iPhone link) | check |
| 8 | Local input for accept/decline | Small USB keypad, or a 2–4 key USB macro pad | CircleBeam consent must be a deliberate local action. Unit 01 currently has no input device attached | check |
| 9 | (optional) Real-time clock battery | Official Pi 5 RTC battery | Correct time after a power cut without network, which helps evidence timestamps | check |

**Not included, deliberately:**
- **Microphone and camera.** The accessibility pilot edition has none. A microphone is added only when CircleBeam v2 audio is approved. Then use a USB microphone with a **physical mute switch**, plus the per-call software consent in [CIRCLEBEAM_NETWORK_ARCHITECTURE.md](CIRCLEBEAM_NETWORK_ARCHITECTURE.md).
- **Cloud services:** none needed for unit 03 itself.

Rough core cost (items 1, 2 and 4, plus a cooler) is about $100–$120 before the projector, at the prices above.

## Unit 01 parts that are not reproducible yet

- Projector model: only the EDID is known. Read the physical label.
- Power supply model: software cannot see it. Read the label.
- Which speaker is actually used for audible alerts: the HDMI projector speaker or the 3.5 mm jack. Check physically. This matters because the Pi 5 has no jack.
