"""Accessibility wall program (candidate): headless, synthetic data only.

    python3 -m unittest tests.test_wall_accessibility
"""
import json
import os
import sys
import tempfile
import time
import unittest

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pygame  # noqa: E402

import notification_cards as nc  # noqa: E402
import wall_accessibility as wa  # noqa: E402
from ui import fixtures as F  # noqa: E402
from ui import theme  # noqa: E402

SECRET_NAME, SECRET_TEXT = "Zelda Quorn", "the spare key is under the mat"


class Wall(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()

    def setUp(self):
        self.d = tempfile.mkdtemp()
        nc.SPOOL_FILE = os.path.join(self.d, "queue.json")
        nc.DISMISS_FILE = os.path.join(self.d, "dismissed.json")
        nc.DASH_FILE = os.path.join(self.d, "dashboard_state.json")
        self.drawn = []
        orig = theme.Canvas.text

        def spy(c, s, *a, **kw):
            self.drawn.append(str(s))
            return orig(c, s, *a, **kw)
        theme.Canvas.text = spy
        self.addCleanup(setattr, theme.Canvas, "text", orig)
        self.surf = pygame.Surface((1920, 1080))

    def write(self, path, data):
        with open(path, "w") as f:
            json.dump(data, f)

    def card(self, cid, category, title, body="", app="Messages"):
        return {"ts": time.time(), "id": cid, "app": app, "title": title, "body": body,
                "card_seconds": 12, "category": category}

    def draw(self):
        q = wa.CardQueue()
        q._last_poll = 0
        return wa.frame(self.surf, q, now=time.time())

    def test_three_tiles_with_counts(self):
        self.write(nc.DASH_FILE, F.dashboard(missed=2, messages=3, voicemail=1))
        st = self.draw()
        self.assertEqual((st.counts["missed_call"], st.counts["message"], st.counts["voicemail"]), (2, 3, 1))
        text = " ".join(self.drawn)
        for word in ("Missed calls", "Messages", "Voicemail"):
            self.assertIn(word, text)
        self.assertNotIn("Sample contact", text, "counts-only dashboard shows no names")

    def test_count_mode_card_shows_no_sender_or_text(self):
        # Even a spool written by a misconfigured bridge (title/body present)
        # is shown without them while the dashboard privacy is "count".
        self.write(nc.DASH_FILE, F.dashboard(privacy="count"))
        self.write(nc.SPOOL_FILE, [self.card(1, "message", SECRET_NAME, SECRET_TEXT)])
        st = self.draw()
        self.assertEqual(st.card_kind(), "message")
        text = " ".join(self.drawn)
        self.assertNotIn(SECRET_NAME, text)
        self.assertNotIn(SECRET_TEXT, text)

    def test_incoming_call_takes_the_screen_without_name(self):
        self.write(nc.DASH_FILE, F.dashboard())
        self.write(nc.SPOOL_FILE, [self.card(2, "call", SECRET_NAME, "", app="Phone")])
        st = self.draw()
        self.assertEqual(st.card_kind(), "call")
        self.assertNotIn(SECRET_NAME, " ".join(self.drawn))

    def test_names_only_after_opt_in(self):
        self.write(nc.DASH_FILE, F.dashboard(privacy="names"))
        self.write(nc.SPOOL_FILE, [self.card(3, "missed_call", "Sample caller", "", app="Phone")])
        self.draw()
        self.assertIn("Sample caller", " ".join(self.drawn))

    def test_malformed_inputs_do_not_raise(self):
        with open(nc.DASH_FILE, "w") as f:
            f.write("{broken")
        with open(nc.SPOOL_FILE, "w") as f:
            f.write("[{]")
        self.draw()                                  # must not raise
        self.write(nc.DASH_FILE, ["not", "a", "dict"])
        self.draw()

    def test_offline_banner(self):
        self.write(nc.DASH_FILE, F.dashboard(link="disconnected", since=time.time() - 3600))
        self.draw()
        self.assertTrue(any("Bluetooth" in t for t in self.drawn))

    def test_no_audio_capture_or_network_imports(self):
        src = open(os.path.join(ROOT, "wall_accessibility.py")).read()
        for word in ("sounddevice", "pyaudio", "vosk", "socket", "requests", "urllib", "subprocess", "mixer"):
            self.assertNotIn(word, src)


if __name__ == "__main__":
    unittest.main()
