"""CircleBeam v2 message schema. Closed by design.

One JSON object per line, at most MAX_LINE bytes. Only the types and fields
below exist; anything else is rejected and the connection is closed. There is
no free-text field, so names, message text, wellness or education answers
cannot be carried (no cross-household personal data).

Every message has a random id and a timestamp. A receiver rejects messages
outside the clock window and ids it has already seen (replay protection on top
of TLS).
"""
import json
import re
import secrets
import time
from collections import OrderedDict

MAX_LINE = 1024
CLOCK_WINDOW_S = 120
_ID = re.compile(r"^[0-9a-f]{32}$")

TYPES = {
    "HELLO": set(),
    "PING": set(),
    "PONG": set(),
    "CALL_REQUEST": {"call_id"},
    "ACCEPT": {"call_id"},
    "DECLINE": {"call_id"},
    "END": {"call_id", "reason"},
    "NUDGE": set(),
}
END_REASONS = {"hangup", "timeout", "busy", "error"}
BASE = {"type", "id", "ts"}


class ProtocolError(Exception):
    pass


def new_id():
    return secrets.token_hex(16)


def make(mtype, now=None, **fields):
    m = {"type": mtype, "id": new_id(), "ts": int(now if now is not None else time.time())}
    m.update(fields)
    validate_shape(m)
    return (json.dumps(m, separators=(",", ":")) + "\n").encode()


def validate_shape(m):
    if not isinstance(m, dict):
        raise ProtocolError("not an object")
    t = m.get("type")
    if t not in TYPES:
        raise ProtocolError("unknown type")
    extra = set(m) - BASE - TYPES[t]
    if extra:
        raise ProtocolError("field not allowed")
    missing = (BASE | (TYPES[t] - {"reason"})) - set(m)
    if missing:
        raise ProtocolError("field missing")
    if not (isinstance(m["id"], str) and _ID.match(m["id"])):
        raise ProtocolError("bad id")
    if not isinstance(m["ts"], int) or isinstance(m["ts"], bool):
        raise ProtocolError("bad ts")
    if "call_id" in m and not (isinstance(m["call_id"], str) and _ID.match(m["call_id"])):
        raise ProtocolError("bad call_id")
    if "reason" in m and m["reason"] not in END_REASONS:
        raise ProtocolError("bad reason")


class Receiver:
    """Parses lines from one authenticated peer; rejects replays and stale clocks."""

    def __init__(self, seen_max=4096, clock=time.time):
        self._seen = OrderedDict()
        self._seen_max = seen_max
        self._clock = clock

    def parse(self, line):
        if len(line) > MAX_LINE:
            raise ProtocolError("line too long")
        try:
            m = json.loads(line.decode("utf-8"))
        except Exception:
            raise ProtocolError("not JSON")
        validate_shape(m)
        if abs(self._clock() - m["ts"]) > CLOCK_WINDOW_S:
            raise ProtocolError("outside clock window")
        if m["id"] in self._seen:
            raise ProtocolError("replay")
        self._seen[m["id"]] = True
        while len(self._seen) > self._seen_max:
            self._seen.popitem(last=False)
        return m
