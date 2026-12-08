#!/usr/bin/env python3
"""Mac demonstration of the audible prototype. Synthetic events only.

    python3 -m audible.demo --live generic      # narrated run through the speaker
    python3 -m audible.demo --live tone
    python3 -m audible.demo --live personal     # synthetic names, opt-in shown
    python3 -m audible.demo --render            # clips + docs/ui_preview/audible.html

The live run uses simulated time (a 2-minute Bluetooth absence takes a few
seconds) and the same Speaker / Announcer code the Pi would run, with the
Mac's offline system voice in place of the Pi's engine.
"""
import argparse
import html
import os
import subprocess
import sys
import tempfile
import time
import wave

from . import phrases, tones
from .backends import MacBackend, RecordingBackend
from .player import Speaker

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GALLERY = os.path.join(ROOT, "docs", "ui_preview")
NOON = time.mktime((2026, 12, 8, 14, 0, 0, 0, 0, -1))
CALLER, CONTACT = "Sample Caller", "Sample Contact"

MODES = {
    "silent": {"audio_mode": "silent"},
    "tone": {"audio_mode": "tone"},
    "generic": {"audio_mode": "generic"},
    "personal": {"audio_mode": "personal", "audio_personal_opt_in": True, "dashboard_privacy": "names"},
}


def script():
    """(seconds after start, description, method, args) — synthetic only."""
    return [
        (0, "New text message", "notification", (1, "message", CONTACT)),
        (20, "Two more texts within a few seconds (merged into one announcement)", "notification", (2, "message", CONTACT)),
        (21, None, "notification", (3, "message", CONTACT)),
        (40, "Incoming call (goes first; other alerts wait)", "notification", (4, "call", CALLER)),
        (41, "A text arrives while it rings (held)", "notification", (5, "message", CONTACT)),
        (50, "Call not answered: iPhone removes it and posts a missed call", "removed", (4,)),
        (50, None, "notification", (6, "missed_call", CALLER)),
        (70, "New voicemail, listened to on the iPhone 2 s later (cancelled, never spoken)", "notification", (7, "voicemail", CALLER)),
        (72, None, "removed", (7,)),
        (80, "Another voicemail", "notification", (8, "voicemail", CALLER)),
        (90, "Bluetooth drops for 60 s and comes back (not announced)", "link", ("disconnected",)),
        (150, None, "link", ("connected",)),
        (200, "Bluetooth drops for 5 minutes", "link", ("disconnected",)),
        (500, "iPhone reconnects; 12 older alerts replay (never read out one by one)", "link", ("connected",)),
    ] + [(501, None, "notification", (100 + i, "message", CONTACT, True)) for i in range(12)] + [
        (503, None, "sync_complete", ({"missed_call": 1, "message": 3},)),
    ]


def live(mode, voice, rate, volume, summary, dry=False):
    cfg = dict(MODES[mode], audio_volume=volume, audio_speech_rate=rate,
               audio_summary_after_reconnect=summary, audio_call_repeat_s=0,
               quiet_hours={"start": "22:00", "end": "07:00"})
    sp = Speaker(RecordingBackend() if dry else MacBackend(voice), cfg)
    sp.link("connected", now=NOON - 1)
    print("Mode: %s%s. Synthetic events, simulated clock.\n" % (
        mode, " (opt-in: names only, never message text)" if mode == "personal" else ""))
    events = script()
    t_end = events[-1][0] + 5
    i, t = 0, 0
    while t <= t_end:
        while i < len(events) and events[i][0] <= t:
            _at, desc, meth, args = events[i]
            if desc:
                print("  [%s] %s" % (time.strftime("%H:%M:%S", time.localtime(NOON + t)), desc))
            fn = getattr(sp, meth)
            if meth == "notification":
                uid, kind, sender = args[:3]
                fn(uid, kind, sender, len(args) > 3 and args[3], now=NOON + t)
            else:
                fn(*args, now=NOON + t)
            i += 1
        while True:
            it = sp.play_one(NOON + t)
            if it is None:
                break
            said = sp.ann.text(it) if sp.ann.mode() in ("generic", "personal") else "(tone: %s)" % it.kind
            print("        -> %s" % said)
        t += 1
    print("\nDone.")


# ------------------------------------------------------------------ render

def _pcm(path):
    with wave.open(path) as w:
        return w.readframes(w.getnframes())


