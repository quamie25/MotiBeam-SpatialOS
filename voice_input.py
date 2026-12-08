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

The same rules govern the CircleBeam presence link ("presence_enabled",
MOTIBEAM_PRESENCE_ENABLED), which opens TCP port 5555 and sends call, wellness
and education answers to the peer Pi.

Diagnostics: only command identifiers and timing are logged, never words.
"""
import importlib.util
import json
import os
import sys

CONFIG_PATH = os.path.expanduser("~/.config/motibeam/notification_beam.json")
ENV_VAR = "MOTIBEAM_VOICE_INPUT_ENABLED"
_REPO_DIR = os.path.dirname(os.path.abspath(__file__))


PRESENCE_ENV_VAR = "MOTIBEAM_PRESENCE_ENABLED"


def voice_input_enabled(config_path=None, env=None):
    """Return (enabled, reason). reason is a short fixed identifier."""
    return switch_enabled("voice_input_enabled", ENV_VAR, config_path, env)


def presence_enabled(config_path=None, env=None):
    """CircleBeam presence link (TCP 5555 to the peer Pi). Same rules as
    voice input: off unless "presence_enabled": true in the config."""
    return switch_enabled("presence_enabled", PRESENCE_ENV_VAR, config_path, env)


def switch_enabled(key, env_var, config_path=None, env=None):
    """Off unless the config holds the JSON boolean true for key. The env
    variable can only switch it off."""
    env = os.environ if env is None else env
    flag = env.get(env_var)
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
    if not isinstance(cfg, dict) or key not in cfg:
        return False, "default_off"
    if cfg[key] is True:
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
