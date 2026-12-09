# Pilot 01 experience review: RC3 simulation

**Method:** `python3 tools/pilot_sim.py --script OUT` (headless) or `python3 tools/pilot_sim.py` (window; press H for the keys).

The simulation runs the real pinned pieces together:
- the residential bridge (887a3b4);
- the accessibility wall (`wall_accessibility.py`);
- the audible service feed and announcer, generic mode.

It is fed synthetic phone events:
- incoming call, answered;
- a text, then a missed call and a voicemail;
- a burst of 3 texts and a Facebook alert;
- quiet hours with a text and a call;
- phone out of range, a text while away, back in range with replay;
- everything cleared on the phone.

Simulation only: no iPhone, no Bluetooth, no projector, no S330.

**Privacy result:** none of the synthetic contact names or message text appeared on screen, in any file the system wrote, or in speech.

**Behaviour confirmed:**

| Event | Wall | Speaker |
|---|---|---|
| Call | Full screen | "Incoming call." |
| Text | Card | "You have a new message." |
| Burst of 3 texts | Cards | "You have 3 new messages.", once |
| Facebook | Hidden | Nothing |
| Quiet hours | Text counted only | Text silent; a call still announced |
| Out of range | Amber banner | "Your phone is disconnected." after the delay |
| Back in range | Counts restored | Replayed items not re-announced |
| Everything cleared | Calm grey zeros | — |

**Defect found and fixed in RC3:**
- "Your phone is connected again." would never have been spoken. After a reconnect the bridge reaches "synced" through its replay, without a `link_state` record.
- The feed now treats `sync_complete` as reconnected. A test reproduces the real bridge sequence.
- Link-loss timing now uses the bridge's own timestamp.

## The participant's point of view

**User:** 80 years old. Wants to stop picking up the phone "just in case".

### What already serves that goal

- One glance answers "is anything waiting?": three big numbers, and grey zeros when nothing is.
- A ringing phone takes the whole screen, in green, with "Answer on your iPhone".
- No names or message text: nothing private shows on the wall for visitors to read.
- The phone-away state is impossible to miss (amber), and the counts are marked as possibly out of date.
- Generic announcements are short, and a burst becomes one sentence.

### Problems, most important first

| # | Problem | Why it matters at 80 | Proposal | Change size |
|---|---|---|---|---|
| 1 | **Screen and voice use different words.** Screen: "New text message / Read it on your iPhone". Voice: "You have a new message". Screen says "iPhone", voice says "phone" | Two names for one thing makes people wonder whether it is two things | Use the same words in both places. Suggestion: "Your phone" in both, "New message" on screen | Small text change in `ui/modes.py` (render code: owner approval) |
| 2 | **"Not updated yet" / "Updated 9:18 PM"** in the top-right corner | Technical; invites worry ("should it be updated?"). The participant cares only whether the phone is connected | Show only "Phone connected" (green) or the amber banner; drop the update time from the residential screen | Small |
| 3 | **Offline banner says "Check Bluetooth on your iPhone"** | Most real disconnections happen because the phone is in another room. "Bluetooth" is jargon, and the fix is usually to bring the phone closer | "Your phone is out of reach. Bring it closer." The Bluetooth hint can be a second line | Small |
| 4 | **A burst of texts shows one card per text** (capped, 6 s each), after the voice already said "3 new messages" | Repeated identical cards look like the screen is stuck | Merge cards of the same kind arriving within a few seconds into one card: "3 new messages" | Medium (card queue) |
| 5 | **The missed-call icon** (crossed arrow over a handset) is abstract | Recognition is slower with abstract icons | Keep the word large; consider a plain handset with a small red dot | Small, design |
| 6 | **Counts stay until cleared on the phone** | Could feel like nagging if the participant has read a text on the phone but not cleared it | Explain once at handover; a "since you last looked" reset needs phone interaction, so it is out of scope | None (training) |
| 7 | **"Latest 9:32 AM"** under each tile | Useful ("was that this morning?"), but small | Keep | — |
| 8 | **Announcement volume and voice** | espeak-ng sounds robotic; it can be harder to understand for people with hearing loss | Bench-test it with the participant's family. Tone mode is the fallback. Speaking rate is already slowed to 150 words per minute | Hardware test |

### Unnecessary complexity to keep out of the residential build

- No remote control is needed for the accessibility screen. The remote should do nothing harmful; it currently does nothing there.
- No settings on screen. Changes go through the family or the operator.
- CircleBeam, weather, voice input and the development dashboard are all off on the pilot.

### Recommendation

Fix items 1–3 (wording only) before the 12-14 installation, if you approve a small change to `ui/modes.py` and `audible/phrases.py`. Leave 4–5 for RC4 after first feedback; item 6 is training.
