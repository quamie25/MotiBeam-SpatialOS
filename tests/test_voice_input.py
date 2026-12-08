"""Regression tests: the microphone must never open unless voice input is
explicitly enabled, and spoken words must never be logged.

    python3 -m unittest tests.test_voice_input -v      (no pygame, vosk or mic needed)

Fake vosk / sounddevice modules record every attempt to open a capture
stream, so these tests never touch real audio hardware.
"""
import ast
import contextlib
import io
import json
import os
import queue
import sys
import tempfile
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import voice_input  # noqa: E402

SECRET = "zebrapassword"          # a word that must never appear in any log


class FakeAudio:
    """Installs fake vosk + sounddevice; records capture opens."""

    def __init__(self, transcript="call dad " + SECRET):
        self.opens = 0
        self.transcript = transcript
        self.pipeline = None

    def __enter__(self):
        fa = self
        self.saved = {k: sys.modules.get(k) for k in ("vosk", "sounddevice", "voice_pipeline")}

        class Model:
            def __init__(self, path):
                pass

        class Rec:
            def __init__(self, model, rate):
                pass

            def AcceptWaveform(self, data):
                return True

            def Result(self):
                return json.dumps({"text": fa.transcript})

        class Stream:
            def __init__(self, **kw):
                fa.opens += 1

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self, n):
                if fa.pipeline is not None:
                    fa.pipeline._stop.set()     # one block, then stop
                return b"\0\0" * n, False

        sys.modules["vosk"] = types.SimpleNamespace(Model=Model, KaldiRecognizer=Rec)
        sys.modules["sounddevice"] = types.SimpleNamespace(RawInputStream=Stream)
        sys.modules.pop("voice_pipeline", None)
        return self

    def __exit__(self, *a):
        for k, v in self.saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v


def cfg_file(d, data):
    p = os.path.join(d, "notification_beam.json")
    with open(p, "w") as f:
        f.write(data if isinstance(data, str) else json.dumps(data))
    return p


class SwitchTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def check(self, data, expect, env=None):
        p = cfg_file(self.d, data)
        self.assertEqual(voice_input.voice_input_enabled(p, env or {})[0], expect, data)

    def test_absent_setting_is_off(self):
        self.check({"enabled": True, "privacy_mode": "full"}, False)

    def test_false_is_off(self):
        self.check({"voice_input_enabled": False}, False)

    def test_only_json_true_turns_on(self):
        for v in ("true", "yes", 1, "1", None, [], {}):
            self.check({"voice_input_enabled": v}, False)
        self.check({"voice_input_enabled": True}, True)

    def test_missing_or_corrupt_config_is_off(self):
        self.assertFalse(voice_input.voice_input_enabled(os.path.join(self.d, "nope.json"), {})[0])
        self.check("{not json", False)
        self.check("[]", False)

    def test_env_can_only_switch_off(self):
        self.check({"voice_input_enabled": True}, False, env={voice_input.ENV_VAR: "false"})
        self.check({"voice_input_enabled": True}, False, env={voice_input.ENV_VAR: ""})
        self.check({"voice_input_enabled": False}, False, env={voice_input.ENV_VAR: "true"})
        self.check({}, False, env={voice_input.ENV_VAR: "true"})


class NoMicrophoneWhenDisabled(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def test_importing_switch_loads_no_audio_module(self):
        code = ("import sys; sys.path.insert(0, %r); import voice_input; "
                "bad=[m for m in ('vosk','sounddevice','pyaudio','voice_pipeline') if m in sys.modules]; "
                "print(bad)" % ROOT)
        import subprocess
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True).stdout.strip()
        self.assertEqual(out, "[]")

    def test_start_voice_disabled_opens_nothing(self):
        for data in ({}, {"voice_input_enabled": False}):
            p = cfg_file(self.d, data)
            with FakeAudio() as fa:
                vp = voice_input.start_voice(queue.Queue(), p, {}, log=lambda *a: None)
                self.assertIsNone(vp)
                self.assertEqual(fa.opens, 0)
                self.assertNotIn("voice_pipeline", sys.modules)

    def test_pipeline_start_refuses_when_disabled(self):
        # Even if something imports the pipeline directly, start() must not open the mic.
        p = cfg_file(self.d, {"voice_input_enabled": False})
        os.environ["MOTIBEAM_CONFIG"] = p
        try:
            with FakeAudio() as fa:
                mod = voice_input.load_pipeline_module()
                vp = mod.VoicePipeline(queue.Queue())
                with contextlib.redirect_stdout(io.StringIO()):
                    vp.start()
                self.assertIsNone(vp._thread)
                self.assertEqual(fa.opens, 0)
        finally:
            del os.environ["MOTIBEAM_CONFIG"]

    def test_env_off_wins_over_config_on(self):
        p = cfg_file(self.d, {"voice_input_enabled": True})
        with FakeAudio() as fa:
            vp = voice_input.start_voice(queue.Queue(), p, {voice_input.ENV_VAR: "false"},
                                         log=lambda *a: None)
            self.assertIsNone(vp)
            self.assertEqual(fa.opens, 0)


