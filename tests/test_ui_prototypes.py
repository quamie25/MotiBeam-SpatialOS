"""Wall UI prototypes: every screen at every supported size passes the layout
checks (no overlap, on screen, minimum text size, no names when counts-only),
and the view model reads the real dashboard_state.json schema.

    SDL_VIDEODRIVER=dummy python3 -m unittest tests.test_ui_prototypes
"""
import os
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame  # noqa: E402

from ui import fixtures as F  # noqa: E402
from ui.checks import check  # noqa: E402
from ui.model import WallState  # noqa: E402
from ui.preview import draw  # noqa: E402


class UIPrototypes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((1, 1))

    def test_layouts(self):
        for scen in F.SCENARIOS + F.OPTIONAL + F.EXTRA:
            for size in F.SIZES:
                with self.subTest(scenario=scen[0], size=size):
                    surf, c, st = draw(size, scen)
                    self.assertEqual(check(c, scen[1], st), [])

    def test_call_takes_priority_in_every_mode(self):
        for mode in ("ambient", "accessibility", "spatial"):
            scen = ("t", mode, F.dashboard(), F.card("call"), None, "", {})
            surf, c, st = draw((1280, 720), scen)
            self.assertTrue(any(i[1].startswith("card_Incoming") for i in c.items), mode)

    def test_never_all_caught_up_when_unsure(self):
        d = F.dashboard(0, 0, 0)
        d["link"]["confidence"] = "low"
        st = WallState(d, now=F.NOW)
        self.assertFalse(st.trusted)
        surf, c, _ = draw((1280, 720), ("t", "ambient", d, None, None, "", {}))
        self.assertNotIn("Nothing new", [i[1] for i in c.items])

    def test_social_and_other_hidden_by_default(self):
        st = WallState(F.dashboard(), now=F.NOW)
        self.assertEqual(set(st.counts), {"missed_call", "message", "voicemail"})
        self.assertEqual(st.total, 6)

    def test_counts_only_is_default(self):
        st = WallState({"link": {"state": "synced"}}, now=F.NOW,
                       card=F.card("message", body=F.PREVIEW_TEXT))
        self.assertFalse(st.names)
        self.assertIsNone(st.card_name())
        self.assertIsNone(st.card_preview())

    def test_preview_only_for_texts(self):
        st = WallState(F.dashboard(privacy="preview"), now=F.NOW, card=F.card("call", body="x"))
        self.assertIsNone(st.card_preview())
        self.assertEqual(st.card_name(), "Sample contact")

    def test_offline_state(self):
        st = WallState(F.dashboard(link="disconnected", since=F.at(8, 38)), now=F.NOW)
        self.assertTrue(st.offline)
        self.assertEqual(st.connection_line(), "iPhone not connected")
        self.assertEqual(st.sync_line(), "Since 8:38 AM")


if __name__ == "__main__":
    unittest.main()
