"""Audible service candidate: bridge metrics -> announcer. Synthetic data only.

    python3 -m unittest tests.test_audible_feed
"""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from audible.backends import RecordingBackend  # noqa: E402
from audible.feed import Follower, dispatch  # noqa: E402
from audible.player import Speaker  # noqa: E402
import motibeam_audible as svc  # noqa: E402

NOON = time.mktime((2026, 12, 8, 12, 0, 0, 0, 0, -1))
CFG = {"quiet_hours": {"start": "22:00", "end": "07:00"}, "audio_gather_s": 0}


def drain(sp, now):
    out = []
    while sp.play_one(now) is not None:
        pass
    return sp.backend.played


class Feed(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.path = os.path.join(self.d, "delivery_metrics.jsonl")

    def tearDown(self):
        shutil.rmtree(self.d)

    def append(self, *recs, raw=None):
        with open(self.path, "a") as f:
            for r in recs:
                f.write(json.dumps(r) + "\n")
            if raw:
                f.write(raw)

    def test_history_is_never_replayed(self):
        self.append({"event": "shown", "id": 1, "category": "call"})
        fol = Follower(self.path)
        self.assertEqual(fol.records(), [])
        self.append({"event": "shown", "id": 2, "category": "message"})
        self.assertEqual([r["id"] for r in fol.records()], [2])

    def test_partial_line_and_garbage(self):
        self.append({"event": "bridge_start"})
        fol = Follower(self.path)
        self.append(raw='{"event": "shown", "id": 3, "cat')
        self.assertEqual(fol.records(), [])
        self.append(raw='egory": "message"}\nnot json\n[1,2]\n')
        self.assertEqual(fol.records(), [{"event": "shown", "id": 3, "category": "message"}])

    def test_rotation_and_late_creation(self):
        fol = Follower(self.path)                   # file does not exist yet
        self.append({"event": "shown", "id": 4, "category": "message"})
        self.assertEqual([r["id"] for r in fol.records()], [4])
        os.replace(self.path, self.path + ".1")     # the bridge rotates at 2 MB
        self.append({"event": "shown", "id": 5, "category": "missed_call"})
        self.assertEqual([r["id"] for r in fol.records()], [5])


class Dispatch(unittest.TestCase):
    def sp(self, mode):
        return Speaker(RecordingBackend(), dict(CFG, audio_mode=mode))

    def test_generic_phrases_only(self):
        sp = self.sp("generic")
        dispatch({"event": "shown", "id": 1, "category": "missed_call", "app": "Phone"}, sp, now=NOON)
        played = drain(sp, NOON)
        speech = [p[1] for p in played if p[0] == "speech"]
        self.assertEqual(speech, ["Missed call."])

    def test_ignores_other_categories_and_events(self):
        sp = self.sp("tone")
        for r in ({"event": "shown", "id": 1, "category": "social"},
                  {"event": "shown", "id": 2, "category": "other"},
                  {"event": "replayed", "id": 3, "category": "message"},
                  {"event": "filtered", "id": 4, "category": "message"}):
            self.assertIsNone(dispatch(r, sp, now=NOON))
        self.assertEqual(drain(sp, NOON), [])

    def test_recovered_late_cards_not_announced_one_by_one(self):
        sp = self.sp("tone")
        for i in range(3):
            dispatch({"event": "shown", "id": 10 + i, "category": "message", "late": True}, sp, now=NOON)
        self.assertEqual(drain(sp, NOON), [])

    def test_removed_before_playing_cancels(self):
        sp = self.sp("tone")
        dispatch({"event": "shown", "id": 20, "category": "message"}, sp, now=NOON)
        dispatch({"event": "removed", "id": 20}, sp, now=NOON)
        self.assertEqual(drain(sp, NOON), [])

    def test_call_tone(self):
        sp = self.sp("tone")
        dispatch({"event": "shown", "id": 30, "category": "call"}, sp, now=NOON)
        self.assertTrue(any(p[0] == "tone" for p in drain(sp, NOON)))


class PilotConfig(unittest.TestCase):
    def cfgfile(self, **kw):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        p = os.path.join(d, "c.json")
        with open(p, "w") as f:
            json.dump(kw, f)
        return p

    def test_personal_and_unknown_modes_are_refused(self):
        self.assertEqual(svc.pilot_config(self.cfgfile(audio_mode="personal", audio_personal_opt_in=True))["audio_mode"], "silent")
        self.assertEqual(svc.pilot_config(self.cfgfile(audio_mode="loud"))["audio_mode"], "silent")
        c = svc.pilot_config(self.cfgfile(audio_mode="generic", audio_personal_opt_in=True))
        self.assertEqual((c["audio_mode"], c["audio_personal_opt_in"]), ("generic", False))
        self.assertEqual(svc.pilot_config("/nonexistent")["audio_mode"], "silent")

    def test_generic_without_speech_engine_uses_tones(self):
        c = {"audio_mode": "generic"}
        orig = svc.PiBackend.available
        svc.PiBackend.available = lambda self: False
        try:
            b = svc.make_backend(c, log=lambda *a: None)
        finally:
            svc.PiBackend.available = orig
        self.assertIsInstance(b, svc.TonesOnly)
        self.assertEqual(c["audio_mode"], "tone")

    def test_service_never_imports_capture_or_network(self):
        for fn in ("motibeam_audible.py", "audible/feed.py"):
            src = open(os.path.join(ROOT, fn)).read()
            for word in ("sounddevice", "pyaudio", "vosk", "arecord", "pw-record", "socket", "requests", "urllib"):
                self.assertNotIn(word, src, "%s: %s" % (fn, word))


if __name__ == "__main__":
    unittest.main()
