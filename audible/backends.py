"""Audio output only. Nothing here opens a microphone or any capture device,
and nothing leaves the machine (no network TTS).

Each backend plays a WAV (bytes) or speaks a string, blocking until done or
until stop() is called from another thread. Text is passed to the local
engine as an argument and is never logged.

    MacBackend   demo on the Mac: `say` (offline system voice) + `afplay`
    PiBackend    Pi 4: espeak-ng or Piper (offline; NOT installed yet, needs
                 approval) rendered to a WAV, played with `pw-play` on the
                 default PipeWire sink, which is the 3.5 mm jack (card 2) with
                 the existing wired speaker. Bluetooth audio stays disabled
                 (wireplumber 90-motibeam-no-bt-audio.conf), so call audio
                 stays on the iPhone.
    RecordingBackend  tests: records what would be played, plays nothing.
"""
import os
import shutil
import subprocess
import tempfile
import threading


class Backend:
    def __init__(self):
        self._proc = None
        self._lock = threading.Lock()
        self._tmp = tempfile.mkdtemp(prefix="motibeam-audible-")
        os.chmod(self._tmp, 0o700)

    def _run(self, argv):
        with self._lock:
            self._proc = subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        rc = self._proc.wait()
        with self._lock:
            self._proc = None
        return rc == 0

    def stop(self):
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                self._proc.terminate()

    def _wav_path(self, data):
        p = os.path.join(self._tmp, "tone.wav")
        with open(p, "wb") as f:
            f.write(data)
        return p

    def available(self):
        return True


class MacBackend(Backend):
    def __init__(self, voice="Samantha"):
        super().__init__()
        self.voice = voice

    def play_wav(self, data, volume):
        return self._run(["afplay", "-v", "%.2f" % volume, self._wav_path(data)])

    def speak(self, text, rate, volume):
        return self._run(["say", "-v", self.voice, "-r", str(int(rate)),
                          "[[volm %.2f]] %s" % (volume, text)])

    def render_speech(self, text, rate, path):
        """Write speech to an audio file (demo gallery)."""
        return subprocess.run(["say", "-v", self.voice, "-r", str(int(rate)), "-o", path,
                               text]).returncode == 0

    def available(self):
        return bool(shutil.which("say") and shutil.which("afplay"))


class PiBackend(Backend):
    """Untested on the Pi: no offline TTS engine is installed there yet."""

    def __init__(self, engine=None, piper_model=None, sink=None):
        super().__init__()
        self.engine = engine or ("piper" if shutil.which("piper") and piper_model else "espeak-ng")
        self.piper_model = piper_model
        self.sink = sink            # None = PipeWire default sink (the wired jack)

    def _play(self, path, volume):
        argv = ["pw-play", "--volume", "%.2f" % volume]
        if self.sink:
            argv += ["--target", self.sink]
        return self._run(argv + [path])

    def play_wav(self, data, volume):
        return self._play(self._wav_path(data), volume)

    def speak(self, text, rate, volume):
        out = os.path.join(self._tmp, "speech.wav")
        if self.engine == "piper":
            # Piper's length_scale: 1.0 = normal; 150 wpm ~ 1.15
            scale = "%.2f" % max(0.7, min(1.6, 170.0 / max(80, rate)))
            p = subprocess.run(["piper", "--model", self.piper_model, "--length_scale", scale,
                                "--output_file", out], input=text.encode(),
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            ok = p.returncode == 0
        else:
            ok = subprocess.run(["espeak-ng", "-s", str(int(rate)), "-w", out, text],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
        return ok and self._play(out, volume)

    def available(self):
        return bool(shutil.which("pw-play") and shutil.which(self.engine))


class RecordingBackend(Backend):
    """Plays nothing; records (what, detail) and can simulate playing time."""

    def __init__(self, hold=None):
        super().__init__()
        self.played = []
        self.hold = hold            # threading.Event: block "playback" until set or stop()
        self._stop = threading.Event()

    def _wait(self):
        if self.hold is not None:
            while not self.hold.is_set():
                if self._stop.wait(0.01):
                    self._stop.clear()
                    return False
        return True

    def play_wav(self, data, volume):
        self.played.append(("tone", len(data), volume))
        return self._wait()

    def speak(self, text, rate, volume):
        self.played.append(("speech", text, rate, volume))
        return self._wait()

    def stop(self):
        self._stop.set()
