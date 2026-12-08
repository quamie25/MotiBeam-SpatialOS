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
nb.DASH_FILE = os.path.join(TMP, "dashboard_state.json")

import pygame  # noqa: E402
import notification_cards as nc  # noqa: E402

nc.SPOOL_FILE = nb.SPOOL_FILE
nc.DISMISS_FILE = nb.DISMISS_FILE
nc.DASH_FILE = nb.DASH_FILE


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

    # ---- residential privacy default (2026-12-08 review) ----------------
    SECRET_NAME, SECRET_TEXT = "Zelda Quorn", "the spare key is under the mat"

    def assert_spool_private(self, expect_title):
        e = spool()[-1]
        blob = json.dumps(spool()) + json.dumps(dash())
        self.assertNotIn(self.SECRET_NAME, blob)
        self.assertNotIn(self.SECRET_TEXT, blob)
        self.assertEqual(e["title"], expect_title)
        self.assertEqual(e["body"], "")

    def test_default_is_count_for_every_card_kind(self):
        cfg()                                         # built-in defaults
        self.assertEqual(nb.DEFAULT_CONFIG["privacy_mode"], "count")
        cases = ((50, "com.apple.mobilephone", 1, "Phone", "Incoming call"),
                 (51, "com.apple.mobilephone", 2, "Phone", "Missed call"),
                 (52, "com.apple.mobilephone", 3, "Phone", "Voicemail"),
                 (53, "com.apple.MobileSMS", 4, "Messages", "New message"))
        for i, app_id, cat, name, label in cases:
            self.b.handle_show(notif(i, app_id=app_id, category=cat, name=name,
                                     title=self.SECRET_NAME, body=self.SECRET_TEXT))
            self.assert_spool_private(label)

    def test_unknown_mode_and_broken_config_fail_closed(self):
        cfg(privacy_mode="counts")                    # typo
        self.b.handle_show(notif(60, title=self.SECRET_NAME, body=self.SECRET_TEXT))
        self.assert_spool_private("New message")
        with open(nb.CONFIG_PATH, "w") as f:
            f.write("{not json")
        self.b.handle_show(notif(61, title=self.SECRET_NAME, body=self.SECRET_TEXT + "!"))
        self.assert_spool_private("New message")
        os.unlink(nb.CONFIG_PATH)                     # missing config
        self.b.handle_show(notif(62, title=self.SECRET_NAME, body=self.SECRET_TEXT + "?"))
        self.assert_spool_private("New message")

    def test_names_and_text_only_with_explicit_opt_in(self):
        cfg(privacy_mode="title")
        self.b.handle_show(notif(70, title=self.SECRET_NAME, body=self.SECRET_TEXT))
        self.assertEqual(spool()[-1]["title"], self.SECRET_NAME)
        self.assertEqual(spool()[-1]["body"], "")
        cfg(privacy_mode="full")
        self.b.handle_show(notif(71, title=self.SECRET_NAME, body="full opt-in text"))
        self.assertEqual(spool()[-1]["body"], "full opt-in text")

    def test_preview_truncation(self):
        cfg(max_preview_chars=20, privacy_mode="full")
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
        self.assertEqual([r["event"] for r in m], ["shown", "duplicate", "filtered", "pending_cleared", "removed"])
        self.assertTrue(2.0 <= m[0]["latency_s"] <= 5.0)
        self.assertGreaterEqual(m[0]["pi_pipeline_ms"], 0)
        self.assertEqual(m[0]["body_chars"], len("SECRET-BODY-123"))
        raw = open(nb.METRICS_FILE).read()
        self.assertNotIn("SECRET", raw)

    def test_spool_cap(self):
        for i in range(30):
            self.b.handle_show(notif(100 + i, body="m%d" % i))
        self.assertEqual(len(spool()), nb.SPOOL_MAX)


def dash():
    if not os.path.exists(nb.DASH_FILE):
        return {"counts": {"missed_call": 0, "voicemail": 0, "message": 0, "social": 0,
                           "other": 0}}
    with open(nb.DASH_FILE) as f:
        return json.load(f)


