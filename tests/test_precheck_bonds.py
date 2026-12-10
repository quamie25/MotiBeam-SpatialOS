"""deploy/pi5/precheck.sh: the Bluetooth bond check fails closed.

    python3 -m unittest tests.test_precheck_bonds

Runs the real precheck with a fake `sudo` first on PATH and a temporary
Bluetooth state directory (PRECHECK_BT_DIR). Other precheck lines may print
CHECK on a non-Pi machine; only the bond line and the final status matter.
"""
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRECHECK = os.path.join(ROOT, "deploy", "pi5", "precheck.sh")

# FAKE_SUDO_OK=1: credentials cached, commands run. Otherwise sudo -n fails
# ("a password is required") and sudo -v fails (no terminal).
FAKE_SUDO = """#!/bin/sh
[ "$1" = -v ] && exit 1
[ "$1" = -n ] && shift
[ "$FAKE_SUDO_OK" = 1 ] || { echo "sudo: a password is required" >&2; exit 1; }
exec "$@"
"""


@unittest.skipIf(os.geteuid() == 0, "run as a normal user (root skips sudo)")
class PrecheckBonds(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.bin = os.path.join(self.d, "bin")
        os.mkdir(self.bin)
        p = os.path.join(self.bin, "sudo")
        with open(p, "w") as f:
            f.write(FAKE_SUDO)
        os.chmod(p, 0o755)
        self.bt = os.path.join(self.d, "bluetooth")
        os.makedirs(os.path.join(self.bt, "AA"))

    def tearDown(self):
        shutil.rmtree(self.d)

    def run_precheck(self, sudo_ok):
        env = dict(os.environ, PATH=self.bin + os.pathsep + os.environ["PATH"],
                   PRECHECK_BT_DIR=self.bt, FAKE_SUDO_OK="1" if sudo_ok else "0", HOME=self.d)
        r = subprocess.run(["bash", PRECHECK], stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, env=env, timeout=60)
        bond = [l for l in r.stdout.splitlines() if "Bluetooth bond" in l]
        return r.returncode, bond, r.stdout

    def test_sudo_unavailable_is_unable_to_verify_not_ok(self):
        os.makedirs(os.path.join(self.bt, "AA", "11:22:33:44:55:66"))     # a bond it cannot see
        rc, bond, out = self.run_precheck(sudo_ok=False)
        self.assertEqual(rc, 2)
        self.assertEqual(len(bond), 1)
        self.assertTrue(bond[0].startswith("UNABLE TO VERIFY"), bond[0])
        self.assertNotIn("OK     no Bluetooth bonds", out)
        self.assertIn("PRECHECK INCOMPLETE", out)

    def test_bond_found_when_sudo_works(self):
        os.makedirs(os.path.join(self.bt, "AA", "11:22:33:44:55:66"))
        rc, bond, out = self.run_precheck(sudo_ok=True)
        self.assertNotEqual(rc, 2)
        self.assertEqual(bond, ["CHECK  1 Bluetooth bond(s) - not a fresh card"])
        self.assertNotIn("11:22:33", out)                                  # no address printed

    def test_no_bonds_when_sudo_works(self):
        rc, bond, out = self.run_precheck(sudo_ok=True)
        self.assertNotEqual(rc, 2)
        self.assertEqual(bond, ["OK     no Bluetooth bonds (checked as root)"])
        self.assertIn("PRECHECK COMPLETE", out)


if __name__ == "__main__":
    unittest.main()
