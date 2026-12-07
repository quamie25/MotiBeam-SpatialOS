"""SIMULATION ONLY: stands in for ancs4linux-observer on the system bus and
emits the same ShowNotification / DismissNotification signals. Run as root
(D-Bus policy only lets root own ancs4linux.Observer) with the real observer
stopped.  usage: fake_observer.py <script: show:<json> | dismiss:<id> | sleep:<s> ...>"""
import json, sys, time
import dbus, dbus.service, dbus.mainloop.glib
from gi.repository import GLib

class Obs(dbus.service.Object):
    @dbus.service.signal("ancs4linux.Observer", signature="s")
    def ShowNotification(self, j): pass
    @dbus.service.signal("ancs4linux.Observer", signature="u")
    def DismissNotification(self, i): pass

dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
bus = dbus.SystemBus()
name = dbus.service.BusName("ancs4linux.Observer", bus)
o = Obs(bus, "/")
steps = list(sys.argv[1:])
def run():
    if not steps:
        loop.quit(); return False
    s = steps.pop(0); kind, _, arg = s.partition(":")
    if kind == "show": o.ShowNotification(arg); print("SIM show", json.loads(arg)["id"], flush=True)
    elif kind == "dismiss": o.DismissNotification(dbus.UInt32(int(arg))); print("SIM dismiss", arg, flush=True)
    elif kind == "sleep":
        GLib.timeout_add(int(float(arg) * 1000), run); return False
    GLib.timeout_add(300, run); return False
loop = GLib.MainLoop(); GLib.timeout_add(1500, run); loop.run()
