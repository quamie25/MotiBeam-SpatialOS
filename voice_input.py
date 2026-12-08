"""voice_input.py: the single switch for microphone / speech recognition.

Privacy rule: voice input is OFF unless the household has explicitly turned it
on. The only way to enable it is the boolean

    "voice_input_enabled": true

in ~/.config/motibeam/notification_beam.json. An absent key, any value other
than the JSON boolean true, a missing or unreadable file, or the environment
variable MOTIBEAM_VOICE_INPUT_ENABLED set to anything other than "true" all
mean OFF. The environment variable can only switch voice input off; it can
never switch it on by itself.

When voice input is off, nothing in this module imports voice_pipeline,
vosk or sounddevice, so no capture device is ever opened.

Diagnostics: only command identifiers and timing are logged, never words.
"""
import importlib.util
import json
import os
import sys

CONFIG_PATH = os.path.expanduser("~/.config/motibeam/notification_beam.json")
ENV_VAR = "MOTIBEAM_VOICE_INPUT_ENABLED"
_REPO_DIR = os.path.dirname(os.path.abspath(__file__))


def voice_input_enabled(config_path=None, env=None):
    """Return (enabled, reason). reason is a short fixed identifier."""
    env = os.environ if env is None else env
    flag = env.get(ENV_VAR)
    if flag is not None and flag.strip().lower() != "true":
        return False, "env_off"
    path = config_path or os.environ.get("MOTIBEAM_CONFIG", CONFIG_PATH)
    try:
        with open(path) as f:
            cfg = json.load(f)
    except FileNotFoundError:
        return False, "no_config"
    except Exception:
        return False, "config_unreadable"
    if not isinstance(cfg, dict) or "voice_input_enabled" not in cfg:
        return False, "default_off"
    if cfg["voice_input_enabled"] is True:
        return True, "config_on"
    return False, "config_off"


def load_pipeline_module():
    """Load the repo's voice_pipeline.py by path (never a stray copy on
    sys.path such as /home/motibeam/voice_pipeline.py) and register it as
    'voice_pipeline' so later `from voice_pipeline import ...` gets it."""
    path = os.path.join(_REPO_DIR, "voice_pipeline.py")
    spec = importlib.util.spec_from_file_location("voice_pipeline", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["voice_pipeline"] = mod
    spec.loader.exec_module(mod)
    return mod


def start_voice(cmd_queue, config_path=None, env=None, log=print):
    """Start the voice pipeline only if explicitly enabled. Returns the
    pipeline object or None. Never raises."""
    enabled, reason = voice_input_enabled(config_path, env)
    if not enabled:
        log("[Voice] input disabled (%s); microphone not opened" % reason)
        return None
    try:
        mod = load_pipeline_module()
        vp = mod.VoicePipeline(cmd_queue)
        vp.start()
        return vp
    except Exception as e:
        log("[Voice] start failed: %s; running without voice" % type(e).__name__)
        return None
