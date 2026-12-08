"""
SIMULATED tests for the Notification Beam ingestion path (no iPhone needed).

    python3 tests/test_notification_beam.py

Covers the bridge (dedupe, filters, privacy, removal) and the renderer's
spool handling (queueing, call preemption, dismissal, no replay on restart),
headless via SDL's dummy video driver. Uses a temp spool dir; never touches
the live /tmp/motibeam_notifications spool.
"""
import json
import os
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

TMP = tempfile.mkdtemp(prefix="nbtest-")
os.environ["MOTIBEAM_SPOOL_DIR"] = TMP
os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"

import notification_bridge as nb  # noqa: E402

nb.SEEN_FILE = os.path.join(TMP, "seen.json")
nb.CONFIG_PATH = os.path.join(TMP, "cfg.json")
nb.STATE_DIR = TMP
nb.METRICS_FILE = os.path.join(TMP, "metrics.jsonl")

import pygame  # noqa: E402
import notification_cards as nc  # noqa: E402

nc.SPOOL_FILE = nb.SPOOL_FILE
nc.DISMISS_FILE = nb.DISMISS_FILE


def cfg(**kw):
    c = dict(nb.DEFAULT_CONFIG)
    c["quiet_hours"] = {"start": "", "end": ""}
    c.update(kw)
    with open(nb.CONFIG_PATH, "w") as f:
        json.dump(c, f)


def notif(i, app_id="com.apple.MobileSMS", title="Alice", body="Hello", name="Messages",
          category=4, date=None):
    return {"device_name": "iPhone", "device_handle": "/org/bluez/hci0/dev_X",
            "app_id": app_id, "app_name": name, "id": i, "title": title, "body": body,
            "positive_action": None, "negative_action": None, "category": category,
            "date": date if date is not None else time.strftime("%Y%m%dT%H%M%S"),
            "ns_received": time.time()}


def metrics():
    try:
        return [json.loads(l) for l in open(nb.METRICS_FILE)]
    except FileNotFoundError:
        return []


def reset():
    for f in os.listdir(TMP):
        os.unlink(os.path.join(TMP, f))
    cfg()


def spool():
    return nb._read_json_list(nb.SPOOL_FILE)


class BridgeTests(unittest.TestCase):
    def setUp(self):
        reset()
        self.b = nb.Bridge()
        self.b.seen = nb.Seen(nb.SEEN_FILE)

    def test_text_reaches_spool(self):
        e = self.b.handle_show(notif(1))
        self.assertIsNotNone(e)
        self.assertEqual(spool()[-1]["app"], "Messages")
        self.assertEqual(spool()[-1]["category"], "message")
        self.assertEqual(spool()[-1]["id"], 1)

    def test_incoming_call_category(self):
        self.b.handle_show(notif(2, app_id="com.apple.mobilephone", title="Bob",
                                 body="Incoming Call", name="Phone"))
        self.assertEqual(spool()[-1]["category"], "call")

    def test_same_caller_rings_again_is_shown(self):
        mk = lambda i: notif(i, app_id="com.apple.mobilephone", title="Bob",
                             body="Incoming Call", name="Phone")
        self.assertIsNotNone(self.b.handle_show(mk(20)))
        self.assertIsNotNone(self.b.handle_show(mk(21)))
        self.assertIsNone(self.b.handle_show(mk(21)))  # same id resent
        self.assertEqual(len(spool()), 2)

    def test_active_call_not_shown(self):
        d = notif(7, app_id="com.apple.mobilephone", title="Bob",
                  body="Active call", name="Phone")
        d["category"] = 12
        self.assertIsNone(self.b.handle_show(d))
        self.assertEqual(spool(), [])

    def test_modified_resend_is_duplicate(self):
        self.b.handle_show(notif(3))
        self.assertIsNone(self.b.handle_show(notif(3)))
        self.assertEqual(len(spool()), 1)

    def test_duplicate_survives_bridge_restart(self):
        self.b.handle_show(notif(4))
        b2 = nb.Bridge()
        b2.seen = nb.Seen(nb.SEEN_FILE)
        self.assertIsNone(b2.handle_show(notif(99999)))  # observer restarted: new id, same content
        self.assertEqual(len(spool()), 1)

    def test_same_text_after_ttl_shows_again(self):
        self.b.seen.ttl = 0.01
        self.b.handle_show(notif(5))
        time.sleep(0.05)
        self.assertIsNotNone(self.b.handle_show(notif(6)))

    def test_distinct_messages_all_shown(self):
        for i in range(5):
            self.b.handle_show(notif(10 + i, body="msg %d" % i))
        self.assertEqual(len(spool()), 5)

    def test_blocklist(self):
        cfg(app_blocklist=["whatsapp"])
        self.assertIsNone(self.b.handle_show(notif(20, app_id="net.whatsapp.WhatsApp", name="WhatsApp")))

    def test_quiet_hours_suppress_and_call_bypass(self):
        cfg(quiet_hours={"start": "00:00", "end": "23:59"})
        self.assertIsNone(self.b.handle_show(notif(30)))
        cfg(quiet_hours={"start": "00:00", "end": "23:59"}, calls_bypass_quiet_hours=True)
        self.assertIsNotNone(self.b.handle_show(notif(31, app_id="com.apple.mobilephone", body="Incoming Call")))

    def test_privacy_title_mode(self):
        cfg(privacy_mode="title")
        self.b.handle_show(notif(40, body="secret"))
        self.assertEqual(spool()[-1]["body"], "")

    def test_preview_truncation(self):
        cfg(max_preview_chars=20)
        self.b.handle_show(notif(41, body="x" * 200))
        self.assertEqual(len(spool()[-1]["body"]), 20)

    def test_dismiss_only_for_shown(self):
        self.b.handle_show(notif(50))
        self.assertTrue(self.b.handle_dismiss(50))
        self.assertFalse(self.b.handle_dismiss(51))
        self.assertEqual(nb._read_json_list(nb.DISMISS_FILE)[-1]["id"], 50)

    def test_ancs_category_mapping(self):
        self.b.handle_show(notif(60, app_id="com.apple.mobilephone", body="Incoming Call", category=1))
        self.b.handle_show(notif(61, app_id="com.apple.mobilephone", body="Missed Call", category=2))
        self.b.handle_show(notif(62, app_id="com.apple.mobilephone", body="Voicemail", category=3))
        self.assertEqual([e["category"] for e in spool()], ["call", "missed_call", "voicemail"])

    def test_legacy_payload_without_metadata(self):
        d = notif(63); del d["category"]; del d["date"]; del d["ns_received"]
        self.assertEqual(self.b.handle_show(d)["category"], "message")

    def test_latency_and_metrics_have_no_content(self):
        sent = time.strftime("%Y%m%dT%H%M%S", time.localtime(time.time() - 3))
        self.b.handle_show(notif(64, title="SECRET-TITLE", body="SECRET-BODY-123", date=sent))
        self.b.handle_show(notif(64, title="SECRET-TITLE", body="SECRET-BODY-123", date=sent))
        cfg(app_blocklist=["messages"])
        self.b.handle_show(notif(65, title="SECRET-TITLE", body="other SECRET"))
        self.b.handle_dismiss(64)
        m = metrics()
        self.assertEqual([r["event"] for r in m], ["shown", "duplicate", "filtered", "removed"])
        self.assertTrue(2.0 <= m[0]["latency_s"] <= 5.0)
        self.assertGreaterEqual(m[0]["pi_pipeline_ms"], 0)
        self.assertEqual(m[0]["body_chars"], len("SECRET-BODY-123"))
        raw = open(nb.METRICS_FILE).read()
        self.assertNotIn("SECRET", raw)

    def test_spool_cap(self):
        for i in range(30):
            self.b.handle_show(notif(100 + i, body="m%d" % i))
        self.assertEqual(len(spool()), nb.SPOOL_MAX)


class RendererTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        cls.screen = pygame.display.set_mode((1280, 720))

    def setUp(self):
        reset()
        self.b = nb.Bridge()
        self.b.seen = nb.Seen(nb.SEEN_FILE)
        self.r = nc.NotificationCards()

    def tick(self):
        self.r._last_poll = 0
        self.r.draw(self.screen)

    def test_card_drawn(self):
        self.b.handle_show(notif(1, body="hello there"))
        self.tick()
        self.assertEqual(self.r._active["id"], 1)

    def test_burst_is_queued_not_lost(self):
        for i in range(3):
            self.b.handle_show(notif(10 + i, body="b%d" % i))
        self.tick()
        seen_ids = [self.r._active["id"]]
        for _ in range(2):
            self.r._active_until = 0
            self.tick()
            seen_ids.append(self.r._active["id"])
        self.assertEqual(seen_ids, [10, 11, 12])

    def test_call_preempts_message(self):
        self.b.handle_show(notif(20, body="text"))
        self.tick()
        self.b.handle_show(notif(21, app_id="com.apple.mobilephone", body="Incoming Call"))
        self.tick()
        self.assertEqual(self.r._active["id"], 21)
        self.r._active_until = 0
        self.tick()
        self.assertEqual(self.r._active["id"], 20)  # message comes back after call

    def test_dismiss_takes_card_down(self):
        self.b.handle_show(notif(30, app_id="com.apple.mobilephone", body="Incoming Call"))
        self.tick()
        self.assertIsNotNone(self.r._active)
        self.b.handle_dismiss(30)
        self.tick()
        self.assertIsNone(self.r._active)

    def test_restart_does_not_replay_stale(self):
        self.b.handle_show(notif(40), now=time.time() - 120)
        self.tick()
        self.assertIsNone(self.r._active)

    def test_legacy_entries_without_id_still_render(self):
        nb._atomic_write_json(nb.SPOOL_FILE, [{"ts": time.time(), "app": "Phone",
                                               "title": "T", "body": "B", "card_seconds": 12,
                                               "category": "message"}])
        self.tick()
        self.assertEqual(self.r._active["title"], "T")

    def test_malformed_spool_never_raises(self):
        with open(nb.SPOOL_FILE, "w") as f:
            f.write("{not json")
        self.tick()
        self.assertIsNone(self.r._active)


if __name__ == "__main__":
    unittest.main(verbosity=2)