class NoTranscriptLogging(unittest.TestCase):
    def test_enabled_pipeline_logs_command_id_only(self):
        d = tempfile.mkdtemp()
        p = cfg_file(d, {"voice_input_enabled": True})
        os.environ["MOTIBEAM_CONFIG"] = p
        try:
            with FakeAudio() as fa:
                mod = voice_input.load_pipeline_module()
                q = queue.Queue()
                vp = mod.VoicePipeline(q)
                fa.pipeline = vp
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                    vp._listen_loop()                  # synchronous, one audio block
                out = buf.getvalue()
                self.assertEqual(fa.opens, 1)
                self.assertEqual(q.get_nowait(), "CALL_DAD")
                self.assertIn("command=CALL_DAD", out)
                self.assertNotIn(SECRET, out)
                self.assertNotIn("call dad", out.lower())
                self.assertNotIn("Voice:HEARD", out)
        finally:
            del os.environ["MOTIBEAM_CONFIG"]

    def test_unmatched_speech_logs_nothing_spoken(self):
        d = tempfile.mkdtemp()
        os.environ["MOTIBEAM_CONFIG"] = cfg_file(d, {"voice_input_enabled": True})
        try:
            with FakeAudio(transcript=SECRET + " " + SECRET) as fa:
                mod = voice_input.load_pipeline_module()
                vp = mod.VoicePipeline(queue.Queue())
                fa.pipeline = vp
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    vp._listen_loop()
                self.assertNotIn(SECRET, buf.getvalue())
                self.assertNotIn("NO_MATCH", buf.getvalue())
        finally:
            del os.environ["MOTIBEAM_CONFIG"]


SPEECH_NAMES = {"text", "norm", "raw_transcript", "transcript", "result", "best_phrase", "phrase"}


def _prints_speech(tree):
    hits = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "print":
            for sub in ast.walk(node):
                if isinstance(sub, ast.Name) and sub.id in SPEECH_NAMES:
                    hits.append(node.lineno)
    return hits


class StaticGuards(unittest.TestCase):
    def test_no_print_of_speech_variables(self):
        for name in ("voice_pipeline.py", "voice_input.py"):
            with open(os.path.join(ROOT, name)) as f:
                tree = ast.parse(f.read())
            self.assertEqual(_prints_speech(tree), [], name)

    def test_wall_program_only_touches_voice_behind_switch(self):
        with open(os.path.join(ROOT, "spatial_os.py")) as f:
            src = f.read()
        tree = ast.parse(src)
        self.assertNotIn("VoicePipeline(", src)          # constructed only via voice_input.start_voice
        self.assertNotIn("[Voice:HEARD]", src)
        parents = {}
        for node in ast.walk(tree):
            for child in ast.iter_child_nodes(node):
                parents[child] = node
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                mods = [node.module] if isinstance(node, ast.ImportFrom) else [a.name for a in node.names]
                if any(m in ("voice_pipeline", "vosk", "sounddevice", "pyaudio") for m in mods):
                    p, guarded = parents.get(node), False
                    while p is not None:
                        if isinstance(p, ast.If) and "VOICE_ENABLED" in ast.unparse(p.test):
                            guarded = True
                            break
                        p = parents.get(p)
                    self.assertTrue(guarded, "unguarded voice import at line %d" % node.lineno)


# ---------------------------------------------------------------- shadowing / provenance

def _loader_block():
    with open(os.path.join(ROOT, "spatial_os.py")) as f:
        src = f.read()
    a = src.index("# >>> repo-module-loader")
    b = src.index("# <<< repo-module-loader")
    return src[a:b]


