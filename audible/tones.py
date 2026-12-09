"""Non-musical notification tones, generated in memory (no audio files).

Every tone is the same plain pitch (no melody, no chord); events differ only
by the number and length of pulses, which stays distinguishable for reduced
high-frequency hearing. 660 Hz sits below the range most affected by
age-related hearing loss. The connection-loss tone is one longer, lower pulse.
Soft 15 ms fades avoid clicks.
"""
import io
import math
import struct
import wave

RATE = 22050
PITCH = 660
LOW = 440

# event -> list of (frequency, pulse_ms, gap_ms_after)
PATTERNS = {
    "call": [(PITCH, 180, 120)] * 3 + [(PITCH, 180, 520)] + [(PITCH, 180, 120)] * 2 + [(PITCH, 180, 0)],
    "message": [(PITCH, 220, 0)],
    "missed_call": [(PITCH, 180, 140), (PITCH, 180, 0)],
    "voicemail": [(PITCH, 180, 140), (PITCH, 180, 0)],
    "link_lost": [(LOW, 650, 0)],
    "link_restored": [(PITCH, 140, 100), (PITCH, 140, 0)],
    "summary": [(PITCH, 220, 0)],
    "attention": [(PITCH, 160, 180)],           # before speech
}


def pulses(pattern, rate=RATE):
    out = []
    fade = int(rate * 0.015)
    for freq, ms, gap in pattern:
        n = int(rate * ms / 1000)
        for i in range(n):
            env = min(1.0, i / fade, (n - 1 - i) / fade)
            out.append(0.5 * env * math.sin(2 * math.pi * freq * i / rate))
        out.extend([0.0] * int(rate * gap / 1000))
    return out


def wav_bytes(event, rate=RATE):
    """16-bit mono WAV for an event's tone (full scale; the player sets volume)."""
    samples = pulses(PATTERNS[event], rate)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h", int(s * 32767)) for s in samples))
    return buf.getvalue()


def duration_s(event):
    return sum(ms + gap for _f, ms, gap in PATTERNS[event]) / 1000.0
