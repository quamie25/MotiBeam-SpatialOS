# MotiBeam wall UI — next-generation interface (prototypes)

Branch `ui-next` (based on `notification-beam-ancs` 3cf3b1c). **Not deployed.**
The live Pi still runs `spatial_os.py` unchanged; nothing here is imported by it.
All screens are rendered from synthetic data (`ui/fixtures.py`); no real
contacts or notification content are used anywhere.

## How to review on the Mac

Open the gallery (already rendered, in the repo):

```bash
open ~/src/MotiBeam-SpatialOS/docs/ui_preview/index.html
```

Re-render after a change (needs pygame; a private venv is at `~/src/.venv-ui`).
The previews use the Pi's DejaVu fonts; on a new machine copy them once:
`mkdir -p ui/fonts && scp motibeam@192.168.1.203:/usr/share/fonts/truetype/dejavu/DejaVuSans{,-Bold,-ExtraLight}.ttf ui/fonts/`

```bash
cd ~/src/MotiBeam-SpatialOS && ~/src/.venv-ui/bin/python -m ui.preview
```

Interactive window, same code: keys **1/2/3** switch Ambient / Accessibility /
Spatial OS, **C** incoming call, **T** incoming text, **M** missed call,
**D** iPhone disconnected, **N** normal, arrows move the Spatial selection, Esc quits.

```bash
cd ~/src/MotiBeam-SpatialOS && ~/src/.venv-ui/bin/python -m ui.preview --window --size 1280x720
```

Tests (layout and behaviour, 45 screen renders):

```bash
cd ~/src/MotiBeam-SpatialOS && SDL_VIDEODRIVER=dummy ~/src/.venv-ui/bin/python -m unittest tests.test_ui_prototypes
```

## Audit of the current renderer (what is reused, what is replaced)

| Current piece | Finding | In the prototypes |
|---|---|---|
| `spatial_os.py` (4,447 lines, pygame 2.6.1, one class) | Works; mixes layout, input, realms, presence, voice in one loop. Header, grid and footer use fixed pixel positions tuned for one resolution. Footer shows keyboard instructions. | Not modified. New screens are separate, pure `draw(canvas, state)` functions that can be called from its loop. |
| `notification_cards.py` `DashboardPanel.status_lines`, `HIDDEN_BY_DEFAULT`, `STALE_AFTER_S` | The tested rules for connection wording, "never say All caught up unless the last replay was high confidence", social/other hidden by default | **Reused directly** (imported) so every mode says exactly what the live dashboard says. |
| `dashboard_state.json` (bridge output, metadata only) | Stable schema: counts, items (kind, time), link (state, since, last_sync, confidence), privacy | **Same input.** Fixtures use the exact schema, so the parsing path is the real one. |
| Notification spool and `NotificationCards` queue (call preempts, dismissal) | Works; owns which card is on the wall | Reused as the source of the active card (`WallState.card`); its queue logic is not duplicated. |
| Emoji icons (Noto Color Emoji, 90 px) | Inconsistent style, colour emoji clash on a projector, font-dependent | Replaced by an original vector icon family (`ui/icons.py`). |
| `core/design_tokens.py` | Partial, unused by most of the code | Superseded by `ui/theme.py` (scaled tokens). |
| `get_font` cache (Pi 4 per-frame SysFont crash) | Important constraint | Kept: all fonts are built once and cached. |

## Architecture

```
dashboard_state.json ─┐
spool → NotificationCards (active card) ─┼─> WallState (ui/model.py) ─> render(canvas, state, mode)
weather string (spatial_os) ─┘                                 │
                                                               ├─ ambient
                                                               ├─ accessibility
                                                               └─ spatial (+ notification region)
Canvas (ui/theme.py): scales 720p units to any screen; records every element.
Checks (ui/checks.py): no overlap, on screen, minimum text size, privacy.
```

* **Resolution independent.** All sizes are in 720p units scaled by the screen
  height; layouts switch on aspect ratio (16:9 vs 4:3). Rendered and checked at
  1280×720 (current projector), 1920×1080 and 1024×768.
* **No overlap by construction and by test.** Every text, icon and dot is
  recorded with its ink box; `ui/checks.py` fails a screen if any two overlap,
  if anything is off screen or spills out of its panel, if Accessibility text is
  below the minimum size, or if a contact name appears in counts-only privacy.
  Text that does not fit is shrunk to a floor, then a shorter wording is used;
  a label is never silently dropped.
* **Call priority everywhere.** `render()` switches any mode to the incoming
  call screen while a call card is active.
