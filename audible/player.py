"""Speaker thread: takes items from the Announcer and plays them.

Runs beside the wall (and the bridge) and never blocks them: events go in
under a lock and return at once; playback happens on this thread. Any error
in audio is logged as an event kind only and swallowed, so the visual wall
keeps working if the speaker, engine or sink is missing.
"""
import threading
import time

from . import tones
from .policy import Announcer


class Speaker:
    def __init__(self, backend, cfg=None, log=None):
        self.backend = backend
        self.ann = Announcer(cfg)
        self.lock = threading.RLock()
        self.wake = threading.Event()
        self.running = False
        self.thread = None
        self.log = log or (lambda *a: None)
        self.errors = 0

    # ------------------------------------------------ event entry points (cheap)
    def _call(self, fn, *a, **kw):
        try:
            with self.lock:
                fn(*a, **kw)
                if self.ann.stop_requested and self.ann.playing is not None:
                    self.backend.stop()
        except Exception as e:                 # never propagate into the bridge
            self.errors += 1
            self.log("audible: event error %s" % type(e).__name__)
        self.wake.set()

    def notification(self, uid, kind, sender=None, preexisting=False, now=None):
        self._call(self.ann.notification, uid, kind, sender, preexisting, now)

    def removed(self, uid, now=None):
        self._call(self.ann.removed, uid, now)

    def link(self, state, now=None):
        self._call(self.ann.link, state, now)

    def sync_complete(self, counts, now=None):
        self._call(self.ann.sync_complete, counts, now)

    def set_config(self, cfg):
        self._call(self.ann.set_config, cfg)

    # ------------------------------------------------ playback
    def play_one(self, now=None):
        """Play the next ready item, if any. Returns the item played (or None)."""
        with self.lock:
            it = self.ann.next_item(now)
            if it is None:
                return None
            self.ann.playing = it
            self.ann.stop_requested = False
            self.ann.stop_reason = None
            mode = self.ann.mode()
            cfg = self.ann.cfg
            text = self.ann.text(it) if mode in ("generic", "personal") else None
        vol = max(0.0, min(1.0, float(cfg.get("audio_volume", 0.6))))
        rate = max(90, min(220, int(cfg.get("audio_speech_rate", 150))))
        try:
            if mode == "tone" or (text and cfg.get("audio_tone_before_speech")):
                tone = it.kind if mode == "tone" else "attention"
                self.backend.play_wav(tones.wav_bytes(tone), vol)
            if text and not self.ann.stop_requested:
                self.backend.speak(text, rate, vol)
            self.log("audible: played %s (%s)" % (it.kind, mode))
        except Exception as e:
            self.errors += 1
            self.log("audible: playback error %s" % type(e).__name__)
        finally:
            with self.lock:
                stopped = self.ann.stop_requested
                self.ann.finished(it, now)
            if stopped:
                self.log("audible: stopped %s" % it.kind)
        return it

    def _loop(self):
        while self.running:
            if self.play_one() is None:
                self.wake.wait(1.0)
                self.wake.clear()

    def start(self):
        self.running = True
        self.thread = threading.Thread(target=self._loop, name="audible", daemon=True)
        self.thread.start()
        return self

    def close(self):
        self.running = False
        self.backend.stop()
        self.wake.set()
        if self.thread:
            self.thread.join(timeout=5)
