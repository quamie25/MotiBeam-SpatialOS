"""Audible notifications must stay independent of microphone input.

Static and import checks: no audible module imports a capture or speech-
recognition library, and no backend command line names a recording tool.
"""
import ast
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG = os.path.join(ROOT, "audible")
CAPTURE_MODULES = {"sounddevice", "pyaudio", "vosk", "speech_recognition", "whisper",
                   "voice_pipeline", "voice_input", "alsaaudio"}
CAPTURE_TOOLS = {"arecord", "rec", "pw-record", "pw-cat", "parecord", "ffmpeg", "sox"}


class AudibleHasNoMicrophone(unittest.TestCase):
    def test_no_capture_imports(self):
        for name in sorted(os.listdir(PKG)):
            if not name.endswith(".py"):
                continue
            tree = ast.parse(open(os.path.join(PKG, name)).read())
            for node in ast.walk(tree):
                mods = []
                if isinstance(node, ast.Import):
                    mods = [a.name.split(".")[0] for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                    mods = [node.module.split(".")[0]]
                self.assertFalse(set(mods) & CAPTURE_MODULES, "%s:%d" % (name, getattr(node, "lineno", 0)))

    def test_no_recording_tool_in_any_command(self):
        for name in sorted(os.listdir(PKG)):
            if not name.endswith(".py"):
                continue
            tree = ast.parse(open(os.path.join(PKG, name)).read())
            for node in ast.walk(tree):
                if isinstance(node, ast.List) and node.elts and isinstance(node.elts[0], ast.Constant):
                    self.assertNotIn(node.elts[0].value, CAPTURE_TOOLS, "%s:%d" % (name, node.lineno))

    def test_runtime_imports_load_no_capture_module(self):
        code = ("import sys; sys.path.insert(0, %r); "
                "import audible.policy, audible.player, audible.backends, audible.tones, audible.phrases; "
                "print(sorted(m for m in sys.modules if m.split('.')[0] in %r))" % (ROOT, CAPTURE_MODULES))
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        self.assertEqual(out.stdout.strip(), "[]", out.stderr)


if __name__ == "__main__":
    unittest.main()