FIXED_DATE = time.strftime("%Y%m%dT%H%M%S")


def pre(i, **kw):
    kw.setdefault("date", FIXED_DATE)
    d = notif(i, **kw)
    d["preexisting"] = True
    return d


class PendingStoreTests(unittest.TestCase):
    """Dashboard pending store: add/remove, reconnect resync, privacy."""

    def setUp(self):
        reset()
        for f in (nb.DASH_FILE,):
            if os.path.exists(f):
                os.unlink(f)
        cfg()
        self.b = nb.Bridge()
        self.b.seen = nb.Seen(nb.SEEN_FILE)

    def sync(self, *items, complete=True, forced=True, undetailed=None):
        self.b.handle_sync({"state": "started", "device_handle": "/x"})
        for d in items:
            self.b.handle_show(d)
        und = undetailed or {}
        self.b.handle_sync({"state": "complete", "complete": complete, "forced": forced,
                            "replayed": len(items) + sum(len(v) for v in und.values()),
                            "missing_details": 0, "undetailed": und,
                            "detail_categories": [1, 2, 3, 4]})

    # ---- V0.2.1: classification
    def test_social_app_is_not_a_message_by_default(self):
        self.b.handle_show(notif(200, app_id="com.facebook.Facebook", name="Facebook"))
        self.b.handle_show(notif(201, app_id="net.whatsapp.WhatsApp", name="WhatsApp"))
        c = dash()["counts"]
        self.assertEqual((c["message"], c["social"]), (1, 1))

    def test_social_as_messages_opt_in(self):
        cfg(dashboard_social_as_messages=True)
        self.b.handle_show(notif(202, app_id="com.burbn.barcelona", name="Threads"))
        self.assertEqual(dash()["counts"]["message"], 1)

    def test_messaging_allowlist_configurable(self):
        cfg(messaging_apps=["com.example.chat"])
        self.b.handle_show(notif(203, app_id="com.example.chat", name="Chat"))
        self.b.handle_show(notif(204, app_id="net.whatsapp.WhatsApp", name="WhatsApp"))
        c = dash()["counts"]
        self.assertEqual((c["message"], c["social"]), (1, 1))

    def test_config_change_reclassifies_stored_items(self):
        self.b.handle_show(notif(205, app_id="com.facebook.Facebook", name="Facebook"))
        self.assertEqual(dash()["counts"]["message"], 0)
        cfg(dashboard_social_as_messages=True)
        self.b.write_dashboard()
        self.assertEqual(dash()["counts"]["message"], 1)

    def test_non_social_category_is_other(self):
        self.b.handle_show(notif(206, app_id="com.google.Gmail", name="Gmail", category=6))
        self.assertEqual(dash()["counts"]["other"], 1)

    # ---- V0.2.1: undetailed replay items
    def test_undetailed_items_counted_and_removable(self):
        self.sync(undetailed={"6": [301, 302], "7": [303]})
        c = dash()["counts"]
        self.assertEqual((c["other"], c["message"]), (3, 0))
        self.b.handle_dismiss(302)
        self.assertEqual(dash()["counts"]["other"], 2)
        self.assertTrue([r for r in metrics() if r["event"] == "pending_cleared"
                         and r.get("undetailed")])

    def test_undetailed_replaced_each_sync(self):
        self.sync(undetailed={"6": [301, 302]})
        self.sync(undetailed={"6": [401]})
        self.assertEqual(dash()["counts"]["other"], 1)

    def test_live_other_item_pruned_when_replay_counts_it_undetailed(self):
        self.b.handle_show(notif(207, app_id="com.google.Gmail", name="Gmail", category=6))
        self.sync(undetailed={"6": [1207]})
        self.assertEqual(dash()["counts"]["other"], 1)   # not double counted

    def test_legacy_social_message_reclassified_on_match(self):
        self.b.handle_show(notif(208, app_id="com.facebook.Facebook", name="Facebook",
                                 title="F", date=FIXED_DATE))
        it = self.b.store.items[0]
        it["kind"] = "message"; it.pop("app_id"); it.pop("ancs_cat")   # pre-V0.2.1 record
        self.sync(pre(1208, app_id="com.facebook.Facebook", name="Facebook", title="F"))
        self.assertEqual((dash()["counts"]["message"], dash()["counts"]["social"]), (0, 1))

    # ---- V0.2.1: sync confidence
    def test_high_confidence_sync(self):
        self.sync(pre(500))
        self.assertEqual(dash()["link"]["confidence"], "high")

    def test_unforced_sync_is_medium_and_prunes_on_second_absence(self):
        self.b.handle_show(notif(501, title="A", date=FIXED_DATE))
        self.sync(pre(1502, title="Z"), forced=False)     # A absent once
        self.assertEqual(dash()["counts"]["message"], 2)
        self.assertEqual(dash()["link"]["confidence"], "medium")
        self.sync(pre(2502, title="Z"), forced=False)     # A absent twice
        self.assertEqual(dash()["counts"]["message"], 1)

    def test_suspicious_drop_keeps_items_one_round(self):
        for i in range(12):
            self.b.handle_show(notif(510 + i, title="T%d" % i, date=FIXED_DATE))
        self.sync(pre(1510, title="T0"))                 # 1 of 12 replayed
        d = dash()
        self.assertEqual(d["counts"]["message"], 12)
        self.assertEqual((d["link"]["state"], d["link"]["confidence"]), ("synced", "medium"))
        self.sync(pre(2510, title="T0"))                 # absent twice: genuinely cleared
        self.assertEqual(dash()["counts"]["message"], 1)
        self.assertEqual(dash()["link"]["confidence"], "high")

    def test_matched_item_resets_absence(self):
        self.b.handle_show(notif(530, title="A", date=FIXED_DATE))
        self.sync(pre(1531, title="Z"), forced=False)
        self.sync(pre(1530, title="A"), pre(1532, title="Z"), forced=False)
        self.sync(pre(2531, title="Z"), forced=False)
        self.assertEqual(dash()["counts"]["message"], 2)   # A survives: absent once

    def test_aborted_sync_prunes_nothing(self):
        self.b.handle_show(notif(540, title="A", date=FIXED_DATE))
        self.sync(pre(1540, title="A"), undetailed={"6": [601]})
        self.b.handle_sync({"state": "started"})
        self.b.handle_sync({"state": "aborted", "reason": "disconnected",
                            "dropped_requests": 40, "replayed": 3})
        d = dash()
        self.assertEqual((d["counts"]["message"], d["counts"]["other"]), (1, 1))
        self.assertEqual(d["link"]["confidence"], "low")
        self.assertTrue([r for r in metrics() if r["event"] == "sync_aborted"])
        self.b.handle_sync({"state": "started"})          # next session: old ids invalid
        self.sync(pre(2540, title="A"), undetailed={"6": [2601]})
        self.assertEqual((dash()["counts"]["message"], dash()["counts"]["other"]), (1, 1))

    def test_link_drop_lowers_confidence(self):
        self.sync()
        self.b.link("disconnected")
        self.assertEqual(dash()["link"]["confidence"], "low")

    def test_fresh_message_pending_until_removed(self):
        self.b.handle_show(notif(1))
        self.assertEqual(dash()["counts"]["message"], 1)
        self.b.handle_dismiss(1)
        self.assertEqual(dash()["counts"]["message"], 0)

    def test_counts_only_by_default_no_names_or_text_on_disk(self):
        self.b.handle_show(notif(2, title="SECRET-NAME", body="SECRET-BODY"))
        raw = open(nb.DASH_FILE).read()
        self.assertNotIn("SECRET", raw)
        self.assertEqual(dash()["privacy"], "count")
        self.assertFalse(dash()["enabled"])

    def test_names_mode_keeps_sender_never_body(self):
        cfg(dashboard_privacy="names")
        self.b.handle_show(notif(3, title="Anne", body="SECRET-BODY"))
        raw = open(nb.DASH_FILE).read()
        self.assertIn("Anne", raw)
        self.assertNotIn("SECRET", raw)
        cfg(dashboard_privacy="count")       # opting out strips names
        self.b.write_dashboard()
        self.assertNotIn("Anne", open(nb.DASH_FILE).read())

    def test_state_file_is_owner_only(self):
        self.b.handle_show(notif(4))
        self.assertEqual(os.stat(nb.DASH_FILE).st_mode & 0o777, 0o600)
        self.assertEqual(os.stat(os.path.dirname(nb.DASH_FILE)).st_mode & 0o077, 0)

    def test_replay_gives_no_card_but_is_pending(self):
        self.sync(pre(5))
        self.assertEqual(spool(), [])
        self.assertEqual(dash()["counts"]["message"], 1)
        self.assertEqual(dash()["link"]["state"], "synced")

    def test_text_received_during_gap_gets_late_card(self):
        self.sync()                                   # establishes last_sync
        self.b.link("disconnected")
        time.sleep(1.1)
        when = time.strftime("%Y%m%dT%H%M%S")
        self.sync(pre(30, title="Anne", body="sent while away", date=when))
        self.assertEqual(len(spool()), 1)
        self.assertTrue([r for r in metrics() if r["event"] == "shown" and r.get("late")])

    def test_recovered_late_card_is_private_by_default(self):
        cfg(dashboard_enabled=True)                   # privacy defaults untouched
        self.sync()
        self.b.link("disconnected")
        time.sleep(1.1)
        when = time.strftime("%Y%m%dT%H%M%S")
        self.sync(pre(31, title="Zelda Quorn", body="sent while away", date=when))
        self.assertEqual(len(spool()), 1)
        self.assertEqual(spool()[-1]["title"], "New message")
        blob = json.dumps(spool()) + json.dumps(dash()) + open(nb.METRICS_FILE).read()
        self.assertNotIn("Zelda", blob)
        self.assertNotIn("sent while away", blob)

    def test_late_cards_capped(self):
        self.sync()
        self.b.link("disconnected")
        time.sleep(1.1)
        when = time.strftime("%Y%m%dT%H%M%S")
        self.sync(*[pre(40 + i, title="P%d" % i, body="x", date=when) for i in range(6)])
        self.assertEqual(len(spool()), nb.LATE_CARDS_PER_SYNC)
        self.assertEqual(dash()["counts"]["message"], 6)

    def test_empty_replay_untrusted_unless_forced(self):
        self.b.handle_show(notif(50, title="A", body="x"))
        self.b.handle_sync({"state": "started"})
        self.b.handle_sync({"state": "complete", "complete": True, "replayed": 0})
        self.assertEqual(dash()["counts"]["message"], 1)          # kept
        self.assertEqual(dash()["link"]["state"], "uncertain")
        self.b.handle_sync({"state": "started"})
        self.b.handle_sync({"state": "complete", "complete": True, "replayed": 0, "forced": True})
        self.assertEqual(dash()["counts"]["message"], 0)          # genuinely cleared
        self.assertEqual(dash()["link"]["state"], "synced")

    def test_old_replay_never_carded(self):
        self.sync()
        old = time.strftime("%Y%m%dT%H%M%S", time.localtime(time.time() - 3600))
        self.sync(pre(31, title="Old", body="yesterday", date=old))
        self.assertEqual(spool(), [])

    def test_known_item_replayed_not_carded_again(self):
        self.sync()
        when = time.strftime("%Y%m%dT%H%M%S", time.localtime(time.time() + 2))
        self.b.handle_show(notif(32, title="A", body="live", date=when))
        self.sync(pre(1032, title="A", body="li", date=when))
        self.assertEqual(len(spool()), 1)

    def test_complete_replay_prunes_items_cleared_while_away(self):
        self.b.handle_show(notif(6, title="A", body="kept", date=FIXED_DATE))
        self.b.handle_show(notif(7, title="B", body="read on phone while away", date=FIXED_DATE))
        self.b.link("disconnected")
        self.sync(pre(1006, title="A", body="ke"))       # new session id, short body
        self.assertEqual(dash()["counts"]["message"], 1)
        # and the matched item is removable by its new-session id
        self.b.handle_dismiss(1006)
        self.assertEqual(dash()["counts"]["message"], 0)

    def test_incomplete_replay_keeps_everything_and_is_uncertain(self):
        self.b.handle_show(notif(8, title="A", body="x", date=FIXED_DATE))
        self.b.handle_show(notif(9, title="B", body="y", date=FIXED_DATE))
        self.sync(pre(1008, title="A", body="x"), complete=False)
        self.assertEqual(dash()["counts"]["message"], 2)
        self.assertEqual(dash()["link"]["state"], "uncertain")

    def test_replay_matches_after_device_path_change(self):
        self.b.handle_show(notif(700, title="A", date=FIXED_DATE))
        d = pre(1700, title="A")
        d["device_handle"] = "/org/bluez/hci0/dev_OTHER"     # rotated address
        self.sync(d)
        self.assertEqual(dash()["counts"]["message"], 1)
        r = [m for m in metrics() if m["event"] == "sync_complete"][-1]
        self.assertEqual(r["pruned"], 0)

    def test_repeat_missed_call_same_caller_gets_card(self):
        mc = dict(app_id="com.apple.mobilephone", name="Phone", title="Bob",
                  body="Missed Call", category=2)
        self.b.handle_show(notif(710, **mc))
        self.b.handle_dismiss(710)                 # iOS replaces the grouped entry
        self.b.handle_show(notif(711, **mc))
        self.assertEqual(len(spool()), 2)
        self.assertEqual(dash()["counts"]["missed_call"], 1)

    def test_identical_text_after_clear_gets_card(self):
        self.b.handle_show(notif(720, title="Ann", body="ok"))
        self.b.handle_dismiss(720)                       # read / cleared on phone
        self.b.handle_show(notif(721, title="Ann", body="ok"))
        self.assertEqual(len(spool()), 2)

    def test_identical_text_while_first_still_present_is_duplicate(self):
        self.b.handle_show(notif(722, title="Ann", body="ok"))
        self.b.handle_show(notif(723, title="Ann", body="ok"))
        self.assertEqual(len(spool()), 1)
        self.assertEqual(dash()["counts"]["message"], 2)  # still both pending

    # ---- V0.2.2 proposal
    def _gap(self):
        self.sync()                                   # establishes last_sync
        self.b.link("disconnected")
        time.sleep(1.1)
        return time.strftime("%Y%m%dT%H%M%S")

    def test_late_card_not_for_hidden_social_app(self):
        when = self._gap()
        self.sync(pre(800, app_id="com.facebook.Facebook", name="Facebook",
                      title="F", body="x", date=when))
        self.assertEqual(spool(), [])
        self.assertEqual(dash()["counts"]["social"], 1)      # still counted

    def test_hidden_social_does_not_consume_late_cap(self):
        when = self._gap()
        social = [pre(810 + i, app_id="com.facebook.Facebook", name="Facebook",
                      title="F%d" % i, body="x", date=when) for i in range(3)]
        self.sync(*social, pre(820, title="Ann", body="real", date=when))
        self.assertEqual([e["app"] for e in spool()], ["Messages"])

    def test_late_social_card_when_other_apps_shown(self):
        cfg(dashboard_show_other_apps=True)
        when = self._gap()
        self.sync(pre(830, app_id="com.facebook.Facebook", name="Facebook",
                      title="F", body="x", date=when))
        self.assertEqual(len(spool()), 1)

    def test_late_social_card_when_counted_as_messages(self):
        cfg(dashboard_social_as_messages=True)
        when = self._gap()
        self.sync(pre(840, app_id="com.burbn.barcelona", name="Threads",
                      title="T", body="x", date=when))
        self.assertEqual(len(spool()), 1)

    def test_live_card_not_for_hidden_app(self):
        self.sync()
        self.b.handle_show(notif(900, app_id="com.facebook.Facebook", name="Facebook",
                                 title="F", body="x", category=4))
        self.b.handle_show(notif(901, app_id="com.example.news", name="News",
                                 title="N", body="x", category=7))
        self.assertEqual(spool(), [])
        self.assertEqual(dash()["counts"]["social"], 1)      # still counted
        self.assertEqual(dash()["counts"]["other"], 1)

    def test_live_card_for_messages_calls_missed(self):
        self.sync()
        self.b.handle_show(notif(910, title="Ann", body="hi"))
        self.b.handle_show(notif(911, app_id="com.apple.mobilephone", name="Phone",
                                 title="Bob", body="Incoming", category=1))
        self.b.handle_show(notif(912, app_id="com.apple.mobilephone", name="Phone",
                                 title="Bob", body="Missed Call", category=2))
        self.assertEqual([e["category"] for e in spool()], ["message", "call", "missed_call"])

    def test_live_hidden_app_card_when_opted_in(self):
        cfg(wall_cards_for_hidden_apps=True)
        self.sync()
        self.b.handle_show(notif(920, app_id="com.facebook.Facebook", name="Facebook",
                                 title="F", body="x", category=4))
        self.assertEqual(len(spool()), 1)

    def test_live_hidden_app_card_when_other_apps_shown(self):
        cfg(dashboard_show_other_apps=True)
        self.sync()
        self.b.handle_show(notif(930, app_id="com.example.news", name="News",
                                 title="N", body="x", category=7))
        self.assertEqual(len(spool()), 1)

    def test_renamed_phone_matches_and_no_duplicate_late_card(self):
        self.sync()
        when = time.strftime("%Y%m%dT%H%M%S", time.localtime(time.time() + 2))
        self.b.handle_show(notif(850, title="Ann", body="live", date=when))   # carded live
        d = pre(1850, title="Ann", body="li", date=when)
        d["device_name"] = "Renamed iPhone"
        self.sync(d)
        self.assertEqual(len(spool()), 1)                     # no second card
        r = [m for m in metrics() if m["event"] == "sync_complete"][-1]
        self.assertEqual(r["pruned"], 0)

    def test_second_device_reported(self):
        self.b.handle_show(notif(860))
        d = notif(861)
        d["device_handle"] = "/org/bluez/hci0/dev_OTHER"
        self.b.handle_show(d)
        self.assertTrue([m for m in metrics() if m["event"] == "multiple_devices"])

    @unittest.expectedFailure
    def test_known_limit_second_phone_sync_keeps_first_phones_items(self):
        # One PendingStore for all phones: a sync from phone B prunes phone
        # A's items. Unsupported in V0.2 (single bonded phone); kept as a
        # documented expected failure until per-device stores exist.
        self.b.handle_show(notif(870, title="A-only", date=FIXED_DATE))
        d = pre(1871, title="B-only")
        d["device_handle"] = "/org/bluez/hci0/dev_OTHER"
        self.sync(d)
        self.assertEqual(dash()["counts"]["message"], 2)

    def test_identical_messages_count_twice(self):
        self.b.handle_show(notif(10, body="ok", date=FIXED_DATE))
        self.b.handle_show(notif(11, body="ok", date=FIXED_DATE))
        self.assertEqual(dash()["counts"]["message"], 2)
        self.b.handle_show(notif(11, body="ok", date=FIXED_DATE))           # iOS Modified re-send
        self.assertEqual(dash()["counts"]["message"], 2)

    def test_replay_matches_duplicates_one_to_one(self):
        self.b.handle_show(notif(12, body="ok", date=FIXED_DATE))
        self.b.handle_show(notif(13, body="ok", date=FIXED_DATE))
        self.sync(pre(1012, body="ok"))                     # one cleared while away
        self.assertEqual(dash()["counts"]["message"], 1)

    def test_missed_call_only_from_ios_category(self):
        phone = dict(app_id="com.apple.mobilephone", name="Phone", title="Bob")
        self.b.handle_show(notif(14, body="Incoming Call", category=1, **phone))
        self.b.handle_dismiss(14)                           # declined / answered
        self.assertEqual(dash()["counts"]["missed_call"], 0)
        self.b.handle_show(notif(15, body="Missed Call", category=2, **phone))
        self.b.handle_show(notif(16, body="Voicemail", category=3, **phone))
        c = dash()["counts"]
        self.assertEqual((c["missed_call"], c["voicemail"], c["message"]), (1, 1, 0))

    def test_active_call_never_pending(self):
        d = notif(17, app_id="com.apple.mobilephone", body="x", category=12)
        self.b.handle_show(d)
        self.assertEqual(sum(dash()["counts"].values()) if os.path.exists(nb.DASH_FILE) else 0, 0)

    def test_other_apps_bucketed_separately(self):
        self.b.handle_show(notif(18, app_id="com.google.Gmail", name="Gmail", category=6))
        self.assertEqual(dash()["counts"]["other"], 1)

    def test_quiet_hours_suppress_card_but_still_pending(self):
        cfg(quiet_hours={"start": "00:00", "end": "23:59"})
        self.assertIsNone(self.b.handle_show(notif(19)))
        self.assertEqual(dash()["counts"]["message"], 1)

    def test_blocked_app_never_pending(self):
        cfg(app_blocklist=["messages"])
        self.b.handle_show(notif(20))
        self.assertFalse(os.path.exists(nb.DASH_FILE) and dash()["counts"]["message"])

    def test_link_states(self):
        self.b.link("disconnected")
        self.assertEqual(dash()["link"]["state"], "disconnected")
        self.b.handle_sync({"state": "started"})
        self.assertEqual(dash()["link"]["state"], "syncing")
        self.b.handle_sync({"state": "complete", "complete": True})
        self.assertEqual(dash()["link"]["state"], "synced")
        self.assertIsNotNone(dash()["link"]["last_sync"])

    def test_store_survives_bridge_restart(self):
        self.b.handle_show(notif(21))
        b2 = nb.Bridge()
        self.assertEqual(b2.store.counts()["message"], 1)
        self.assertEqual(b2.store.link["state"], "unknown")   # not trusted yet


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


