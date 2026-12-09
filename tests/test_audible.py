"""Audible accessibility prototype: behaviour tests. Synthetic data only.

    python3 -m unittest tests.test_audible -v
"""
import io
import os
import re
import threading
import time
import unittest
import wave

from audible import phrases, tones
from audible.backends import RecordingBackend
from audible.player import Speaker
from audible.policy import Announcer

T0 = time.mktime((2026, 12, 8, 14, 0, 0, 0, 0, -1))      # 2 PM, outside quiet hours
NIGHT = time.mktime((2026, 12, 8, 23, 30, 0, 0, 0, -1))   # inside 22:00-07:00
QH = {"quiet_hours": {"start": "22:00", "end": "07:00"}, "audio_gather_s": 0}


def spoken(sp):
    return [p[1] for p in sp.backend.played if p[0] == "speech"]


def drain(sp, now):
    out = []
    while True:
        it = sp.play_one(now)
        if it is None:
            return out
        out.append(it.kind)


def speaker(**cfg):
    base = {"audio_mode": "generic"}
    base.update(QH)
    base.update(cfg)
    return Speaker(RecordingBackend(), base)


class Modes(unittest.TestCase):
    def test_silent_is_default_and_plays_nothing(self):
        sp = Speaker(RecordingBackend(), dict(QH))
        sp.notification(1, "call", now=T0)
        sp.notification(2, "message", now=T0)
        sp.link("disconnected", now=T0)
        sp.link("connected", now=T0 + 600)
        self.assertEqual(drain(sp, T0 + 601), [])
        self.assertEqual(sp.backend.played, [])

    def test_tone_mode_plays_only_tones(self):
        sp = speaker(audio_mode="tone")
        sp.notification(1, "message", now=T0)
        drain(sp, T0)
        self.assertEqual([p[0] for p in sp.backend.played], ["tone"])

    def test_generic_never_names(self):
        sp = speaker()
        sp.notification(1, "message", sender="Sample Contact", now=T0)
        drain(sp, T0)
        self.assertEqual(spoken(sp), ["You have a new message."])
        self.assertEqual(sp.backend.played[0][0], "tone")         # attention tone first

    def test_personal_needs_opt_in_and_names_privacy(self):
        for cfg, want in (
                ({"audio_mode": "personal"}, "You have a new message."),
                ({"audio_mode": "personal", "audio_personal_opt_in": True}, "You have a new message."),
                ({"audio_mode": "personal", "dashboard_privacy": "names"}, "You have a new message."),
                ({"audio_mode": "personal", "audio_personal_opt_in": True, "dashboard_privacy": "names"},
                 "New message from Sample Contact.")):
            sp = speaker(**cfg)
            sp.notification(1, "message", sender="Sample Contact", now=T0)
            drain(sp, T0)
            self.assertEqual(spoken(sp), [want], cfg)

    def test_no_message_body_can_be_spoken(self):
        # The API has no body parameter at all; a name is cleaned and capped.
        self.assertNotIn("body", Announcer.notification.__code__.co_varnames)
        self.assertEqual(phrases.clean_name("Sam \u0007\U0001F600 <script>"), "Sam script")
        self.assertLessEqual(len(phrases.clean_name("x" * 200)), phrases.NAME_MAX)

    def test_volume_and_rate_applied_and_clamped(self):
        sp = speaker(audio_volume=0.3, audio_speech_rate=120)
        sp.notification(1, "voicemail", now=T0)
        drain(sp, T0)
        tone, speech = sp.backend.played
        self.assertEqual(tone[2], 0.3)
        self.assertEqual(speech[2:], (120, 0.3))
        sp = speaker(audio_volume=7, audio_speech_rate=1000)
        sp.notification(1, "voicemail", now=T0)
        drain(sp, T0)
        self.assertEqual(sp.backend.played[-1][2:], (220, 1.0))


