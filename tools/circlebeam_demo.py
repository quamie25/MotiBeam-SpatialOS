#!/usr/bin/env python3
"""CircleBeam v2 two-unit demonstration on one computer (loopback only).

Two simulated units ("Home" and "Family") with throw-away identities in a temp
directory. No microphone, camera or audio code exists in CircleBeam; calls only
change state. Nothing listens beyond 127.0.0.1; everything is deleted on exit.

    python3 tools/circlebeam_demo.py
"""
import json
import os
import queue
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from circlebeam.agent import Agent, Refused          # noqa: E402
from circlebeam.contacts import ContactStore, PairingError   # noqa: E402
from circlebeam.identity import ensure_identity       # noqa: E402


class Unit:
    def __init__(self, base, name, enabled=True):
        self.name = name
        d = os.path.join(base, name)
        os.makedirs(d)
        self.cfg = os.path.join(d, "notification_beam.json")
        json.dump({"circlebeam_v2_enabled": enabled}, open(self.cfg, "w"))
        self.id = ensure_identity(os.path.join(d, "identity"))
        self.contacts = ContactStore(os.path.join(d, "contacts.json"))
        self.media = []
        self.agent = Agent(self.id, self.contacts, "127.0.0.1", ring_timeout=3.0, call_rate_s=0.0,
                           on_media_consent=lambda on, cid: self.media.append(on))

    def start(self):
        return self.agent.start(config_path=self.cfg, env={})

    def drain(self, wait=0.6):
        out, end = [], time.time() + wait
        while time.time() < end:
            try:
                out.append(self.agent.events.get(timeout=0.05)[0])
            except queue.Empty:
                pass
        return out


def step(title):
    print("\n== %s" % title)


def show(*units, wait=0.6):
    time.sleep(0.05)
    for u in units:
        ev = u.drain(wait)
        print("   %-6s events: %-40s media gate: %s" % (u.name, ", ".join(ev) or "-",
              "OPEN" if (u.media and u.media[-1]) else "closed"))


def main():
    base = tempfile.mkdtemp(prefix="circlebeam-demo-")
    home = family = stranger = None
    try:
        step("Switch off by default: a unit with CircleBeam disabled refuses to start")
        off = Unit(base, "Off", enabled=False)
        try:
            off.start(); print("   UNEXPECTED: started")
        except Refused as e:
            print("   refused:", e)

        home, family, stranger = Unit(base, "Home"), Unit(base, "Family"), Unit(base, "Strangr")
        for u in (home, family, stranger):
            u.start()
        print("   Home %s   Family %s   (codes shown on each screen for pairing)"
              % (home.id.short_code, family.id.short_code))

        step("Approval: a wrong confirmation code is rejected")
        try:
            home.contacts.approve(family.id.cert_pem, "Family", "0000-0000-0000")
        except PairingError as e:
            print("   rejected:", e)

        step("Unapproved device cannot even connect (no event on the other side)")
        # The stranger trusts Home, but Home never approved the stranger.
        stranger.contacts.approve(home.id.cert_pem, "Home", home.id.short_code)
        try:
            stranger.agent.connect(*home.agent.address, home.id.fingerprint)
            print("   UNEXPECTED: connected")
        except Exception as e:
            print("   handshake failed:", type(e).__name__)
        show(home)

        step("Mutual approval with matching codes, then connect")
        home.contacts.approve(family.id.cert_pem, "Family", family.id.short_code)
        family.contacts.approve(home.id.cert_pem, "Home", home.id.short_code)
        family.agent.connect(*home.agent.address, home.id.fingerprint)
        show(home, family)

        step("Incoming request -> Decline")
        family.agent.place_call(home.id.fingerprint); show(home, family)
        home.agent.decline_call(); show(home, family)

        step("Incoming request -> no answer (rings out, never auto-answers)")
        family.agent.place_call(home.id.fingerprint); show(home, family, wait=3.5)

        step("Incoming request -> Accept -> End")
        family.agent.place_call(home.id.fingerprint); show(home, family)
        home.agent.accept_call(); show(home, family)
        home.agent.end_call(); show(home, family)

        step("Nudge (a gentle 'thinking of you', no call)")
        family.agent.nudge(home.id.fingerprint); show(home, family)

        step("Revocation: Home removes Family; Family's next request goes nowhere")
        home.agent.revoke(family.id.fingerprint); show(home, family)
        try:
            ok = family.agent.place_call(home.id.fingerprint)
        except Exception as e:
            ok = "error %s" % type(e).__name__
        print("   Family place_call ->", ok)
        try:
            family.agent.connect(*home.agent.address, home.id.fingerprint)
            print("   UNEXPECTED: reconnected")
        except Exception as e:
            print("   reconnect refused:", type(e).__name__)
        show(home, family)
        print("\nMedia gate history  Home:", home.media, " Family:", family.media)
        print("No microphone or camera was opened: CircleBeam contains no audio/video code.")
        return 0
    finally:
        for u in (home, family, stranger):
            if u:
                u.agent.stop()
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
