"""
SIMULATED test of the MotiBeam DataSource-reassembly patch to ancs4linux.

    /opt/ancs4linux/venv/bin/python tests/test_ancs_reassembly.py

Builds iPhone-shaped ANCS DataSource replies, splits them at ATT-MTU sized
boundaries (as a real iPhone does for long messages) and checks the patched
DeviceCommunicator emits exactly one, complete notification per reply.
"""
import struct
import unittest

from ancs4linux.observer.device_comm import DeviceCommunicator


class V:
    def __init__(self, b):
        self.b = b

    def unpack(self):
        return list(self.b)


class Sig:
    def connect(self, *_):
        pass

    def disconnect(self, *_):
        pass


class Char:
    def __init__(self):
        self.PropertiesChanged = Sig()
        self.written = []

    def WriteValue(self, v, _opts, callback=None):
        self.written.append(bytes(v))
        if callback is not None:
            callback(lambda: None)   # async write acknowledged


class Server:
    def __init__(self):
        self.shown, self.dismissed, self.sync = [], [], []

    def emit_show_notification(self, d):
        self.shown.append(d)

    def emit_dismiss_notification(self, i):
        self.dismissed.append(i)

    def emit_sync_state(self, d):
        self.sync.append(d)


class Dev:
    def __init__(self):
        self.server = Server()
        self.name = "iPhone"
        self.path = "/org/bluez/hci0/dev_X"
        self.notification_source = Char()
        self.data_source = Char()
        self.control_point = Char()
        self.communicator = None


def attr(aid, s):
    b = s.encode()
    return struct.pack("<BH", aid, len(b)) + b


def notif_reply(uid, app, title, msg, date="20261207T171800"):
    return (b"\x00" + struct.pack("<I", uid) + attr(0, app) + attr(1, title)
            + attr(3, msg) + attr(5, date))


def app_reply(app, name):
    return b"\x01" + app.encode() + b"\x00" + attr(0, name)


def ns_event(uid, event=0, flags=0, cat=4):
    return struct.pack("<BBBBI", event, flags, cat, 1, uid)


IFACE = "org.bluez.GattCharacteristic1"


