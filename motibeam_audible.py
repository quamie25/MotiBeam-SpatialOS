#!/usr/bin/env python3
"""MotiBeam audible notifications service (Pilot 01 candidate).

    motibeam-audible.service -> python3 -I /opt/motibeam/wall/motibeam_audible.py

Output only: tones through ALSA on the S330 by card id (MOTIBEAM_AUDIO_DEVICE,
default sysdefault:CARD=S330; not PipeWire, which skips the S330 because its
capture node is locked), and
generic spoken phrases ("Missed call.", "Incoming call. Answer on your iPhone.")
when an offline speech engine is installed (espeak-ng; needs owner approval).
Without one, "generic" falls back to tones. Never opens a microphone, never
speaks names or message text (the pilot refuses audio_mode "personal" and
audio_personal_opt_in), never uses the network.

audio_mode in ~/.config/motibeam/notification_beam.json: silent (default:
the service idles) | tone | generic. Re-read when the file changes.

Bench listening test (no config change):
    python3 -I /opt/motibeam/wall/motibeam_audible.py --demo tone|generic
"""
import json
import os
import shutil
import signal
import sys
import threading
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
        return bool(shutil.which("aplay"))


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


def run(stop, make=None, config=CONFIG, metrics=METRICS, period=0.5):
    """Service loop until stop (threading.Event) is set. Testable: the backend
    factory and the file paths can be replaced."""
    make = make or make_backend
    cfg = pilot_config(config)
    cfg_m = os.path.getmtime(config) if os.path.exists(config) else None
    speaker = Speaker(make(cfg), cfg, log=log).start()
    feed = Follower(metrics)                  # from the end: a restart never replays
    log("started, mode %s" % cfg["audio_mode"])
    while not stop.is_set():
        try:
            m = os.path.getmtime(config) if os.path.exists(config) else None
            if m != cfg_m:
                new = pilot_config(config)
                speaker.backend = make(new)
                if new["audio_mode"] != cfg["audio_mode"]:
                    log("mode %s" % new["audio_mode"])
                cfg, cfg_m = new, m
                speaker.set_config(cfg)
            recs = feed.records()
            if cfg["audio_mode"] != "silent":
                for rec in recs:
                    dispatch(rec, speaker)
            speaker._call(speaker.ann.tick, time.time())   # link-loss timing
        except Exception as e:
            log("loop error %s" % type(e).__name__)
        stop.wait(period)
    speaker.close()
    return speaker


def demo(mode, backend=None, log=log):
    """Bench listening test: each pilot alert once, through the same backend
    and phrases as the service. Does not touch the config or the metrics."""
    from audible import phrases, tones
    cfg = {"audio_mode": mode}
    b = backend or make_backend(cfg, log=log)
    mode = cfg["audio_mode"]
    out = []
    for kind in ("call", "message", "missed_call", "voicemail", "link_lost", "link_restored"):
        text = phrases.phrase(kind) if mode == "generic" else None
        log("demo %s: %s" % (kind, text or "tone"))
        b.play_wav(tones.wav_bytes(kind if mode == "tone" else "attention"), 0.6)
        if text:
            b.speak(text, 150, 0.6)
        out.append((kind, text))
        time.sleep(1.0)
    return out


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--demo" and sys.argv[2] in ("tone", "generic"):
        demo(sys.argv[2])
        return 0
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    run(stop)
    return 0


if __name__ == "__main__":
    sys.exit(main())
