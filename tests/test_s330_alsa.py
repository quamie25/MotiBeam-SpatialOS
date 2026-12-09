"""S330 output through ALSA by name, the capture lock checks and the RTC
pre/post-reboot checks (tools/pilot_verify.py, audible/backends.py).

    python3 -m unittest tests.test_s330_alsa

No system command is run and no device is opened: sh(), record_attempt() and
the backend's process runner are replaced; files live in a temporary directory.
"""
import array
import glob
import os
import shutil
import sys
import tempfile
import unittest
import wave

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, ROOT)
import pilot_verify as pv  # noqa: E402
from audible import backends  # noqa: E402

_GLOB = glob.glob


class Clock(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        pv.results.clear()
        pv.sh = lambda cmd, user=False, timeout=20: ("yes\n", 0)
        self.rtc = os.path.join(self.d, "rtc0")
        os.makedirs(self.rtc)
        pv.CONFIG_TXT = os.path.join(self.d, "config.txt")

    def tearDown(self):
        shutil.rmtree(self.d)

    def run_clock(self, uv, cfg, post):
        with open(pv.CONFIG_TXT, "w") as f:
            f.write("[all]\n" + ("dtparam=rtc_bbat_vchg=3000000\n" if cfg else ""))
        real_open = open

        def fake_open(p, *a, **k):
            if p.startswith("/sys/class/rtc/rtc0/"):
                name = p.rsplit("/", 1)[1]
                val = {"charging_voltage": str(uv), "since_epoch": str(int(__import__("time").time()))}[name]
                path = os.path.join(self.rtc, name)
                with real_open(path, "w") as f:
                    f.write(val)
                return real_open(path)
            return real_open(p, *a, **k)
        pv.open = fake_open
        orig_isdir = pv.os.path.isdir
        pv.os.path.isdir = lambda p: True if p == "/sys/class/rtc/rtc0" else orig_isdir(p)
        try:
            pv.check_clock(True, post)
        finally:
            del pv.open
            pv.os.path.isdir = orig_isdir
        return {r["check"]: r["level"] for r in pv.results}

    def test_before_reboot_configured_is_pending_not_fail(self):
        r = self.run_clock(0, True, False)
        self.assertEqual(r["RTC battery charging configured"], "PASS")
        self.assertEqual(r["RTC battery charging enabled (live)"], "PEND")

    def test_after_reboot_zero_voltage_fails(self):
        r = self.run_clock(0, True, True)
        self.assertEqual(r["RTC battery charging enabled (live)"], "FAIL")

    def test_after_reboot_charging_passes(self):
        r = self.run_clock(3000000, True, True)
        self.assertEqual(r["RTC battery charging enabled (live)"], "PASS")

    def test_missing_config_line_fails_before_reboot(self):
        r = self.run_clock(0, False, False)
        self.assertEqual(r["RTC battery charging configured"], "FAIL")
        self.assertEqual(r["RTC battery charging enabled (live)"], "FAIL")


class Capture(unittest.TestCase):
    """check_audio on a synthetic card: the record attempt runs only after
    root-only permissions AND a refused open(), and must read zero bytes."""

    def setUp(self):
        pv.results.clear()
        self.calls = []
        pv.s330_card = lambda: 2
        self.node = "/dev/snd/pcmC2D0c"
        pv.glob.glob = self._glob

    def tearDown(self):
        pv.glob.glob = _GLOB

    def _glob(self, pat):
        if pat.endswith("D*p"):
            return ["/dev/snd/pcmC2D0p"]
        if pat.endswith("D*c"):
            return [self.node]
        return []

    def run_audio(self, mode, uid, acl, open_result, record):
        st = type("S", (), {"st_uid": uid, "st_gid": uid, "st_mode": 0o20000 | mode})
        orig_stat = pv.os.stat
        pv.os.stat = lambda p: st if p == self.node else orig_stat(p)

        def fake_sh(cmd, user=False, timeout=20):
            self.calls.append(cmd)
            if cmd.startswith("aplay -L"):
                return "hw:CARD=S330,DEV=0\nsysdefault:CARD=S330\n", 0
            if cmd.startswith("wpctl status"):
                return "Audio\n Sinks:\n  38. Built-in Audio Digital Stereo (HDMI)\n Sources:\n", 0
            if cmd.startswith("getfacl"):
                return acl, 0
            if "os.open" in cmd:
                return open_result + "\n", 0
            return "", 0
        pv.sh = fake_sh
        pv.record_attempt = lambda: (self.calls.append("arecord") or record)
        try:
            pv.check_audio(False)
        finally:
            pv.os.stat = orig_stat
        return {r["check"]: r["level"] for r in pv.results}

    def test_locked_node_passes_and_reads_zero(self):
        r = self.run_audio(0, 0, "user::---\ngroup::---\nother::---\n", "EACCES",
                           (0, "arecord: main:850: audio open error: Permission denied"))
        self.assertEqual(r["S330 output by ALSA name"], "PASS")
        self.assertEqual(r["S330 absent from PipeWire (no sink, no source)"], "PASS")
        self.assertEqual(r["S330 capture node root-only, no user ACL"], "PASS")
        self.assertEqual(r["unprivileged app cannot open S330 capture"], "PASS")
        self.assertEqual(r["unprivileged record attempt reads zero samples"], "PASS")

    def test_desktop_acl_fails_and_never_records(self):
        r = self.run_audio(0, 0, "user::---\nuser:motibeam:rw-\nmask::---\n", "EACCES", (0, "x"))
        self.assertEqual(r["S330 capture node root-only, no user ACL"], "FAIL")
        self.assertNotIn("arecord", self.calls)
        self.assertFalse(any("os.open" in c for c in self.calls))

    def test_open_allowed_fails_and_never_records(self):
        r = self.run_audio(0, 0, "user::---\n", "OPENED", (0, "x"))
        self.assertEqual(r["unprivileged app cannot open S330 capture"], "FAIL")
        self.assertNotIn("arecord", self.calls)

    def test_samples_read_fails(self):
        r = self.run_audio(0, 0, "user::---\n", "EACCES", (96000, ""))
        self.assertEqual(r["unprivileged record attempt reads zero samples"], "FAIL")

    def test_s330_in_pipewire_fails(self):
        st = type("S", (), {"st_uid": 0, "st_gid": 0, "st_mode": 0o20000})
        orig_stat = pv.os.stat
        pv.os.stat = lambda p: st if p == self.node else orig_stat(p)
        pv.sh = lambda cmd, user=False, timeout=20: (
            ("Audio\n Sinks:\n  50. Anker PowerConf S330 Analog Stereo\n", 0) if cmd.startswith("wpctl") else
            ("sysdefault:CARD=S330\n", 0) if cmd.startswith("aplay") else ("EACCES\n", 0))
        pv.record_attempt = lambda: (0, "Permission denied")
        try:
            pv.check_audio(False)
        finally:
            pv.os.stat = orig_stat
        r = {x["check"]: x["level"] for x in pv.results}
        self.assertEqual(r["S330 absent from PipeWire (no sink, no source)"], "FAIL")


class Backend(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d)

    def test_plays_through_alsa_by_name_with_scaled_samples(self):
        src = os.path.join(self.d, "t.wav")
        with wave.open(src, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(22050)
            w.writeframes(array.array("h", [10000, -10000, 2000]).tobytes())
        os.environ.pop("MOTIBEAM_AUDIO_DEVICE", None)
        b = backends.PiBackend(engine="espeak-ng")
        seen = []
        b._run = lambda argv: (seen.append(argv) or True)
        self.assertTrue(b._play(src, 0.5))
        argv = seen[0]
        self.assertEqual(argv[:4], ["aplay", "-q", "-D", "sysdefault:CARD=S330"])
        self.assertNotIn("pw-play", " ".join(argv))
        with wave.open(argv[4], "rb") as r:
            a = array.array("h"); a.frombytes(r.readframes(3))
        self.assertEqual(list(a), [5000, -5000, 1000])

    def test_device_from_environment(self):
        os.environ["MOTIBEAM_AUDIO_DEVICE"] = "plughw:CARD=S330,DEV=0"
        try:
            self.assertEqual(backends.PiBackend(engine="espeak-ng").device, "plughw:CARD=S330,DEV=0")
        finally:
            del os.environ["MOTIBEAM_AUDIO_DEVICE"]

if __name__ == "__main__":
    unittest.main()
