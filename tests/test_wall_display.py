"""deploy/pi5/wall_display.sh: the wall finds motibeam's desktop X display.

    python3 -m unittest tests.test_wall_display      (Linux: uses GNU stat)

Sockets and lock files live in a temporary directory; nothing on the
machine's own /tmp/.X11-unix is read.
"""
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HELPER = os.path.join(ROOT, "deploy", "pi5", "wall_display.sh")


@unittest.skipUnless(sys.platform.startswith("linux"), "GNU stat needed (run on the Pi)")
class WallDisplay(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.xdir = os.path.join(self.d, "X11-unix")
        os.mkdir(self.xdir)
        self.socks = []

    def tearDown(self):
        for s in self.socks:
            s.close()
        shutil.rmtree(self.d)

    def display(self, n, pid, age=0):
        s = socket.socket(socket.AF_UNIX)
        path = os.path.join(self.xdir, "X%d" % n)
        s.bind(path)
        self.socks.append(s)
        t = time.time() - age
        os.utime(path, (t, t))
        with open(os.path.join(self.d, ".X%d-lock" % n), "w") as f:
            f.write("%10d\n" % pid)

    def run_helper(self, uid=None, *args):
        env = dict(os.environ, MOTIBEAM_X11_DIR=self.xdir, MOTIBEAM_X_LOCKDIR=self.d,
                   MOTIBEAM_X_UID=str(os.getuid() if uid is None else uid))
        r = subprocess.run(["sh", HELPER] + list(args), capture_output=True, text=True, env=env, timeout=90)
        return r.returncode, r.stdout.strip()

    def test_desktop_on_display_1(self):
        self.display(1, os.getpid())
        self.assertEqual(self.run_helper(), (0, ":1"))

    def test_newest_live_display_wins_and_dead_lock_is_ignored(self):
        self.display(0, os.getpid(), age=600)
        self.display(1, os.getpid(), age=10)
        self.display(2, 2 ** 22 + 12345)        # no such process
        self.assertEqual(self.run_helper(), (0, ":1"))

    def test_other_users_display_is_ignored(self):
        self.display(0, os.getpid())
        rc, out = self.run_helper(uid=os.getuid() + 1)
        self.assertEqual((rc, out), (1, ""))

    def test_wait_returns_when_display_exists(self):
        self.display(0, os.getpid())
        self.assertEqual(self.run_helper(None, "--wait"), (0, ""))


if __name__ == "__main__":
    unittest.main()
