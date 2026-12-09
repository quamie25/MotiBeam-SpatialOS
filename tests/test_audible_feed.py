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
        self.assertEqual(speech, ["You have a missed call."])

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


class Service(unittest.TestCase):
    """The real service loop (motibeam_audible.run) with a recording backend."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d)
        self.cfg = os.path.join(self.d, "cfg.json")
        self.met = os.path.join(self.d, "delivery_metrics.jsonl")
        self.backends = []

    def config(self, **kw):
        c = {"audio_mode": "generic", "audio_gather_s": 0, "quiet_hours": {"start": "", "end": ""}}
        c.update(kw)
        with open(self.cfg, "w") as f:
            json.dump(c, f)
        os.utime(self.cfg, (time.time() + len(self.backends), time.time() + len(self.backends)))

    def append(self, *recs):
        with open(self.met, "a") as f:
            for r in recs:
                f.write(json.dumps(r) + "\n")

    def make(self, cfg):
        b = RecordingBackend()
        self.backends.append(b)
        return b

    def start(self):
        import threading
        self.stop = threading.Event()
        self.t = threading.Thread(target=lambda: setattr(self, "sp", svc.run(
            self.stop, make=self.make, config=self.cfg, metrics=self.met, period=0.05)))
        self.t.start()
        time.sleep(0.2)

    def finish(self):
        time.sleep(0.6)
        self.stop.set()
        self.t.join(5)
        return [p[1] for b in self.backends for p in b.played if p[0] == "speech"]

    def test_end_to_end_generic_and_restart_never_replays(self):
        self.config()
        self.append({"event": "shown", "id": 1, "category": "call"})     # before start: history
        self.start()
        self.append({"event": "shown", "id": 2, "category": "missed_call", "app": "Phone"})
        said = self.finish()
        self.assertEqual(said, ["You have a missed call."])
        self.start()                                                      # service restart
        self.append({"event": "shown", "id": 3, "category": "voicemail"})
        said = self.finish()
        self.assertEqual(said, ["You have a missed call.", "You have a voicemail."])

    def test_duplicate_records_announced_once(self):
        self.config()
        self.start()
        self.append(*[{"event": "shown", "id": 7, "category": "message"}] * 3)
        self.assertEqual(self.finish(), ["You have a new message."])

    def test_switching_to_silent_stops_announcements(self):
        self.config()
        self.start()
        self.config(audio_mode="silent")
        time.sleep(0.3)
        self.append({"event": "shown", "id": 8, "category": "message"})
        self.assertEqual(self.finish(), [])

    def test_rotation_while_running(self):
        self.config()
        self.append({"event": "bridge_start"})
        self.start()
        os.replace(self.met, self.met + ".1")
        self.append({"event": "shown", "id": 9, "category": "message"})
        self.assertEqual(self.finish(), ["You have a new message."])

    def test_unavailable_output_never_stops_the_service(self):
        class Broken(RecordingBackend):
            def play_wav(self, data, volume):
                raise OSError("no output device")

            def speak(self, text, rate, volume):
                raise OSError("no output device")
        self.make = lambda cfg: Broken()
        self.config()
        self.start()
        self.append({"event": "shown", "id": 10, "category": "message"})
        time.sleep(0.4)
        self.assertTrue(self.t.is_alive(), "service keeps running")
        self.finish()
        self.assertGreaterEqual(self.sp.errors, 1)

    def test_no_pw_play_means_not_available(self):
        orig = svc.shutil.which
        svc.shutil.which = lambda name: None
        try:
            self.assertFalse(svc.TonesOnly().available())
        finally:
            svc.shutil.which = orig

    def test_disconnect_and_reconnect_phrases(self):
        sp = Speaker(RecordingBackend(), dict(CFG, audio_mode="generic", audio_link_loss_delay_s=0))
        dispatch({"event": "link_state", "state": "synced"}, sp, now=NOON)
        dispatch({"event": "link_state", "state": "disconnected"}, sp, now=NOON + 1)
        sp.ann.tick(NOON + 2)
        drain(sp, NOON + 2)
        dispatch({"event": "link_state", "state": "synced"}, sp, now=NOON + 60)
        drain(sp, NOON + 60)
        said = [p[1] for p in sp.backend.played if p[0] == "speech"]
        self.assertEqual(said, ["Your phone is disconnected.", "Your phone is connected again."])

    def test_reconnect_announced_after_replay_without_link_record(self):
        """Real bridge sequence: link_state disconnected, then link_state
        reconnecting, sync_started, sync_complete (no link_state synced)."""
        sp = Speaker(RecordingBackend(), dict(CFG, audio_mode="generic", audio_link_loss_delay_s=60))
        for r in ({"event": "link_state", "state": "synced", "t": NOON - 900},
                  {"event": "link_state", "state": "disconnected", "t": NOON - 600},
                  {"event": "link_state", "state": "reconnecting", "t": NOON - 5},
                  {"event": "sync_started", "t": NOON - 4},
                  {"event": "sync_complete", "complete": True, "t": NOON - 1}):
            dispatch(r, sp)
            sp.ann.tick(r["t"] + 0.5)
            drain(sp, r["t"] + 0.5)
        said = [p[1] for p in sp.backend.played if p[0] == "speech"]
        self.assertEqual(said, ["Your phone is disconnected.", "Your phone is connected again."])

    def test_link_loss_timed_from_the_record(self):
        sp = Speaker(RecordingBackend(), dict(CFG, audio_mode="generic", audio_link_loss_delay_s=120))
        dispatch({"event": "link_state", "state": "synced", "t": NOON - 600}, sp)
        dispatch({"event": "link_state", "state": "disconnected", "t": NOON - 300}, sp)   # read 5 min late
        sp.ann.tick(NOON)
        drain(sp, NOON)
        said = [p[1] for p in sp.backend.played if p[0] == "speech"]
        self.assertEqual(said, ["Your phone is disconnected."])

    def test_quiet_hours_only_calls(self):
        night = time.mktime((2026, 12, 8, 23, 30, 0, 0, 0, -1))
        sp = Speaker(RecordingBackend(), dict(CFG, audio_mode="generic", calls_bypass_quiet_hours=True))
        dispatch({"event": "shown", "id": 1, "category": "message"}, sp, now=night)
        dispatch({"event": "shown", "id": 2, "category": "call"}, sp, now=night)
        drain(sp, night)
        said = [p[1] for p in sp.backend.played if p[0] == "speech"]
        self.assertEqual(said, ["Incoming call."])


class Demo(unittest.TestCase):
    def test_demo_speaks_exactly_the_pilot_phrases(self):
        svc.time.sleep, orig = (lambda s: None), svc.time.sleep
        try:
            b = RecordingBackend()
            out = svc.demo("generic", backend=b, log=lambda *a: None)
        finally:
            svc.time.sleep = orig
        said = [p[1] for p in b.played if p[0] == "speech"]
        self.assertEqual(said, ["Incoming call.", "You have a new message.", "You have a missed call.",
                                "You have a voicemail.", "Your phone is disconnected.",
                                "Your phone is connected again."])
