"""Spoken wording. Short, plain, the same words the wall shows.

Generic phrases never contain a name. Personal phrases add the sender or
caller name only (never message text) and are used only after explicit
opt-in (see policy.personal_allowed).
"""
import re

GENERIC = {
    # Pilot 01 wording (owner, 2026-12-08). No names, no message text.
    "call": "Incoming call.",
    "message": ("You have a new message.", "You have {n} new messages."),
    "missed_call": ("You have a missed call.", "You have {n} missed calls."),
    "voicemail": ("You have a voicemail.", "You have {n} voicemails."),
    "link_lost": "Your phone is disconnected.",
    "link_restored": "Your phone is connected again.",
}

PERSONAL = {
    "call": "Incoming call from {name}. Answer on your iPhone.",
    "message": ("New message from {name}.", "{n} new messages from {name}."),
    "missed_call": ("Missed call from {name}.", "{n} missed calls from {name}."),
    "voicemail": ("New voicemail from {name}.", "{n} new voicemails from {name}."),
}

SUMMARY_PARTS = {"missed_call": ("missed call", "missed calls"),
                 "voicemail": ("voicemail", "voicemails"),
                 "message": ("message", "messages")}

NAME_MAX = 40


def clean_name(name):
    """Keep a name speakable and short: letters, digits, spaces, basic
    punctuation; no control characters, emoji or very long strings."""
    if not name:
        return None
    s = re.sub(r"[^\w .,'&-]", " ", str(name), flags=re.UNICODE)
    s = re.sub(r"\s+", " ", s).strip(" .,-")
    return s[:NAME_MAX] or None


def phrase(kind, n=1, name=None):
    name = clean_name(name)
    table = PERSONAL if name and kind in PERSONAL else GENERIC
    p = table[kind]
    if isinstance(p, tuple):
        p = p[0] if n == 1 else p[1]
    return p.format(n=n, name=name)


def summary(counts):
    """'While your iPhone was away: 1 missed call and 2 messages.' Counts only."""
    parts = []
    for k in ("missed_call", "voicemail", "message"):
        n = int(counts.get(k) or 0)
        if n:
            one, many = SUMMARY_PARTS[k]
            parts.append("%d %s" % (n, one if n == 1 else many))
    if not parts:
        return None
    body = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]
    return "While your iPhone was away: %s." % body
