# Notification Dashboard for older adults — implementation plan (FOR REVIEW)

Status: **plan only, nothing implemented.** It follows the real-iPhone
validation of 2026-12-07 (see `NOTIFICATION_BEAM_ANCS.md`).

## 1. Problem

Today a notification is a transient card that shows for about 12 s and then
disappears. If Mr Q is out of the room, the wall is blank by the time he
looks. The dashboard is a **persistent, glanceable summary** of what still
needs attention, readable from across the room.

## 2. Definitions: "pending" vs "unread"

ANCS does not tell us whether a message has been read. It tells us whether a
notification **still exists** on the iPhone. The plan uses two states:

| State | Meaning | Source of truth | Cleared when |
|---|---|---|---|
| **Pending** | Still in the iPhone's Notification Centre | iPhone (ANCS Added / Removed, PreExisting resync on reconnect) | iPhone sends NotificationRemoved: opened, swiped away, call answered |
| **New on wall** | Arrived since Mr Q last acknowledged the wall | Pi (local) | Acknowledged at the wall (see §6), or it stops being pending |

- The big counts show **pending**, so the wall never disagrees with the phone.
- "New on wall" items get a highlight (border or "NEW" tag) so he can tell
  what changed since he last looked.
- An item removed on the phone disappears from the wall within about 1 s,
  matching today's measured removal sync.

## 3. What is shown

Priority order, top to bottom. Nothing scrolls, and the layout never needs
more than one screen.

1. **Missed calls** (ANCS category 2, plus a ringing call that ended without
   being answered): count, then the newest 3 callers with times
   ("Anne — 10:42"). Red/amber accent.
2. **Voicemail** (category 3): count.
3. **Messages pending** (Messages, WhatsApp, etc.): count per person, newest
   first, max 4 rows, then "+N more".
4. **Other apps** (mail, calendar, Home): one aggregated line, "3 other
   alerts". Hidden by default (configurable).

A ringing call still takes over the whole wall, as it does today. The
dashboard returns when the call ends.

When nothing is pending: a calm "All caught up" with the time, or the
existing clock/ambient scene, so a mostly empty wall isn't alarming.

## 4. Visual design (older-adult legibility)

- Minimum text height about 1/18 of the projected image height. Counts are
  much larger, about 1/6.
- High contrast: near-white on near-black, contrast ratio at least 7:1
  (WCAG AAA). Colour is never the only signal; every colour also has an icon
  and a word ("Missed call").
- One sans-serif typeface. No thin weights. No text animation. A single slow
  fade when the board changes.
- Times are relative and plain: "10 min ago", "this morning", "yesterday".
- The layout is defined in proportions, then tested on the real projection
  at the real viewing distance (grim screenshots plus a photo at 3 m).

## 5. Privacy (configurable, default "names only")

Extends the existing `privacy_mode` in `notification_beam.json`:

| Mode | Shown |
|---|---|
| `count` | Counts only ("2 missed calls, 3 messages") |
| `names` (default) | Counts + sender/caller names + times; no message text |
| `preview` | Names + first ~60 chars of the newest message per person |
| `full` | As preview, longer text (current transient-card behaviour) |

- Separate setting `dashboard_privacy`, so transient cards and the persistent
  board can differ (a visitor sees the board longer than a card).
- Optional "privacy hours": a schedule when the board drops to `count`.
- Message text is held **in RAM only**. The persisted state (§7) stores ids,
  category, app, sender name and times, never body text, so the metrics/logs
  policy is unchanged.

## 6. Acknowledgement ("I've seen it")

Needs a decision; it determines hardware. Options:

| Option | How | Notes |
|---|---|---|
| A. None (pending only) | The board follows the phone only | Simplest; "new" highlight fades after 30 min |
| B. Physical button | One USB/Bluetooth button by the chair, or a GPIO button | Most reliable for an 80-year-old; about £10 |
| C. Existing remote / voice | Whatever input the wall already has | Depends on current MotiBeam input |

**Recommendation:** ship **A** first (no hardware), add **B** if the pilot
shows he wants to clear the "new" marks. Acknowledging at the wall **never**
deletes anything on the iPhone. ANCS can perform a "negative action"
(dismiss) on the phone, but that is off by default; turning it on needs
explicit approval because it changes what the phone shows.

## 7. Sync and recovery

- **State store:** `~/.local/state/motibeam/dashboard_state.json`, written
  atomically (tmp + rename), metadata only. Survives bridge restart and
  reboot.
- **On iPhone reconnect:** iOS resends every notification still present with
  the PreExisting flag. The bridge treats this as a full resync: items it
  holds that are not re-sent within 10 s of `ancs_subscribed` become
  "cleared while disconnected" and are removed. New PreExisting items are
  added to pending, without a transient card or a "new" highlight beyond the
  first resync.
- **While disconnected:** the board stays up with a small, plain status line
  "Phone not connected since 14:05". Counts are kept, not zeroed, and greyed
  after 30 min so they aren't taken as current.
- **Bridge/renderer restart:** the renderer reads the state file at start.
  Nothing replays as a transient card.
- **Missed-call detection:** prefer ANCS category 2 from iOS. Fallback: a
  ringing call (category 1) removed without a category 12 (active call)
  following within 3 s counts as missed. Category 12 is the undocumented
  in-progress signal seen live.

## 8. Implementation outline (after approval)

1. Bridge: a `PendingStore` (add/remove/resync, PreExisting handling,
   missed-call inference) writing `dashboard_state.json` alongside the
   existing spool. Metrics gain `pending_counts` snapshots (counts only).
2. Renderer: a `dashboard.py` view in `MotiBeam-SpatialOS`, drawn when no
   transient card is active. The transient-card code is unchanged.
3. Config keys: `dashboard_enabled`, `dashboard_privacy`,
   `dashboard_show_other_apps`, `privacy_hours`, `ack_mode`.
4. Tests:
   - unit tests for the store (add/remove/resync/missed inference/restart)
     and the privacy modes;
   - a renderer snapshot test;
   - the fake-observer end-to-end test.
5. Real-phone validation, metadata only:
   - missed call;
   - 3 texts from 2 people;
   - opening one on the iPhone (removal shown on the board);
   - BT off, then clearing one on the phone, then BT on (resync shown);
   - Pi reboot (state restored);
   - a legibility photo from the chair.

Estimate: about 1.5–2 days of work plus one real-phone session. The feature
is behind `dashboard_enabled` (default off until the user is happy), and
rollback is setting the flag to false.

## 9. Decisions needed from you

1. Acknowledgement: A (none), B (physical button) or C (existing input)?
2. Default privacy for the persistent board: `names` (recommended) or other?
3. Show "other apps" line by default: yes / no?
4. Allow the wall to dismiss items on the iPhone (ANCS negative action)?
   Recommended: **no**.