def render(out, voice, rate):
    adir = os.path.join(out, "audio")
    os.makedirs(adir, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="motibeam-demo-")
    mac = MacBackend(voice)
    clips = {}
    events = ["call", "message", "missed_call", "voicemail", "link_lost", "link_restored", "summary"]
    for mode in ("tone", "generic", "personal"):
        for ev in events:
            name = "%s_%s" % (mode, ev)
            wav = os.path.join(tmp, name + ".wav")
            if ev == "summary":
                text = phrases.summary({"missed_call": 1, "message": 3})
            elif mode == "personal" and ev in phrases.PERSONAL:
                text = phrases.phrase(ev, 1, CALLER if ev in ("call", "missed_call", "voicemail") else CONTACT)
            else:
                text = phrases.phrase(ev) if ev in phrases.GENERIC else None
            tone = tones.wav_bytes(ev if mode == "tone" else "attention")
            pcm = tone[44:]                                  # 16-bit mono 22050 PCM
            if mode != "tone":
                aiff = os.path.join(tmp, name + ".aiff")
                mac.render_speech(text, rate, aiff)
                sw = os.path.join(tmp, name + "_s.wav")
                subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEI16@22050", "-c", "1", aiff, sw], check=True)
                pcm += _pcm(sw)
            with wave.open(wav, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(22050)
                w.writeframes(pcm)
            m4a = os.path.join(adir, name + ".m4a")
            subprocess.run(["afconvert", "-f", "m4af", "-d", "aac", "-b", "64000", wav, m4a], check=True)
            clips[(mode, ev)] = (os.path.join("audio", name + ".m4a"), text)
    _page(out, clips, events)
    return clips


SCREEN = {"call": "3_incoming_call", "message": "4_incoming_text", "missed_call": "5_missed_call",
          "voicemail": "2_accessibility_dashboard", "link_lost": "6_phone_disconnected",
          "link_restored": "2_accessibility_dashboard", "summary": "2_accessibility_dashboard"}
LABEL = {"call": "Incoming call", "message": "New message", "missed_call": "Missed call",
         "voicemail": "Voicemail", "link_lost": "iPhone disconnected (after 2 min down)",
         "link_restored": "iPhone connected again", "summary": "Optional summary after a long absence"}


def _page(out, clips, events):
    rows = []
    for ev in events:
        cells = []
        for mode in ("tone", "generic", "personal"):
            src, text = clips[(mode, ev)]
            cap = ("Tone only" if mode == "tone" else html.escape(text or ""))
            cells.append('<td><audio controls preload="none" src="%s"></audio><div class=cap>%s</div></td>'
                         % (src, cap))
        img = "%s_1280x720.png" % SCREEN[ev]
        rows.append('<tr><th><img src="%s" alt=""><div>%s</div></th>%s</tr>'
                    % (img, html.escape(LABEL[ev]), "".join(cells)))
    page = """<!doctype html><meta charset=utf-8><title>MotiBeam audible accessibility (prototype)</title>
<style>
body{margin:0;background:#0b0d12;color:#e9ecf2;font:16px -apple-system,Helvetica,Arial,sans-serif}
header{padding:28px 36px 8px}h1{margin:0 0 6px;font-size:26px}p,li{color:#aab2c0;max-width:1000px;line-height:1.5}
a{color:#f2c14e}table{border-collapse:collapse;margin:10px 36px 40px}
th,td{border-top:1px solid #262c38;padding:14px 16px;vertical-align:top;text-align:left}
thead th{color:#b8c0cf;font-weight:600}th img{width:300px;border-radius:8px;border:1px solid #262c38;display:block}
th div{margin-top:6px}audio{width:250px}.cap{color:#aab2c0;font-size:14px;margin-top:6px;max-width:250px}
ul{margin:4px 36px;padding-left:20px}
</style>
<header><h1>Audible accessibility · optional demonstration</h1>
<p>Prototype V0.2.3 on branch <code>v0.2.3-audible</code>. Not deployed. Synthetic names only.
Recorded on the Mac with its offline system voice; the Pi would use an offline engine
(espeak-ng or Piper) through the existing wired speaker. <a href="index.html">Back to the screen gallery</a>.</p>
<ul>
<li><b>Silent is the default.</b> Each household chooses: tone, generic speech, or names (opt-in).</li>
<li>Never reads message text. Names only with explicit opt-in and the wall's names privacy setting.</li>
<li>Quiet hours respected (only calls may pass, if allowed). Calls go first and stop other speech.</li>
<li>Each alert is announced once; several texts become "3 new messages"; alerts cleared on the iPhone are not read out.</li>
<li>After a reconnect, older alerts are never read one by one. Short Bluetooth drops are not announced.</li>
<li>Speaker output only: the microphone is never used by this feature. Call audio stays on the iPhone.</li>
</ul></header>
<table><thead><tr><th>Event</th><th>Tone (non-musical)</th><th>Generic speech</th><th>Names (opt-in)</th></tr></thead>
%s</table>
""" % "\n".join(rows)
    with open(os.path.join(out, "audible.html"), "w") as f:
        f.write(page)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", choices=list(MODES))
    ap.add_argument("--render", action="store_true")
    ap.add_argument("--out", default=GALLERY)
    ap.add_argument("--voice", default="Samantha")
    ap.add_argument("--rate", type=int, default=150)
    ap.add_argument("--volume", type=float, default=0.6)
    ap.add_argument("--dry", action="store_true", help="print only, play nothing")
    ap.add_argument("--summary", action="store_true", help="enable the optional reconnect summary")
    a = ap.parse_args()
    if a.render:
        render(a.out, a.voice, a.rate)
        print("wrote %s" % os.path.join(a.out, "audible.html"))
    if a.live:
        live(a.live, a.voice, a.rate, a.volume, a.summary, a.dry)
    if not (a.render or a.live):
        ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