class Rules(unittest.TestCase):
    def test_quiet_hours(self):
        sp = speaker()
        sp.notification(1, "message", now=NIGHT)
        sp.notification(2, "call", now=NIGHT)
        self.assertEqual(drain(sp, NIGHT), [])
        sp = speaker(calls_bypass_quiet_hours=True)
        sp.notification(1, "message", now=NIGHT)
        sp.notification(2, "call", now=NIGHT)
        self.assertEqual(drain(sp, NIGHT), ["call"])

    def test_no_duplicates(self):
        sp = speaker()
        sp.notification(7, "missed_call", now=T0)
        drain(sp, T0)
        sp.notification(7, "missed_call", now=T0 + 5)
        self.assertEqual(drain(sp, T0 + 5), [])

    def test_hidden_kinds_not_announced(self):
        sp = speaker()
        sp.notification(1, "social", now=T0)
        sp.notification(2, "other", now=T0)
        self.assertEqual(drain(sp, T0), [])

    def test_resync_never_floods(self):
        sp = speaker()
        sp.link("connected", now=T0)
        for i in range(25):
            sp.notification(100 + i, "message", preexisting=True, now=T0 + 1)
        sp.sync_complete({"message": 25}, now=T0 + 3)
        self.assertEqual(drain(sp, T0 + 3), [])

    def test_optional_summary_once_after_real_absence(self):
        sp = speaker(audio_summary_after_reconnect=True)
        sp.link("connected", now=T0)
        sp.link("disconnected", now=T0 + 10)
        sp.link("connected", now=T0 + 40)                     # short: no summary
        sp.sync_complete({"message": 2}, now=T0 + 42)
        self.assertEqual(drain(sp, T0 + 42), [])
        sp.link("disconnected", now=T0 + 100)
        drain(sp, T0 + 400)                                   # link_lost after 120 s
        sp.link("connected", now=T0 + 600)
        for i in range(5):
            sp.notification(200 + i, "message", preexisting=True, now=T0 + 601)
        sp.sync_complete({"missed_call": 1, "message": 2, "social": 9}, now=T0 + 603)
        sp.sync_complete({"missed_call": 1, "message": 2}, now=T0 + 604)   # second: ignored
        drain(sp, T0 + 604)
        self.assertEqual(spoken(sp)[-2:], ["Your phone is connected again.",
                                           "While your iPhone was away: 1 missed call and 2 messages."])
        self.assertEqual(sum("away" in s for s in spoken(sp)), 1)

    def test_merge_close_messages(self):
        sp = speaker()
        for i in range(3):
            sp.notification(i, "message", sender="A", now=T0 + i)
        drain(sp, T0 + 3)
        self.assertEqual(spoken(sp), ["You have 3 new messages."])
        sp = speaker(audio_mode="personal", audio_personal_opt_in=True, dashboard_privacy="names")
        for i in range(2):
            sp.notification(i, "message", sender="Sample Contact", now=T0 + i)
        sp.notification(9, "missed_call", sender="Sample Caller", now=T0 + 2)
        sp.notification(10, "missed_call", sender="Someone Else", now=T0 + 3)
        drain(sp, T0 + 4)
        self.assertEqual(spoken(sp), ["You have 2 missed calls.", "2 new messages from Sample Contact."])

    def test_burst_is_gathered_into_one(self):
        sp = speaker(audio_gather_s=4)
        sp.notification(1, "message", now=T0)
        self.assertEqual(drain(sp, T0 + 1), [])               # waits for the burst
        sp.notification(2, "message", now=T0 + 2)
        sp.notification(3, "message", now=T0 + 3)
        self.assertEqual(drain(sp, T0 + 4), ["message"])
        self.assertEqual(spoken(sp), ["You have 3 new messages."])
        sp.notification(4, "call", now=T0 + 10)               # calls never wait
        self.assertEqual(drain(sp, T0 + 10), ["call"])

    def test_stale_items_are_dropped(self):
        sp = speaker()
        sp.notification(1, "message", now=T0)
        self.assertEqual(drain(sp, T0 + 600), [])


