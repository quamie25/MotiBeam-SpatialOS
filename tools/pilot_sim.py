#!/usr/bin/env python3
"""Pilot 01 experience simulator (Mac or Pi; no phone, no Bluetooth, no microphone).

Runs the REAL residential pieces together, fed with synthetic iPhone events:
  * notification_bridge.py from the pinned residential commit (git show), with
    D-Bus stubbed out: filtering, privacy, dashboard store, late cards;
  * wall_accessibility.py drawing the accessibility interface;
  * motibeam_audible's feed + announcer speaking the generic phrases
    (macOS `say` when available, otherwise printed).
Everything lives in a temporary directory, deleted on exit.

Interactive (window):
    python3 tools/pilot_sim.py
Keys:
    C incoming call     A answer/stop ringing (call cleared)
    T text message      M missed call     V voicemail     F Facebook (hidden)
    X clear the oldest item on the "phone"     Z clear everything
    D phone out of range (disconnect)         R back in range (reconnect + replay)
    Q quiet hours on/off        0 silent  1 tone  2 generic announcements
    H help overlay              Esc quit

Scripted (headless, writes screenshots and a transcript for review):
    python3 tools/pilot_sim.py --script OUT_DIR
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="motibeam-sim-")
os.environ["MOTIBEAM_SPOOL_DIR"] = os.path.join(TMP, "spool")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

SENDERS = ["Sample Contact A", "Sample Contact B"]   # synthetic; must never be shown or spoken


def pinned_beam():
    pins = open(os.path.join(ROOT, "deploy", "pi5", "pins.env")).read()
    for line in pins.splitlines():
        if line.startswith("BEAM_RESIDENTIAL_COMMIT="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("no BEAM_RESIDENTIAL_COMMIT in pins.env")


def load_bridge():
    """The residential bridge source from its pinned commit, D-Bus stubbed."""
    commit = pinned_beam()
    src = subprocess.run(["git", "-C", ROOT, "show", commit + ":notification_bridge.py"],
                         capture_output=True, text=True)
    if src.returncode != 0:
        raise SystemExit("cannot read the bridge at %s (fetch the repository)" % commit)
    for name in ("dbus", "dbus.mainloop", "dbus.mainloop.glib", "gi", "gi.repository"):
        sys.modules.setdefault(name, types.ModuleType(name))
    sys.modules["gi.repository"].GLib = types.SimpleNamespace()
    sys.modules["dbus"].mainloop = sys.modules["dbus.mainloop"]
    sys.modules["dbus.mainloop"].glib = sys.modules["dbus.mainloop.glib"]
    path = os.path.join(TMP, "notification_bridge.py")
    with open(path, "w") as f:
        f.write(src.stdout)
    sys.path.insert(0, TMP)
    import notification_bridge as nb
    nb.STATE_DIR = os.path.join(TMP, "state")
    nb.CONFIG_PATH = os.path.join(TMP, "notification_beam.json")
    nb.METRICS_FILE = os.path.join(nb.STATE_DIR, "delivery_metrics.jsonl")
    nb.DASH_FILE = os.path.join(nb.STATE_DIR, "dashboard_state.json")
    nb.SEEN_FILE = os.path.join(nb.STATE_DIR, "seen.json")
    os.makedirs(nb.STATE_DIR, exist_ok=True)
    return nb, commit


class Sim:
    def __init__(self, backend=None):
        self.nb, self.commit = load_bridge()
        import notification_cards as nc
        self.nc = nc
        nc.SPOOL_FILE, nc.DISMISS_FILE, nc.DASH_FILE = self.nb.SPOOL_FILE, self.nb.DISMISS_FILE, self.nb.DASH_FILE
        cfg = json.load(open(os.path.join(ROOT, "deploy", "pi5", "config", "notification_beam.pilot.json")))
        cfg["quiet_hours"] = {"start": "", "end": ""}
        self.cfg = cfg
        self.write_cfg()
        self.bridge = self.nb.Bridge()
        self.bridge.seen = self.nb.Seen(self.nb.SEEN_FILE)
        self.next_id = 100
        self.phone = []                 # ids still on the phone
        self.connected = True
        self.bridge.link("synced")
        self.bridge.write_dashboard()
        from audible.backends import RecordingBackend
        from audible.feed import Follower, dispatch
        from audible.player import Speaker
        self.dispatch = dispatch
        self.backend = backend or RecordingBackend()
        self.speaker = Speaker(self.backend, self.audio_cfg("generic"))
        self.follower = Follower(self.nb.METRICS_FILE)
        self.transcript = []

    # ---------------------------------------------------------------- config
    def write_cfg(self):
        with open(self.nb.CONFIG_PATH, "w") as f:
            json.dump(self.cfg, f)

    def audio_cfg(self, mode):
        c = dict(self.cfg, audio_mode=mode, audio_gather_s=1, audio_link_loss_delay_s=5)
        self.cfg["audio_mode"] = mode
        return c

    def set_audio(self, mode):
        self.speaker.set_config(self.audio_cfg(mode))
        self.note("audio mode: %s" % mode)

    def quiet(self, on):
        if on:
            now = time.localtime()
            start = time.strftime("%H:%M", time.localtime(time.time() - 60))
            end = time.strftime("%H:%M", time.localtime(time.time() + 3600))
            self.cfg["quiet_hours"] = {"start": start, "end": end}
        else:
            self.cfg["quiet_hours"] = {"start": "", "end": ""}
        self.cfg["calls_bypass_quiet_hours"] = True
        self.write_cfg()
        self.speaker.set_config(self.audio_cfg(self.cfg.get("audio_mode", "generic")))
        self.note("quiet hours %s" % ("ON (only calls)" if on else "off"))

    # ---------------------------------------------------------------- phone events
    def notify(self, kind, preexisting=False):
        self.next_id += 1
        nid = self.next_id
        cat, app_id, name, title, body = {
            "call": (1, "com.apple.mobilephone", "Phone", SENDERS[0], "Incoming Call"),
            "missed_call": (2, "com.apple.mobilephone", "Phone", SENDERS[1], "Missed Call"),
            "voicemail": (3, "com.apple.mobilephone", "Phone", SENDERS[0], "Voicemail"),
            "message": (4, "com.apple.MobileSMS", "Messages", SENDERS[1], "private text that must not appear %d" % nid),
            "social": (4, "com.facebook.Facebook", "Facebook", SENDERS[0], "liked your photo"),
        }[kind]
        self.phone.append((nid, kind))
        if not self.connected:
            self.note("phone: %s arrived while out of range" % kind)
            return nid
        self.bridge.handle_show({"device_name": "iPhone", "device_handle": "/sim/dev", "app_id": app_id,
                                 "app_name": name, "id": nid, "title": title, "body": body,
                                 "positive_action": None, "negative_action": None, "category": cat,
                                 "date": time.strftime("%Y%m%dT%H%M%S"), "ns_received": time.time(),
                                 "preexisting": preexisting})
        self.note("phone: %s" % kind)
        return nid

    def clear(self, nid=None):
        if not self.phone:
            return
        if nid is None:
            nid = self.phone[0][0]
        self.phone = [p for p in self.phone if p[0] != nid]
        if self.connected:
            self.bridge.handle_dismiss(nid)
        self.note("phone: cleared %d" % nid)

    def answer(self):
        for nid, kind in list(self.phone):
            if kind == "call":
                self.clear(nid)

    def disconnect(self):
        self.connected = False
        self.bridge.link("disconnected")
        self.note("phone out of range")

    def reconnect(self):
        """Back in range: iOS replays everything still on the phone (ANCS)."""
        self.connected = True
        self.bridge.handle_sync({"state": "started", "device_handle": "/sim/dev"})
        n = 0
        for nid, kind in self.phone:
            cat, app_id, app = {"call": (1, "com.apple.mobilephone", "Phone"),
                                "missed_call": (2, "com.apple.mobilephone", "Phone"),
                                "voicemail": (3, "com.apple.mobilephone", "Phone"),
                                "message": (4, "com.apple.MobileSMS", "Messages"),
                                "social": (4, "com.facebook.Facebook", "Facebook")}[kind]
            if kind == "call":
                continue
            n += 1
            self.bridge.handle_show({"device_name": "iPhone", "device_handle": "/sim/dev", "app_id": app_id,
                                     "app_name": app, "id": nid, "title": SENDERS[1], "body": "replayed",
                                     "category": cat, "date": time.strftime("%Y%m%dT%H%M%S"),
                                     "ns_received": time.time(), "preexisting": True})
        self.bridge.handle_sync({"state": "complete", "complete": True, "forced": True, "replayed": n,
                                 "detailed": n})
        self.bridge.link("synced")
        self.note("phone back in range (%d replayed)" % n)

    # ---------------------------------------------------------------- loop pieces
    def pump_audio(self, now=None):
        for rec in self.follower.records():
            self.dispatch(rec, self.speaker, now=now)
        self.speaker.ann.tick(now or time.time())
        while True:
            it = self.speaker.play_one(now)
            if it is None:
                break
        for p in self.backend.played[len(getattr(self, "_seen_played", [])):]:
            self.note("SPEAKER: %s" % (p[1] if p[0] == "speech" else "(tone)"))
        self._seen_played = list(self.backend.played)

    def wait(self, seconds):
        """Sleep while servicing audio every 0.2 s, as the real service does."""
        end = time.time() + seconds
        while time.time() < end:
            self.pump_audio()
            time.sleep(0.2)
        self.pump_audio()

    def note(self, s):
        line = "%s  %s" % (time.strftime("%H:%M:%S"), s)
        self.transcript.append(line)
        print(line, flush=True)


def script(out):
    """Scripted walk-through: screenshots + transcript, for the experience review."""
    os.environ["SDL_VIDEODRIVER"] = "dummy"
    import pygame
    pygame.init()
    import wall_accessibility as wa
    os.makedirs(out, exist_ok=True)
    sim = Sim()
    q = wa.CardQueue()
    surf = pygame.Surface((1920, 1080))
    shots = []

    def shot(name, wait=0.0):
        if wait:
            time.sleep(wait)
        q._last_poll = 0
        wa.frame(surf, q)
        fn = os.path.join(out, "%02d_%s.png" % (len(shots) + 1, name))
        pygame.image.save(surf, fn)
        shots.append(fn)
        sim.note("screenshot %s" % os.path.basename(fn))

    sim.set_audio("generic")
    shot("home_nothing_waiting")
    sim.notify("call"); sim.wait(0.5); shot("incoming_call")
    sim.answer(); sim.wait(0.5); shot("call_answered")
    sim.notify("message"); sim.wait(2); shot("new_message_card")
    sim.notify("missed_call"); sim.notify("voicemail"); sim.wait(2); shot("missed_call_and_voicemail")
    for _ in range(3):
        sim.notify("message")
    sim.notify("social"); sim.wait(3)
    sim.wait(13); shot("dashboard_after_cards")
    sim.quiet(True); sim.notify("message"); sim.wait(2)
    sim.notify("call"); sim.wait(1); sim.answer(); sim.quiet(False)
    sim.disconnect(); sim.notify("message"); sim.wait(7); shot("phone_out_of_range")
    sim.reconnect(); sim.wait(2); shot("back_in_range_after_replay")
    while sim.phone:
        sim.clear()
    sim.wait(1); shot("everything_cleared")
    with open(os.path.join(out, "transcript.txt"), "w") as f:
        f.write("\n".join(sim.transcript) + "\n")
    # Privacy: nothing synthetic-personal on screen, on disk or spoken.
    blob = "\n".join(sim.transcript)
    for d, _, fs in os.walk(TMP):
        for fn in fs:
            if fn != "notification_bridge.py":
                blob += open(os.path.join(d, fn), errors="replace").read()
    leaks = [s for s in SENDERS + ["private text"] if s in blob]
    print("PRIVACY:", "no names or text anywhere" if not leaks else "LEAK %s" % leaks)
    return shots, leaks


def interactive():
    import pygame
    import wall_accessibility as wa
    from audible.backends import MacBackend
    mac = MacBackend()
    sim = Sim(backend=mac if mac.available() else None)
    sim.set_audio("generic")
    pygame.init()
    screen = pygame.display.set_mode((1280, 720))
    pygame.display.set_caption("MotiBeam Pilot 01 simulator (C T M V F X Z D R Q 0 1 2 H, Esc)")
    q = wa.CardQueue()
    font = pygame.font.SysFont(None, 30)
    help_on = [False]
    audio_q = []
    lock = threading.Lock()

    def audio_loop():
        while running[0]:
            with lock:
                sim.pump_audio()
            time.sleep(0.2)
    running = [True]
    threading.Thread(target=audio_loop, daemon=True).start()
    quiet = [False]
    keys = {pygame.K_c: lambda: sim.notify("call"), pygame.K_a: sim.answer,
            pygame.K_t: lambda: sim.notify("message"), pygame.K_m: lambda: sim.notify("missed_call"),
            pygame.K_v: lambda: sim.notify("voicemail"), pygame.K_f: lambda: sim.notify("social"),
            pygame.K_x: sim.clear, pygame.K_z: lambda: [sim.clear() for _ in list(sim.phone)],
            pygame.K_d: sim.disconnect, pygame.K_r: sim.reconnect,
            pygame.K_q: lambda: (quiet.__setitem__(0, not quiet[0]), sim.quiet(quiet[0])),
            pygame.K_0: lambda: sim.set_audio("silent"), pygame.K_1: lambda: sim.set_audio("tone"),
            pygame.K_2: lambda: sim.set_audio("generic"),
            pygame.K_h: lambda: help_on.__setitem__(0, not help_on[0])}
    clock = pygame.time.Clock()
    while running[0]:
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT or (ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE):
                running[0] = False
            elif ev.type == pygame.KEYDOWN and ev.key in keys:
                with lock:
                    keys[ev.key]()
        wa.frame(screen, q)
        if help_on[0]:
            for i, line in enumerate(__doc__.split("Keys:")[1].split("Scripted")[0].strip().splitlines()):
                screen.blit(font.render(line.strip(), True, (255, 255, 0), (0, 0, 0)), (20, 20 + 28 * i))
        pygame.display.flip()
        clock.tick(10)
    pygame.quit()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--script", metavar="OUT_DIR")
    a = ap.parse_args()
    try:
        if a.script:
            shots, leaks = script(a.script)
            return 1 if leaks else 0
        interactive()
        return 0
    finally:
        shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