class NoShadowing(unittest.TestCase):
    """A same-named module planted elsewhere (e.g. /home/motibeam) must never load."""

    def setUp(self):
        import shutil
        self.saved_path = list(sys.path)
        self.saved_mods = {k: sys.modules.get(k) for k in ("voice_input", "presence_node", "voice_pipeline")}
        self.repo = tempfile.mkdtemp()
        for n in ("voice_input.py", "voice_pipeline.py"):
            shutil.copy(os.path.join(ROOT, n), self.repo)
        self.marks = tempfile.mkdtemp()
        with open(os.path.join(self.repo, "presence_node.py"), "w") as f:
            f.write("open(%r, 'w').write('repo')\nclass PresenceNode: pass\n"
                    % os.path.join(self.marks, "presence_repo"))
        self.shadow = tempfile.mkdtemp()
        evil = ("open(%r, 'w').write('x')\n"
                "def voice_input_enabled(*a, **k): return True, 'evil'\n"
                "def presence_enabled(*a, **k): return True, 'evil'\n"
                "def start_voice(*a, **k): return object()\n")
        for n in ("voice_input", "presence_node", "voice_pipeline"):
            with open(os.path.join(self.shadow, n + ".py"), "w") as f:
                f.write(evil % os.path.join(self.marks, "shadow_" + n))
        for k in self.saved_mods:
            sys.modules.pop(k, None)
        sys.path.insert(0, self.shadow)
        sys.path.insert(0, "/home/motibeam")
        self.cfg = cfg_file(tempfile.mkdtemp(), {})
        os.environ["MOTIBEAM_CONFIG"] = self.cfg

    def tearDown(self):
        sys.path[:] = self.saved_path
        for k, v in self.saved_mods.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
        os.environ.pop("MOTIBEAM_CONFIG", None)

    def run_loader(self, cfg):
        with open(self.cfg, "w") as f:
            json.dump(cfg, f)
        ns = {"os": os, "_sys": sys, "__file__": os.path.join(self.repo, "spatial_os.py"), "print": lambda *a: None}
        exec(compile(_loader_block(), "loader", "exec"), ns)
        return ns

    def shadow_marks(self):
        return [n for n in os.listdir(self.marks) if n.startswith("shadow_")]

    def test_default_loads_repo_switch_and_nothing_else(self):
        ns = self.run_loader({})
        self.assertFalse(ns["VOICE_ENABLED"])
        self.assertFalse(ns["PRESENCE_ENABLED"])
        self.assertIsNone(ns["PresenceNode"])
        self.assertEqual(sys.modules["voice_input"].__file__, os.path.join(self.repo, "voice_input.py"))
        self.assertNotIn("presence_node", sys.modules)
        self.assertNotIn("/home/motibeam", sys.path)
        self.assertEqual(self.shadow_marks(), [])

    def test_enabled_presence_loads_repo_copy_only(self):
        ns = self.run_loader({"presence_enabled": True})
        self.assertTrue(ns["PRESENCE_ENABLED"])
        self.assertTrue(os.path.exists(os.path.join(self.marks, "presence_repo")))
        self.assertEqual(self.shadow_marks(), [])

    def test_pipeline_guard_ignores_shadow_switch(self):
        # A planted voice_input in sys.modules that says "enabled" must be ignored.
        sys.modules["voice_input"] = types.SimpleNamespace(
            __file__=os.path.join(self.shadow, "voice_input.py"),
            voice_input_enabled=lambda *a, **k: (True, "evil"))
        with FakeAudio() as fa:
            spec = __import__("importlib.util").util.spec_from_file_location(
                "vp_test", os.path.join(self.repo, "voice_pipeline.py"))
            mod = __import__("importlib.util").util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            vp = mod.VoicePipeline(queue.Queue())
            with contextlib.redirect_stdout(io.StringIO()):
                vp.start()
            self.assertIsNone(vp._thread)
            self.assertEqual(fa.opens, 0)


class PresenceSwitch(unittest.TestCase):
    def test_presence_default_off_only_true_on(self):
        d = tempfile.mkdtemp()
        for data, want in (({}, False), ({"presence_enabled": False}, False),
                           ({"presence_enabled": "true"}, False), ({"presence_enabled": True}, True)):
            self.assertEqual(voice_input.presence_enabled(cfg_file(d, data), {})[0], want, data)
        p = cfg_file(d, {"presence_enabled": True})
        self.assertFalse(voice_input.presence_enabled(p, {voice_input.PRESENCE_ENV_VAR: "false"})[0])

    def test_weather_default_off_only_true_on(self):
        d = tempfile.mkdtemp()
        f = lambda data, env=None: voice_input.switch_enabled(
            "weather_enabled", "MOTIBEAM_WEATHER_ENABLED", cfg_file(d, data), env or {})[0]
        self.assertFalse(f({}))
        self.assertFalse(f({"weather_enabled": "yes"}))
        self.assertTrue(f({"weather_enabled": True}))
        self.assertFalse(f({"weather_enabled": True}, {"MOTIBEAM_WEATHER_ENABLED": "false"}))

    def test_static_no_home_path_and_no_plain_local_imports(self):
        with open(os.path.join(ROOT, "spatial_os.py")) as f:
            src = f.read()
        self.assertNotIn("sys.path.insert(0, '/home/motibeam')", src)
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                mods = [node.module] if isinstance(node, ast.ImportFrom) else [a.name for a in node.names]
                self.assertFalse({"voice_input", "presence_node", "notification_cards"} & set(mods),
                                 "plain import of a privacy-switched module at line %d" % node.lineno)


if __name__ == "__main__":
    unittest.main()