class ReassemblyTests(unittest.TestCase):
    def setUp(self):
        self.dev = Dev()
        self.c = DeviceCommunicator(self.dev)
        self.c.known_app_names["com.apple.MobileSMS"] = "Messages"

    def feed_ns(self, raw):
        self.c.on_ns_change(IFACE, {"Value": V(raw)}, [])

    def feed_ds(self, raw, mtu=None):
        chunks = [raw] if mtu is None else [raw[i:i + mtu] for i in range(0, len(raw), mtu)]
        for ch in chunks:
            self.c.on_ds_change(IFACE, {"Value": V(ch)}, [])

    def test_short_single_packet(self):
        self.feed_ns(ns_event(7))
        self.feed_ds(notif_reply(7, "com.apple.MobileSMS", "Alice", "hi"))
        self.assertEqual(len(self.dev.server.shown), 1)
        self.assertEqual(self.dev.server.shown[0].body, "hi")

    def test_long_message_fragmented(self):
        body = "This is a long text message from family. " * 12  # ~500 bytes
        self.feed_ns(ns_event(8))
        self.feed_ds(notif_reply(8, "com.apple.MobileSMS", "Alice", body), mtu=182)
        self.assertEqual(len(self.dev.server.shown), 1)
        self.assertEqual(self.dev.server.shown[0].body, body)

    def test_two_replies_back_to_back_in_one_stream(self):
        self.feed_ns(ns_event(9))
        self.feed_ns(ns_event(10))
        stream = (notif_reply(9, "com.apple.MobileSMS", "A", "x" * 300)
                  + notif_reply(10, "com.apple.MobileSMS", "B", "y" * 50))
        self.feed_ds(stream, mtu=100)
        self.assertEqual([n.title for n in self.dev.server.shown], ["A", "B"])

    def test_app_name_lookup_fragmented(self):
        self.feed_ns(ns_event(11))
        self.feed_ds(notif_reply(11, "com.example.newapp", "T", "M"))
        self.assertEqual(len(self.dev.server.shown), 0)  # waiting on app name
        self.feed_ds(app_reply("com.example.newapp", "New App"), mtu=7)
        self.assertEqual(self.dev.server.shown[0].app_name, "New App")

    def test_metadata_carried(self):
        self.feed_ns(ns_event(15, cat=1))
        self.feed_ds(notif_reply(15, "com.apple.MobileSMS", "Caller", "Incoming Call",
                                 date="20261207T120000"), mtu=20)
        n = self.dev.server.shown[-1]
        self.assertEqual((n.category, n.date, n.body), (1, "20261207T120000", "Incoming Call"))
        self.assertGreater(n.ns_received, 0)
        self.assertIn('"category": 1', n.json())

    def test_requests_date_attribute(self):
        self.feed_ns(ns_event(16))
        self.assertEqual(self.dev.control_point.written[-1][-1], 5)

    def test_preexisting_is_forwarded_and_flagged(self):
        # MotiBeam: the reconnect replay is needed to resync pending state.
        self.feed_ns(ns_event(12, flags=0x04, cat=2))
        self.feed_ds(notif_reply(12, "com.apple.MobileSMS", "Old", "still there"))
        n = self.dev.server.shown[-1]
        self.assertTrue(n.preexisting)
        self.assertEqual(n.category, 2)
        self.assertIn('"preexisting": true', n.json())

    def test_fresh_is_not_flagged_preexisting(self):
        self.feed_ns(ns_event(18))
        self.feed_ds(notif_reply(18, "com.apple.MobileSMS", "New", "x"))
        self.assertFalse(self.dev.server.shown[-1].preexisting)

    def _settle(self):
        self.dev.communicator = self.c
        self.c.sync_last -= 10  # pretend the quiet period has passed
        return self.c._sync_tick()

    def test_sync_complete_after_details(self):
        self.feed_ns(ns_event(30, flags=0x04))
        self.feed_ns(ns_event(31, flags=0x04))
        self.feed_ds(notif_reply(30, "com.apple.MobileSMS", "A", "a"))
        self.assertTrue(self._settle())  # 31 still waiting: keep ticking
        self.assertEqual(self.dev.server.sync, [])
        self.feed_ds(notif_reply(31, "com.apple.MobileSMS", "B", "b"))
        self.assertFalse(self._settle())
        st = self.dev.server.sync[-1]
        self.assertEqual((st["state"], st["complete"], st["replayed"]), ("complete", True, 2))
        self.assertEqual(sorted(st["ids"]), sorted(n.id for n in self.dev.server.shown))

    def test_sync_timeout_reports_incomplete(self):
        self.feed_ns(ns_event(32, flags=0x04))
        self.c.sync_t0 -= 100
        self.assertFalse(self._settle())
        st = self.dev.server.sync[-1]
        self.assertEqual((st["complete"], st["missing_details"]), (False, 1))

    def test_sync_with_empty_replay(self):
        self.assertFalse(self._settle())
        st = self.dev.server.sync[-1]
        self.assertEqual((st["complete"], st["replayed"]), (True, 0))

    def test_removed_during_replay_not_counted(self):
        self.feed_ns(ns_event(33, flags=0x04))
        self.feed_ns(ns_event(33, event=2))
        self.assertFalse(self._settle())
        self.assertEqual(self.dev.server.sync[-1]["replayed"], 0)

    def test_removed_emits_dismiss(self):
        self.feed_ns(ns_event(13))
        self.feed_ds(notif_reply(13, "com.apple.MobileSMS", "A", "b"))
        self.feed_ns(ns_event(13, event=2))
        self.assertEqual(len(self.dev.server.dismissed), 1)
        # MotiBeam fix: removal id must match the id ShowNotification used
        self.assertEqual(self.dev.server.dismissed[0], self.dev.server.shown[-1].id)

    def test_preexisting_added_is_not_a_removal(self):
        self.feed_ns(ns_event(17, flags=0x04))
        self.assertEqual(self.dev.server.dismissed, [])

    def test_one_request_in_flight_fresh_first(self):
        # MotiBeam: never flood the Control Point (seen live: burst -> ATT 0x0E, link drop)
        for uid in (40, 41, 42):
            self.feed_ns(ns_event(uid, flags=0x04))
        self.assertEqual(len(self.dev.control_point.written), 1)
        self.feed_ns(ns_event(43))                     # fresh arrives mid-replay
        self.feed_ds(notif_reply(40, "com.apple.MobileSMS", "A", "a"))
        nxt = self.dev.control_point.written[-1]
        self.assertEqual(struct.unpack("<I", nxt[1:5])[0], 43)   # fresh jumped the queue

    def test_replay_request_is_short(self):
        self.feed_ns(ns_event(44, flags=0x04))
        w = self.dev.control_point.written[-1]
        title_max, msg_max = struct.unpack("<H", w[7:9])[0], struct.unpack("<H", w[10:12])[0]
        self.assertEqual((title_max, msg_max), (64, 8))

    def test_timeout_retries_then_gives_up(self):
        self.dev.communicator = self.c
        self.feed_ns(ns_event(45, flags=0x04))
        for _ in range(2):
            kind, key, msg, t, att = self.c.in_flight
            self.c.in_flight = (kind, key, msg, t - 10, att)
            self.c._req_watchdog()
            if self.c.in_flight is None:
                self.c._pump()
        self.assertIsNone(self.c.in_flight)
        self.assertEqual(self.c.req_stats["failed"], 1)
        self.c.sync_last -= 10
        self.c.sync_t0 -= 1000
        self.c._sync_tick()
        self.assertFalse(self.dev.server.sync[-1]["complete"])

    def test_garbage_resyncs(self):
        self.feed_ds(b"\x09\x01\x02")
        self.feed_ns(ns_event(14))
        self.feed_ds(notif_reply(14, "com.apple.MobileSMS", "OK", "after garbage"))
        self.assertEqual(self.dev.server.shown[-1].body, "after garbage")


    # ---- V0.2.1 hardening
    def test_replay_other_category_not_fetched(self):
        self.dev.communicator = self.c
        before = len(self.dev.control_point.written)
        for uid, cat in ((60, 6), (61, 7), (62, 0), (63, 4), (64, 2)):
            self.feed_ns(ns_event(uid, flags=0x04, cat=cat))
        # only social (63) and missed call (64) need details
        self.assertEqual(len(self.dev.control_point.written) - before, 1)  # one in flight
        self.feed_ds(notif_reply(63, "net.whatsapp.WhatsApp", "A", "a"))
        self.feed_ds(notif_reply(64, "com.apple.mobilephone", "B", "b"))
        self.assertEqual(len(self.dev.control_point.written) - before, 2)
        self.assertFalse(self._settle())
        st = self.dev.server.sync[-1]
        self.assertEqual((st["replayed"], st["detailed"], st["complete"]), (5, 2, True))
        und = {k: len(v) for k, v in st["undetailed"].items()}
        self.assertEqual(und, {"6": 1, "7": 1, "0": 1})
        self.assertEqual(st["requests"]["sent"], 2)

    def test_replay_items_skip_app_name_lookup(self):
        self.dev.communicator = self.c
        self.feed_ns(ns_event(65, flags=0x04, cat=4))
        self.feed_ds(notif_reply(65, "com.example.unknown", "T", "m"))
        self.assertEqual(self.dev.server.shown[-1].app_id, "com.example.unknown")
        self.assertEqual(len(self.dev.control_point.written), 1)  # no app request

    def test_fresh_other_category_still_fetched(self):
        self.dev.communicator = self.c
        self.feed_ns(ns_event(66, cat=6))
        self.assertEqual(len(self.dev.control_point.written), 1)

    def test_undetailed_removed_during_replay(self):
        self.feed_ns(ns_event(67, flags=0x04, cat=6))
        self.feed_ns(ns_event(67, event=2, cat=6))
        self.assertFalse(self._settle())
        self.assertEqual(self.dev.server.sync[-1]["undetailed"], {})

    def test_live_jumps_ahead_of_replay(self):
        self.dev.communicator = self.c
        for uid in (70, 71, 72):
            self.feed_ns(ns_event(uid, flags=0x04, cat=4))
        self.feed_ns(ns_event(80, cat=4))  # live arrives mid-replay
        self.feed_ds(notif_reply(70, "com.apple.MobileSMS", "A", "a"))
        w = self.dev.control_point.written[-1]
        self.assertEqual(struct.unpack("<I", w[1:5])[0], 80)

    def test_cancel_stops_requests_and_reports_aborted(self):
        self.dev.communicator = self.c
        for uid in (90, 91, 92):
            self.feed_ns(ns_event(uid, flags=0x04, cat=4))
        n = len(self.dev.control_point.written)
        self.c.cancel()
        self.assertIsNone(self.c.in_flight)
        self.feed_ds(notif_reply(90, "com.apple.MobileSMS", "A", "a"))
        self.c._pump()
        self.assertEqual(len(self.dev.control_point.written), n)
        st = self.dev.server.sync[-1]
        self.assertEqual((st["state"], st["dropped_requests"]), ("aborted", 3))
        self.assertFalse(self.c._req_watchdog())
        self.assertFalse(self.c._sync_tick())

    def test_failed_write_after_cancel_is_silent(self):
        self.dev.communicator = self.c
        self.c.cancel()
        self.c._written(lambda: (_ for _ in ()).throw(RuntimeError("Not connected")), 1)
        self.assertEqual(self.c.req_stats["retried"], 0)

    def test_device_unsubscribe_cancels(self):
        from ancs4linux.observer.device import MobileDevice
        d = MobileDevice.__new__(MobileDevice)
        d.notification_source = d.data_source = None
        d.communicator = self.c
        MobileDevice.unsubscribe(d)
        self.assertTrue(self.c.cancelled)
        self.assertIsNone(d.communicator)


    def test_second_replay_burst_not_refetched(self):
        self.dev.communicator = self.c
        self.feed_ns(ns_event(95, flags=0x04, cat=4))
        self.feed_ns(ns_event(96, flags=0x04, cat=6))
        self.feed_ds(notif_reply(95, "com.apple.MobileSMS", "A", "a"))
        self.feed_ns(ns_event(95, flags=0x04, cat=4))   # second burst
        self.feed_ns(ns_event(96, flags=0x04, cat=6))
        self.assertEqual(len(self.dev.control_point.written), 1)
        self.assertFalse(self._settle())
        st = self.dev.server.sync[-1]
        self.assertEqual((st["replayed"], st["replay_duplicates"]), (2, 2))


    def test_removed_before_fetch_not_retried(self):
        self.dev.communicator = self.c
        self.feed_ns(ns_event(97, cat=1))              # call: request in flight
        self.feed_ns(ns_event(97, event=2, cat=1))     # stopped ringing
        self.c._written(lambda: (_ for _ in ()).throw(RuntimeError("ATT 0xa2")), 97)
        self.assertEqual(self.c.req_stats["retried"], 0)
        self.assertIsNone(self.c.in_flight)

    def test_removed_dropped_from_fresh_queue(self):
        self.dev.communicator = self.c
        self.feed_ns(ns_event(98, cat=4))
        self.feed_ns(ns_event(99, cat=4))              # queued behind 98
        self.feed_ns(ns_event(99, event=2, cat=4))
        self.assertEqual([r[1] for r in self.c.fresh_q], [])

    def test_single_subscribe_attempt(self):
        from ancs4linux.observer import device as devmod
        started = []

        class FakeRestarter:
            def __init__(self, *a):
                started.append(a)

            def try_running_bg(self):
                pass

        orig = devmod.TaskRestarter
        devmod.TaskRestarter = FakeRestarter
        try:
            d = devmod.MobileDevice.__new__(devmod.MobileDevice)
            d.path = "/x"; d.paired = d.connected = d.services_resolved = True
            d.name = "iPhone"; d.communicator = None
            d.notification_source = d.control_point = d.data_source = object()
            d.try_subscribe(); d.try_subscribe(); d.try_subscribe()
            self.assertEqual(len(started), 1)
            started[0][3]()                               # success callback
            self.assertFalse(d.subscribe_pending)
        finally:
            devmod.TaskRestarter = orig


if __name__ == "__main__":
    unittest.main(verbosity=2)
