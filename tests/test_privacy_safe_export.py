"""Synthetic-data tests for tools/privacy_safe_export.py (no Pi needed)."""
import importlib.util
import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("pse", os.path.join(ROOT, "tools", "privacy_safe_export.py"))
pse = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pse)


class Redaction(unittest.TestCase):
    def setUp(self):
        self.r = pse.Redactor(keep_apps=False)

    def test_mac_pseudonymised_stably(self):
        a = self.r.line("/org/bluez/hci0/dev_AA_BB_CC_DD_EE_01: ServicesResolved=True")
        b = self.r.line("connected AA:BB:CC:DD:EE:01 and 11:22:33:44:55:66")
        self.assertIn("DEV-1", a)
        self.assertIn("DEV-1", b)
        self.assertIn("DEV-2", b)
        self.assertIsNone(pse.MAC.search(a + b))

    def test_app_names_and_text_values_redacted(self):
        s = self.r.line("[bridge] >> WALL: id=7 app=Sample Chat category=message latency=0.4s title=\"Secret words\"")
        self.assertNotIn("Sample Chat", s)
        self.assertNotIn("Secret", s)
        self.assertIn("category=message", s)
        self.assertIn("latency=0.4s", s)
        self.assertTrue(pse.Redactor(True).line("app=Sample Chat category=x").startswith("app=Sample Chat"))

    def test_voice_lines_dropped(self):
        self.assertIsNone(self.r.line("[Voice:HEARD] anything spoken"))
        self.assertEqual(self.r.counts["voice_lines_dropped"], 1)

    def test_record_fields(self):
        rec = {"t": 1, "app": "Sample Chat", "device": "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_01",
               "title": "private", "body": "private", "title_chars": 7, "latency_s": 0.5,
               "nested": {"sender": "Sample Person", "ok": True}}
        out = json.dumps(self.r.record(rec))
        self.assertNotIn("private", out)
        self.assertNotIn("Sample", out)
        self.assertIsNone(pse.MAC.search(out))
        self.assertIn('"title_chars": 7', out)
        self.assertIn('"latency_s": 0.5', out)


if __name__ == "__main__":
    unittest.main()