class DashboardRenderTests(unittest.TestCase):
    """Headless checks of the persistent dashboard panel."""

    @classmethod
    def setUpClass(cls):
        pygame.init()
        cls.screen = pygame.display.set_mode((1280, 720))

    def setUp(self):
        reset()
        if os.path.exists(nb.DASH_FILE):
            os.unlink(nb.DASH_FILE)
        self.r = nc.NotificationCards()

    def write(self, **kw):
        st = {"v": 1, "enabled": True, "privacy": "count", "show_other": False,
              "recent_minutes": 30, "items": [],
              "link": {"state": "synced", "since": time.time(), "last_sync": time.time()}}
        st.update(kw)
        with open(nb.DASH_FILE, "w") as f:
            json.dump(st, f)
        self.r._dashboard._last_poll = 0
        self.r._dashboard._mtime = None

    def draw(self):
        self.screen.fill((0, 0, 0))
        self.r._last_poll = 0
        self.r.draw(self.screen)
        return self.r._dashboard._surf if self.r._dashboard._state and \
            self.r._dashboard._state.get("enabled") else None

    def test_disabled_draws_nothing(self):
        self.write(enabled=False)
        self.assertIsNone(self.draw())
        self.assertEqual(self.screen.get_at((1100, 300))[:3], (0, 0, 0))

    def test_missing_or_bad_state_is_harmless(self):
        self.assertIsNone(self.draw())
        with open(nb.DASH_FILE, "w") as f:
            f.write("{not json")
        self.assertIsNone(self.draw())

    def test_all_caught_up_needs_high_confidence(self):
        st = nc.DashboardPanel.status_lines
        self.assertTrue(st({"state": "synced", "confidence": "high"}, time.time())[3])
        for c in ("medium", "low", None):
            self.assertFalse(st({"state": "synced", "confidence": c}, time.time())[3], c)

    def _labels(self, surf):
        return surf is not None

    def test_counts_from_bridge_include_undetailed(self):
        self.write(show_other=True, counts={"message": 0, "other": 5, "social": 0},
                   link={"state": "synced", "confidence": "high", "since": time.time(),
                         "last_sync": time.time()})
        p = nc.DashboardPanel(self.r._dashboard._font)
        present = []
        orig = p._kind_blocks
        p._kind_blocks = lambda blocks, kd, *a: (present.append((kd[0], a[-1])), orig(blocks, kd, *a))
        p.build(json.load(open(nb.DASH_FILE)), 720, time.time())
        self.assertEqual(present, [("other", 5)])

    def test_social_and_other_hidden_by_default(self):
        now = time.time()
        self.write(items=[{"kind": "social", "t": now}],
                   counts={"social": 3, "other": 9, "message": 0},
                   link={"state": "synced", "confidence": "high", "since": now, "last_sync": now})
        p = nc.DashboardPanel(self.r._dashboard._font)
        seen = []
        orig = p._kind_blocks
        p._kind_blocks = lambda blocks, kd, *a: (seen.append(kd[0]), orig(blocks, kd, *a))
        p.build(json.load(open(nb.DASH_FILE)), 720, now)
        self.assertEqual(seen, [])

    def test_pending_messages_label_wraps_not_truncated(self):
        p = nc.DashboardPanel(self.r._dashboard._font)
        f = self.r._dashboard._font(60, True)
        fit = lambda t, font, w: t
        one = p._wrap_label("Pending messages", f, 290, (255, 255, 255), fit)
        self.assertGreater(one.get_height(), f.get_linesize() * 1.5)   # two lines
        self.assertLessEqual(one.get_width(), 290)

    def test_all_caught_up_only_when_synced(self):
        for state, trusted in (("synced", True), ("syncing", False), ("reconnecting", False),
                               ("disconnected", False), ("uncertain", False), ("unknown", False)):
            self.assertEqual(nc.DashboardPanel.status_lines({"state": state, "confidence": "high"}, time.time())[3],
                             trusted, state)

    def test_panel_below_clock_and_above_ticker(self):
        now = time.time()
        self.write(items=[{"kind": "missed_call", "t": now}, {"kind": "message", "t": now},
                          {"kind": "voicemail", "t": now}, {"kind": "message", "t": now - 7200}],
                   privacy="names")
        surf = self.draw()
        self.assertIsNotNone(surf)
        top = int(720 * nc.TOP_CLEAR_FRAC)
        self.assertGreaterEqual(top, 145)                       # clock ends ~y=140
        self.assertLessEqual(top + surf.get_height(), int(720 * nc.BOTTOM_CLEAR_FRAC))
        self.assertEqual(self.screen.get_at((1100, 100))[:3], (0, 0, 0))  # clock area untouched

    def test_card_starts_below_clock(self):
        b = nb.Bridge()
        b.seen = nb.Seen(nb.SEEN_FILE)
        b.handle_show(notif(901))
        self.screen.fill((0, 0, 0))
        self.r._last_poll = 0
        self.r.draw(self.screen)
        self.assertIsNotNone(self.r._active)
        self.assertEqual(self.screen.get_at((1100, 100))[:3], (0, 0, 0))
        self.assertNotEqual(self.screen.get_at((1100, 160))[:3], (0, 0, 0))

    def test_relative_times(self):
        now = time.time()
        self.assertEqual(nc._ago(now - 30, now), "just now")
        self.assertEqual(nc._ago(now - 600, now), "10 min ago")


if __name__ == "__main__":
    unittest.main(verbosity=2)