class Calls(unittest.TestCase):
    def test_call_first_and_holds_others_while_ringing(self):
        sp = speaker(audio_call_repeat_s=0)
        sp.notification(1, "message", now=T0)
        sp.notification(2, "call", now=T0 + 1)
        self.assertEqual(drain(sp, T0 + 2), ["call"])          # message held while ringing
        sp.removed(2, now=T0 + 8)                             # answered / declined
        self.assertEqual(drain(sp, T0 + 9), ["message"])

    def test_call_repeats_once_while_ringing(self):
        sp = speaker(audio_call_repeat_s=15)
        sp.notification(2, "call", now=T0)
        self.assertEqual(drain(sp, T0), ["call"])
        self.assertEqual(drain(sp, T0 + 10), [])
        self.assertEqual(drain(sp, T0 + 16), ["call"])
        self.assertEqual(drain(sp, T0 + 40), [])

    def test_missed_call_follows_call(self):
        sp = speaker(audio_call_repeat_s=0)
        sp.notification(2, "call", now=T0)
        drain(sp, T0)
        sp.notification(1, "message", now=T0 + 19)
        sp.removed(2, now=T0 + 20)
        sp.ann.cfg["audio_gather_s"] = 4
        self.assertEqual(drain(sp, T0 + 20.5), [])           # wait for a missed call
        sp.notification(3, "missed_call", now=T0 + 21)
        self.assertEqual(drain(sp, T0 + 25), ["missed_call", "message"])
        self.assertEqual(spoken(sp), ["Incoming call.", "You have a missed call.", "You have a new message."])

    def test_call_interrupts_speech_and_message_is_requeued(self):
        hold = threading.Event()
        sp = Speaker(RecordingBackend(hold=hold), dict(QH, audio_mode="generic",
                                                       audio_tone_before_speech=False,
                                                       audio_call_repeat_s=0))
        sp.notification(1, "message", now=T0)
        th = threading.Thread(target=sp.play_one, args=(T0,))
        th.start()
        for _ in range(400):
            if sp.backend.played:
                break
            time.sleep(0.005)
        self.assertTrue(sp.backend.played)
        sp.notification(2, "call", now=T0 + 1)                # interrupts the message
        th.join(2)
        self.assertFalse(th.is_alive())
        hold.set()
        self.assertEqual(drain(sp, T0 + 2), ["call"])
        sp.removed(2, now=T0 + 5)
        self.assertEqual(drain(sp, T0 + 6), ["message"])      # spoken after the call
        self.assertEqual(spoken(sp), ["You have a new message.", "Incoming call.", "You have a new message."])


class Cancel(unittest.TestCase):
    def test_removed_before_playing_is_never_spoken(self):
        sp = speaker()
        sp.notification(1, "message", now=T0)
        sp.notification(2, "message", now=T0 + 1)
        sp.removed(1, now=T0 + 2)
        drain(sp, T0 + 2)
        self.assertEqual(spoken(sp), ["You have a new message."])        # 2 -> 1
        sp = speaker()
        sp.notification(1, "voicemail", now=T0)
        sp.removed(1, now=T0 + 1)
        self.assertEqual(drain(sp, T0 + 1), [])

    def test_removed_while_playing_stops_and_is_not_requeued(self):
        hold = threading.Event()
        sp = Speaker(RecordingBackend(hold=hold), dict(QH, audio_mode="generic",
                                                       audio_tone_before_speech=False))
        sp.notification(1, "message", now=T0)
        th = threading.Thread(target=sp.play_one, args=(T0,))
        th.start()
        for _ in range(400):
            if sp.backend.played:
                break
            time.sleep(0.005)
        self.assertTrue(sp.backend.played)
        sp.removed(1, now=T0 + 1)
        th.join(2)
        self.assertFalse(th.is_alive())
        self.assertEqual(drain(sp, T0 + 2), [])


