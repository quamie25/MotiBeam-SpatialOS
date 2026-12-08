#!/usr/bin/env python3
"""MotiBeam audible notifications service (Pilot 01 candidate).

    motibeam-audible.service -> python3 -I /opt/motibeam/wall/motibeam_audible.py

Output only: tones through the default PipeWire output (the S330 by name), and
generic spoken phrases ("Missed call.", "Incoming call. Answer on your iPhone.")
when an offline speech engine is installed (espeak-ng; needs owner approval).
Without one, "generic" falls back to tones. Never opens a microphone, never
speaks names or message text (the pilot refuses audio_mode "personal" and
audio_personal_opt_in), never uses the network.

audio_mode in ~/.config/motibeam/notification_beam.json: silent (default:
the service idles) | tone | generic. Re-read when the file changes.
"""
import json
import os
import shutil
import signal
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from audible.backends import PiBackend  # noqa: E402
from audible.feed import Follower, dispatch  # noqa: E402
from audible.player import Speaker  # noqa: E402

CONFIG = os.path.expanduser("~/.config/motibeam/notification_beam.json")
METRICS = os.path.expanduser("~/.local/state/motibeam/delivery_metrics.jsonl")
PILOT_MODES = ("silent", "tone", "generic")


def log(*a):
    print("[audible]", *a, flush=True)


def pilot_config(path=CONFIG):
    """The bridge config, restricted to what the pilot allows."""
    try:
        with open(path) as f:
            cfg = json.load(f)
        if not isinstance(cfg, dict):
            cfg = {}
    except Exception:
        cfg = {}
    mode = cfg.get("audio_mode", "silent")
    cfg["audio_mode"] = mode if mode in PILOT_MODES else "silent"
    cfg["audio_personal_opt_in"] = False          # names are never spoken on the pilot
    return cfg


class TonesOnly(PiBackend):  # noqa: D101
    """PiBackend without speech: generic phrases become their tone."""

    def speak(self, text, rate, volume):
        return False

    def available(self):
        return bool(shutil.which("pw-play"))


def make_backend(cfg, log=log):
    """Backend for the configured mode. Without a speech engine, "generic"
    runs as "tone" (cfg is updated), so each event keeps its own tone."""
    if cfg["audio_mode"] == "generic":
        b = PiBackend()
        if b.available():
            return b
        log("no offline speech engine installed; using tones instead of spoken phrases")
        cfg["audio_mode"] = "tone"
    return TonesOnly()


def main():
    running = [True]
    signal.signal(signal.SIGTERM, lambda *_: running.__setitem__(0, False))
    cfg, cfg_m = pilot_config(), None
    speaker = Speaker(make_backend(cfg), cfg, log=log).start()
    cfg_m = os.path.getmtime(CONFIG) if os.path.exists(CONFIG) else None
    feed = Follower(METRICS)
    log("started, mode %s" % cfg["audio_mode"])
    while running[0]:
        try:
            m = os.path.getmtime(CONFIG) if os.path.exists(CONFIG) else None
            if m != cfg_m:
                new = pilot_config()
                speaker.backend = make_backend(new)
                if new["audio_mode"] != cfg["audio_mode"]:
                    log("mode %s" % new["audio_mode"])
                cfg, cfg_m = new, m
                speaker.set_config(cfg)
            if cfg["audio_mode"] != "silent":
                for rec in feed.records():
                    dispatch(rec, speaker)
            else:
                feed.records()                    # stay at the end; never replay later
            speaker._call(speaker.ann.tick, time.time())   # link-loss timing
        except Exception as e:
            log("loop error %s" % type(e).__name__)
        time.sleep(0.5)
    speaker.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
