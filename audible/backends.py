"""Audio output only. Nothing here opens a microphone or any capture device,
and nothing leaves the machine (no network TTS).

Each backend plays a WAV (bytes) or speaks a string, blocking until done or
until stop() is called from another thread. Text is passed to the local
engine as an argument and is never logged.

    MacBackend   demo on the Mac: `say` (offline system voice) + `afplay`
    PiBackend    Pi 5 pilot: tones, or espeak-ng / Piper speech (offline;
                 owner approval) rendered to a WAV, volume applied to the
                 samples, played with `aplay` on an ALSA device chosen by name:
                 MOTIBEAM_AUDIO_DEVICE, default sysdefault:CARD=S330 (plug over
                 dmix, shared with the wall). Not PipeWire: the S330 is not in
                 PipeWire because its capture node is locked. Bluetooth audio
                 stays disabled, so call audio stays on the iPhone.
    RecordingBackend  tests: records what would be played, plays nothing.
"""
import array
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import wave

DEFAULT_ALSA_DEVICE = "sysdefault:CARD=S330"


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

    def __init__(self, engine=None, piper_model=None, device=None):
        super().__init__()
        self.engine = engine or ("piper" if shutil.which("piper") and piper_model else "espeak-ng")
        self.piper_model = piper_model
        self.device = device or os.environ.get("MOTIBEAM_AUDIO_DEVICE") or DEFAULT_ALSA_DEVICE

    def _play(self, path, volume):
        scaled = scale_wav(path, volume, os.path.join(self._tmp, "play.wav"))
        return self._run(["aplay", "-q", "-D", self.device, scaled])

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
        return bool(shutil.which("aplay") and shutil.which(self.engine))


def scale_wav(src, volume, dst):
    """Copy a 16-bit PCM WAV with its samples scaled by volume (0..1).
    Other sample widths are passed through unchanged."""
    volume = max(0.0, min(1.0, float(volume)))
    with wave.open(src, "rb") as r:
        params = r.getparams()
        frames = r.readframes(params.nframes)
    if params.sampwidth != 2 or volume == 1.0:
        return src
    a = array.array("h")
    a.frombytes(frames)
    if sys.byteorder == "big":
        a.byteswap()
    for i in range(len(a)):
        a[i] = int(a[i] * volume)
    if sys.byteorder == "big":
        a.byteswap()
    with wave.open(dst, "wb") as w:
        w.setparams(params)
        w.writeframes(a.tobytes())
    return dst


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
