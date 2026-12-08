"""Wall audio output selection (MOTIBEAM_AUDIO_DEVICE).

    python3 -m unittest tests.test_audio_device -v

Runs only the mixer-selection block of spatial_os.py against a fake mixer:
- unset keeps the original behaviour (hw:2,0 first): the Pi 4 is unchanged;
- "default" goes straight to the system default output (Pi 5: PipeWire picks
  the S330 by name), never to a numbered ALSA card;
- the block is output-only (no capture API).
"""
import os
import textwrap
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def mixer_block():
    src = open(os.path.join(ROOT, "spatial_os.py")).read()
    i = src.index("    _os.environ['SDL_AUDIODRIVER'] = 'alsa'")
    j = src.index("    screen = pygame.display.set_mode((0, 0)")
    return textwrap.dedent(src[i:j])


def run_block(env, fail_hw=False):
    calls = []

    class Mixer:
        def init(self, **k):
            calls.append(k.get("devicename", "<default>"))
            if fail_hw and "devicename" in k:
                raise RuntimeError("no such device")

    fake_os = types.SimpleNamespace(environ=dict(env))
    exec(mixer_block(), {"_os": fake_os, "pygame": types.SimpleNamespace(mixer=Mixer()), "print": lambda *a, **k: None})
    return calls, fake_os.environ


class AudioDevice(unittest.TestCase):
    def test_unset_keeps_pi4_behaviour(self):
        calls, env = run_block({})
        self.assertEqual(calls, ["hw:2,0"])
        self.assertEqual(env.get("AUDIODEV"), "hw:2,0")

    def test_unset_falls_back_to_default(self):
        calls, env = run_block({}, fail_hw=True)
        self.assertEqual(calls, ["hw:2,0", "<default>"])
        self.assertNotIn("AUDIODEV", env)

    def test_default_never_uses_a_card_number(self):
        calls, env = run_block({"MOTIBEAM_AUDIO_DEVICE": "default"})
        self.assertEqual(calls, ["<default>"])
        self.assertNotIn("AUDIODEV", env)

    def test_named_device(self):
        calls, _ = run_block({"MOTIBEAM_AUDIO_DEVICE": "plughw:CARD=S330,DEV=0"})
        self.assertEqual(calls, ["plughw:CARD=S330,DEV=0"])

    def test_output_only(self):
        b = mixer_block()
        for bad in ("arecord", "pw-record", "InputStream", "sounddevice", "get_num_devices(True", "iscapture"):
            self.assertNotIn(bad, b)


if __name__ == "__main__":
    unittest.main()
