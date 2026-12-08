"""Synthetic wall states for previews and tests. No real people or messages.

The dictionaries use the exact dashboard_state.json schema written by
notification_bridge.py, so the prototypes are exercised through the same
parsing path they will use on the Pi.
"""
import time

NOW = time.mktime((2026, 12, 8, 9, 41, 0, 0, 0, -1))
WEATHER = {"temp": "72°", "key": "partly_cloudy", "label": "Partly cloudy"}


def at(h, m):
    return time.mktime((2026, 12, 8, h, m, 0, 0, 0, -1))


def _item(kind, t, n):
    return {"kind": kind, "t": t, "sender": "Sample contact %d" % n, "app": "Sample", "key": "k%d" % n,
            "category": kind}


def dashboard(missed=2, messages=3, voicemail=1, link="synced", since=None, privacy="count"):
    items = []
    times = {"missed_call": [at(9, 32), at(8, 10), at(7, 55)],
             "message": [at(9, 20), at(9, 5), at(7, 40), at(7, 2)],
             "voicemail": [at(8, 12), at(7, 30)]}
    n = 0
    for kind, cnt in (("missed_call", missed), ("message", messages), ("voicemail", voicemail)):
        for t in times[kind][:cnt]:
            n += 1
            items.append(_item(kind, t, n))
    return {
        "v": 2, "updated": NOW, "enabled": True, "privacy": privacy, "show_other": False,
        "recent_minutes": 30,
        "link": {"state": link, "since": since or at(9, 8), "last_sync": at(9, 38),
                 "last_sync_complete": True, "confidence": "high"},
        "counts": {"missed_call": missed, "voicemail": voicemail, "message": messages, "social": 4, "other": 2},
        "items": items,
    }


def card(category, ts=None, title="Sample contact", body=""):
    return {"id": 1, "category": category, "title": title, "app": "Sample", "body": body,
            "ts": ts or NOW, "card_seconds": 12}


PREVIEW_TEXT = "Running about ten minutes late. See you at lunch, no need to call back."


# name -> (mode, dashboard, card, weather, title, kwargs)
SCENARIOS = [
    ("1_ambient_home", "ambient", dashboard(), None, WEATHER, "Ambient home screen", {}),
    ("2_accessibility_dashboard", "accessibility", dashboard(), None, WEATHER, "Accessibility dashboard", {}),
    ("3_incoming_call", "accessibility", dashboard(), card("call"), WEATHER, "Incoming call", {}),
    ("4_incoming_text", "accessibility", dashboard(messages=4), card("message"), WEATHER, "Incoming text", {}),
    ("5_missed_call", "accessibility", dashboard(missed=3), card("missed_call", at(9, 40)), WEATHER,
     "Missed call", {}),
    ("6_phone_disconnected", "accessibility", dashboard(link="disconnected", since=at(8, 38)), None, WEATHER,
     "iPhone disconnected", {}),
    ("7_spatial_os", "spatial", dashboard(messages=4), card("message"), WEATHER,
     "Spatial OS navigation", {"selected": 0}),
]

# Optional privacy levels: OFF by default, shown so the family can decide.
OPTIONAL = [
    ("8_optional_caller_name", "accessibility", dashboard(privacy="names"),
     card("call", title="Sample Caller"), WEATHER, "Optional: caller name (opt-in)", {}),
    ("9_optional_message_preview", "accessibility", dashboard(messages=4, privacy="preview"),
     card("message", title="Sample Contact", body=PREVIEW_TEXT), WEATHER,
     "Optional: sender and message preview (opt-in)", {}),
]

# Extra states used by the layout tests (not in the gallery's main seven).
EXTRA = [
    ("x_access_all_zero", "accessibility", dashboard(0, 0, 0), None, None, "All zero, trusted", {}),
    ("x_access_big_counts", "accessibility", dashboard(3, 4, 2), None, None, "Large counts", {}),
    ("x_ambient_nothing", "ambient", dashboard(0, 0, 0), None, None, "Ambient, nothing new", {}),
    ("x_access_names", "accessibility", dashboard(privacy="names"), card("message"), None, "Names opt-in", {}),
    ("x_spatial_offline", "spatial", dashboard(link="disconnected", since=at(8, 38)), None, None,
     "Spatial, offline", {"selected": 4}),
    ("x_spatial_call", "spatial", dashboard(), card("call"), None, "Call over Spatial", {}),
]

SIZES = [(1280, 720), (1920, 1080), (1024, 768)]
