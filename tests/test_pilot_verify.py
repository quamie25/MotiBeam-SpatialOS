"""Unit tests for the mandatory acceptance checks in tools/pilot_verify.py.

    python3 -m unittest tests.test_pilot_verify

Synthetic files in a temporary directory only; no system command is run (sh()
is replaced) and nothing on this machine is read.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import pilot_verify as pv  # noqa: E402

PILOT_CFG = os.path.join(ROOT, "deploy", "pi5", "config", "notification_beam.pilot.json")
GOOD_ENV = ("MOTIBEAM_VOICE_INPUT_ENABLED=false MOTIBEAM_PRESENCE_ENABLED=false MOTIBEAM_WEATHER_ENABLED=false "
            "PYTHONNOUSERSITE=1 MOTIBEAM_AUDIO_DEVICE=sysdefault:CARD=S330")


class Base(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        pv.results.clear()
        pv.CONFIG = os.path.join(self.d, "cfg.json")
        pv.STATE = self.d
        pv.SPOOL = os.path.join(self.d, "queue.json")
        pv.sh = lambda cmd, user=False, timeout=20: (GOOD_ENV, 0)
        pv.PANEL_FILES = (os.path.join(self.d, "no-user-panel.ini"), os.path.join(self.d, "no-sys-panel.ini"))

    def tearDown(self):
        shutil.rmtree(self.d)

    def write_cfg(self, **kw):
        c = json.load(open(PILOT_CFG))
        for k, v in kw.items():
            if v is None:
                c.pop(k, None)
            else:
                c[k] = v
        with open(pv.CONFIG, "w") as f:
            json.dump(c, f)
        os.chmod(pv.CONFIG, 0o600)

    def fails(self):
        return [r["check"] for r in pv.results if r["level"] == "FAIL"]


class Config(Base):
    def test_shipped_pilot_config_passes(self):
        self.write_cfg()
        pv.check_config()
        self.assertEqual(self.fails(), [])

    def test_privacy_must_be_explicit_counts(self):
        for k, v in (("privacy_mode", "title"), ("privacy_mode", "full"), ("privacy_mode", None),
                     ("dashboard_privacy", "names"), ("dashboard_privacy", None)):
            pv.results.clear()
            self.write_cfg(**{k: v})
            pv.check_config()
            self.assertTrue(self.fails(), "%s=%s must FAIL" % (k, v))

    def test_features_and_audible(self):
        for k, v in (("voice_input_enabled", True), ("presence_enabled", True),
                     ("circlebeam_v2_enabled", True), ("audio_mode", "generic"), ("dashboard_enabled", False)):
            pv.results.clear()
            self.write_cfg(**{k: v})
            pv.check_config()
            self.assertTrue(self.fails(), "%s=%s must FAIL" % (k, v))
        pv.active = lambda u: True
        pv.sh = lambda cmd, user=False, timeout=20: ("closed\nyes\n" if "DevicePolicy" in cmd else GOOD_ENV, 0)
        for ok_mode in ("tone", "generic"):
            pv.results.clear()
            self.write_cfg(audio_mode=ok_mode)
            pv.check_config(allow_audible=True)
            self.assertEqual(self.fails(), [], ok_mode)
        for bad in ({"audio_mode": "personal"}, {"audio_mode": "generic", "audio_personal_opt_in": True}):
            pv.results.clear()
            self.write_cfg(**bad)
            pv.check_config(allow_audible=True)
            self.assertTrue(self.fails(), "spoken names must FAIL: %s" % bad)

    def test_config_must_be_owner_only(self):
        self.write_cfg()
        os.chmod(pv.CONFIG, 0o644)
        pv.check_config()
        self.assertIn("config owner-only", self.fails())


class DataOnDisk(Base):
    def dash(self, privacy="count", sender=None):
        with open(os.path.join(self.d, "dashboard_state.json"), "w") as f:
            json.dump({"privacy": privacy, "items": [{"kind": "message", "sender": sender}]}, f)

    def spool(self, *entries):
        with open(pv.SPOOL, "w") as f:
            json.dump(list(entries), f)

    def test_generic_cards_pass(self):
        self.dash()
        self.spool({"app": "Phone", "title": "Missed call", "body": ""},
                   {"app": "Messages", "title": "Messages", "body": "1 notification"})
        pv.check_data_privacy()
        self.assertEqual(self.fails(), [])

    def test_names_or_text_fail(self):
        self.dash(sender="Someone")
        self.spool({"app": "Messages", "title": "Someone", "body": ""})
        pv.check_data_privacy()
        self.assertEqual(len(self.fails()), 2)
        pv.results.clear()
        self.dash()
        self.spool({"app": "Messages", "title": "New message", "body": "private words"})
        pv.check_data_privacy()
        self.assertEqual(self.fails(), ["wall cards hold no names or text"])

    def test_nothing_printed_from_content(self):
        self.dash(sender="Someone")
        self.spool({"app": "Messages", "title": "Someone", "body": "private words"})
        pv.check_data_privacy()
        blob = json.dumps(pv.results)
        self.assertNotIn("Someone", blob)
        self.assertNotIn("private words", blob)


class Startup(Base):
    def test_helper_units_are_not_second_wall_launchers(self):
        units = ["motibeam-wall.service enabled", "motibeam-bt-not-pairable.service enabled",
                 "motibeam-audible.service enabled", "motibeam-spatial-os.service enabled"]
        pv.sh = lambda cmd, user=False, timeout=20: (
            "\n".join(units) if "list-unit-files" in cmd else
            "1 python3 -u spatial_os.py" if cmd.startswith("ps") else "", 0)
        pv.active = lambda u: True
        pv.enabled = lambda u: "enabled"
        real_glob = pv.glob.glob
        pv.glob.glob = lambda pat: []          # no autostart files (and no /home automount on macOS)
        try:
            pv.check_startup()
        finally:
            pv.glob.glob = real_glob
        r = {x["check"]: x for x in pv.results}
        self.assertEqual(r["no second wall launcher (systemd)"]["level"], "FAIL")
        self.assertEqual(r["no second wall launcher (systemd)"]["detail"], "motibeam-spatial-os.service")


class Isolation(Base):
    def test_second_phone_event_fails(self):
        with open(os.path.join(self.d, "delivery_metrics.jsonl"), "w") as f:
            f.write(json.dumps({"event": "multiple_devices", "devices": ["a", "b"]}) + "\n")
        pv.sh = lambda cmd, user=False, timeout=20: ("Pairable: no\nDiscoverable: no\n", 0)
        pv.enabled = lambda u: "enabled"
        pv.active = lambda u: True
        pv.bt_addr = lambda: None
        pv.check_bluetooth(None)
        self.assertIn("no second phone delivering notifications", self.fails())

    def test_pairable_fails(self):
        pv.sh = lambda cmd, user=False, timeout=20: ("Pairable: yes\nDiscoverable: no\n", 0)
        pv.active = lambda u: True
        pv.bt_addr = lambda: None
        pv.check_bluetooth(None)
        self.assertIn("not pairable outside a pairing session", self.fails())

    def test_panel_bluetooth_widget_fails(self):
        pv.sh = lambda cmd, user=False, timeout=20: ("Pairable: no\nDiscoverable: no\n", 0)
        pv.enabled = lambda u: "enabled"
        pv.active = lambda u: True
        pv.bt_addr = lambda: None
        d = os.path.join(self.d, "panel"); os.mkdir(d)
        usr, sysf = os.path.join(d, "user.ini"), os.path.join(d, "sys.ini")
        open(sysf, "w").write("[panel]\nwidgets_left=smenu\nwidgets_right=tray bluetooth spacing2 clock\n")
        pv.PANEL_FILES = (usr, sysf)
        pv.check_bluetooth(None)
        self.assertIn("desktop panel has no Bluetooth widget", self.fails())
        pv.results.clear()
        open(usr, "w").write("[panel]\nwidgets_right=tray spacing2 clock\n")
        pv.check_bluetooth(None)
        self.assertNotIn("desktop panel has no Bluetooth widget", self.fails())

    def test_pairable_off_unit_required(self):
        pv.sh = lambda cmd, user=False, timeout=20: ("Pairable: no\nDiscoverable: no\n", 0)
        pv.enabled = lambda u: "disabled" if u == "motibeam-bt-not-pairable.service" else "enabled"
        pv.active = lambda u: True
        pv.bt_addr = lambda: None
        pv.check_bluetooth(None)
        self.assertIn("pairing switched off after every Bluetooth start", self.fails())
        pv.results.clear()
        pv.enabled = lambda u: "enabled"
        pv.check_bluetooth(None)
        self.assertNotIn("pairing switched off after every Bluetooth start", self.fails())


if __name__ == "__main__":
    unittest.main()