* **Pure and cheap.** No animation, no per-frame allocation of fonts or icons
  (icons are drawn once at 4× and cached). The live loop would only need to
  re-render when the state, the card or the minute changes, like the current
  dashboard.

## Design system

* Near-black background (6, 8, 12): on a projector black is "no light", so the
  wall stays calm and contrast is maximal. Panels are one step lighter.
* Type: DejaVu Sans (installed on the Pi; Bold, Book, ExtraLight). Designed for
  screens, large x-height, unambiguous digits.
* Colour carries meaning only: green = call / connected, amber = needs
  attention (missed call, voicemail, iPhone not connected), blue = messages,
  gold = MotiBeam identity and selection. Social and "other" alerts stay hidden.
* Icons: one original line family on a 24-unit grid, round joins, single
  colour: call, missed call, message, voicemail, phone, phone off, CircleBeam,
  Home, Health & Wellness, Education, Productivity, Marketplace, MotiBeam mark,
  weather (clear, cloudy, partly cloudy).

### Readability across a living room

The Accessibility minimum is 34 px at 720 p (4.7 % of the image height). On a
100-inch 16:9 image (1.25 m tall) that is a 59 mm em, about 43 mm capital
height, comfortably legible for reduced acuity at living-room distances
(3–4 m). Counts are 176 px (about 160 mm tall digits). Labels are 46 px bold.

## The three modes

**Ambient.** Large ExtraLight clock and date, weather when available (top
right), and one quiet line of pending counts with their icons. Nothing else.
Connection status is small and only moves to the top left when the counts need
the room.

**Accessibility (the pilot participant's mode).**
* Top: time and date (left), "iPhone connected" / "iPhone not connected" with
  a coloured dot and "Updated 9:38 AM" / "Since 8:38 AM" (right).
* Three fixed tiles in a fixed order: Missed calls, Messages, Voicemail, each
  with a very large count, plain label and "Latest 9:32 AM". Zero counts stay
  in place, dimmed, so nothing moves around. "Recent" marks items from the
  last 30 minutes. (Not "New": the wall cannot know what was already seen on
  the phone until acknowledgement tracking exists.)
* Incoming call: the whole main area turns into a green "Incoming call —
  Answer on your iPhone" panel; counts are hidden while it rings.
* Incoming text / missed call / voicemail: a large card with the time, and the
  counts move to a compact strip underneath (no overlap).
* iPhone disconnected: amber status at the top plus a solid amber banner with
  a crossed-out phone icon, "Check Bluetooth on your iPhone" and "The counts
  below may be out of date"; counts dimmed and "Latest" times hidden. Ambient
  shows the status in amber; Spatial OS outlines the notification region in amber.
* Privacy levels (`privacy` in the dashboard state):
  * `count`, the default: counts only, no names, never message text.
  * `names` (opt-in): caller / sender name on the card (gallery example 8).
  * `preview` (proposed opt-in): sender plus a two-line message preview, texts
    only, never for calls (gallery example 9). The bridge does not write this
    level yet; it would need a bridge change and the family's consent.
* No navigation tiles, no keyboard instructions, no ticker.

**Spatial OS.** MotiBeam header (mark, wordmark, weather, date, time), six areas
(CircleBeam, Home, Health & Wellness, Education, Productivity, Marketplace) with
vector icons, a gold selection outline, and a dedicated notification region:
right-hand column on 16:9, bottom band on 4:3. Transient cards appear inside that
region, never over the tiles. A ringing call still takes the full screen.

## Proposed changes for review (not made)

1. **Accessibility mode as the default home for the pilot install.** Add
   `ui_mode` (`accessibility` | `ambient` | `spatial`) to the dashboard config;
   in `spatial_os.py`, when `ui_mode` is not `spatial`, call
   `ui.modes.render()` instead of `draw_header/draw_grid/draw_footer`, keeping
   `NotificationCards` as the source of the active card. About 20 guarded lines;
   falls back to the current screen on any exception.
2. **Expose the active card** from `NotificationCards` (`active()` returning the
   current entry) instead of reading its private `_active`.
3. **Retire the emoji icons and keyboard footer** in Spatial OS mode once the new
   home is accepted.
4. **Weather**: reuse `spatial_os.fetch_weather`; map its condition to the three
   weather icons; hide the weather when the fetch fails (no "Weather: --").
5. **Evaluate on the real projector** before the install: contrast and type size
   at the participant's seating distance, with the remote viewer for review.

Deployment needs approval and is planned only after the 24-hour baseline ends;
it would be a renderer-only change (no Bluetooth, ANCS or bridge changes).
