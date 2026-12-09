"""deploy/pi5/bt_not_pairable.sh against a fake bluetoothctl.

    python3 -m unittest tests.test_bt_not_pairable

The fake controller starts unpowered and "Pairable: no", powers on after a few
reads and then turns pairable (what BlueZ did on the Pi 5 bench). The helper
must not stop at the early "no"; it must switch pairing off after power-on.
"""
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HELPER = os.path.join(ROOT, "deploy", "pi5", "bt_not_pairable.sh")

FAKE = r"""#!/bin/sh
st="$STATE"; n=$(cat "$st/reads" 2>/dev/null || echo 0)
case "$1" in
  show)
    n=$((n + 1)); echo "$n" > "$st/reads"
    if [ "$n" -le "$POWER_AFTER" ]; then echo "	Powered: no"; echo "	Pairable: no"; exit 0; fi
    echo "	Powered: yes"
    if [ -e "$st/off" ] && [ "$STICKY_ON" != 1 ]; then echo "	Pairable: no"; else echo "	Pairable: yes"; fi ;;
  pairable) [ "$2" = off ] && touch "$st/off"; echo "$2" >> "$st/calls" ;;
esac
"""


class BtNotPairable(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.bin = os.path.join(self.d, "bin")
        os.mkdir(self.bin)
        p = os.path.join(self.bin, "bluetoothctl")
        with open(p, "w") as f:
            f.write(FAKE)
        os.chmod(p, 0o755)

    def tearDown(self):
        shutil.rmtree(self.d)

    def run_helper(self, power_after, sticky_on=0):
        env = dict(os.environ, PATH=self.bin + os.pathsep + os.environ["PATH"], STATE=self.d,
                   POWER_AFTER=str(power_after), STICKY_ON=str(sticky_on), MOTIBEAM_BT_POLL="0")
        r = subprocess.run(["sh", HELPER], capture_output=True, text=True, env=env, timeout=30)
        calls = open(os.path.join(self.d, "calls")).read().split() if os.path.exists(os.path.join(self.d, "calls")) else []
        return r.returncode, calls

    def test_early_not_pairable_before_power_on_is_not_trusted(self):
        rc, calls = self.run_helper(power_after=5)
        self.assertEqual(rc, 0)
        self.assertIn("off", calls)          # switched off after power-on, not skipped

    def test_already_powered_and_pairable(self):
        rc, calls = self.run_helper(power_after=0)
        self.assertEqual((rc, calls), (0, ["off"]))

    def test_gives_up_if_it_never_sticks(self):
        rc, _ = self.run_helper(power_after=0, sticky_on=1)
        self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()