class Connection(unittest.TestCase):
    def test_flapping_link_is_quiet(self):
        sp = speaker()
        sp.link("connected", now=T0)
        t = T0
        for _ in range(10):                                  # 10 drops of 60 s
            sp.link("disconnected", now=t)
            self.assertEqual(drain(sp, t + 59), [])
            sp.link("connected", now=t + 60)
            self.assertEqual(drain(sp, t + 61), [])
            t += 120
        self.assertEqual(sp.backend.played, [])

    def test_loss_then_restored_once_and_rate_limited(self):
        sp = speaker()
        sp.link("connected", now=T0)
        sp.link("disconnected", now=T0 + 10)
        self.assertEqual(drain(sp, T0 + 100), [])
        self.assertEqual(drain(sp, T0 + 131), ["link_lost"])
        self.assertEqual(drain(sp, T0 + 400), [])            # said once per absence
        sp.link("connected", now=T0 + 500)
        self.assertEqual(drain(sp, T0 + 501), ["link_restored"])
        sp.link("disconnected", now=T0 + 900)                 # second long drop < 30 min later
        self.assertEqual(drain(sp, T0 + 1100), [])
        sp.link("connected", now=T0 + 1200)
        self.assertEqual(drain(sp, T0 + 1201), [])            # no "connected again" either
        sp.link("disconnected", now=T0 + 2500)                # > 30 min after the last one
        self.assertEqual(drain(sp, T0 + 2700), ["link_lost"])
        self.assertEqual(spoken(sp)[:2], ["Your phone is disconnected.",
                                          "Your phone is connected again."])

    def test_restored_before_loss_announced_cancels_it(self):
        sp = speaker()
        sp.link("disconnected", now=T0)
        sp.link("connected", now=T0 + 119)
        self.assertEqual(drain(sp, T0 + 300), [])


class Robustness(unittest.TestCase):
    def test_audio_failure_never_raises(self):
        class Broken(RecordingBackend):
            def speak(self, *a):
                raise OSError("no sink")
        sp = Speaker(Broken(), dict(QH, audio_mode="generic"))
        sp.notification(1, "message", now=T0)
        self.assertEqual(drain(sp, T0), ["message"])
        self.assertEqual(sp.errors, 1)

    def test_event_error_never_raises(self):
        sp = speaker()
        sp.ann.notification = None                            # break it
        sp.notification(1, "message", now=T0)
        self.assertEqual(sp.errors, 1)

    def test_thread_start_stop(self):
        sp = speaker(quiet_hours={}).start()          # real clock: no quiet hours
        sp.notification(1, "message")
        for _ in range(200):
            if spoken(sp):
                break
            time.sleep(0.01)
        sp.close()
        self.assertEqual(spoken(sp), ["You have a new message."])


class Privacy(unittest.TestCase):
    ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "audible")

    def test_no_microphone_or_recognition_or_network(self):
        bad = re.compile(r"arecord|pw-record|parecord|pyaudio|sounddevice|InputStream|vosk|"
                         r"speech_recognition|pocketsphinx|whisper|microphone\(|socket|urllib|"
                         r"requests|http[s]?://", re.I)
        for fn in os.listdir(self.ROOT):
            if fn.endswith(".py"):
                with open(os.path.join(self.ROOT, fn)) as f:
                    src = f.read()
                code = re.sub(r'""".*?"""', "", src, flags=re.S)
                self.assertIsNone(bad.search(code), "%s: %s" % (fn, bad.search(code)))

    def test_logs_contain_no_names_or_text(self):
        logs = []
        sp = Speaker(RecordingBackend(), dict(QH, audio_mode="personal", audio_personal_opt_in=True,
                                              dashboard_privacy="names"), log=logs.append)
        sp.notification(1, "message", sender="Sample Contact", now=T0)
        drain(sp, T0)
        self.assertTrue(logs)
        self.assertFalse(any("Sample" in l or "message from" in l for l in logs))
        self.assertFalse(any("Sample" in w for _t, w in sp.ann.log))


class Tones(unittest.TestCase):
    def test_valid_wavs_single_pitch_distinct(self):
        for ev, pat in tones.PATTERNS.items():
            data = tones.wav_bytes(ev)
            with wave.open(io.BytesIO(data)) as w:
                self.assertEqual((w.getnchannels(), w.getsampwidth()), (1, 2))
                self.assertAlmostEqual(w.getnframes() / w.getframerate(), tones.duration_s(ev), places=1)
            self.assertEqual(len({f for f, _m, _g in pat}), 1, ev)   # one pitch: no melody
        shapes = {ev: tuple((m, g) for _f, m, g in p) + (p[0][0],) for ev, p in tones.PATTERNS.items()}
        for a, b in (("call", "message"), ("message", "missed_call"), ("link_lost", "link_restored")):
            self.assertNotEqual(shapes[a], shapes[b])


if __name__ == "__main__":
    unittest.main()
