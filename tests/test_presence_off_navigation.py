"""Pilot configuration (voice, presence and weather off): the real wall main
loop must not crash or strand navigation when presence-dependent features
(CircleBeam, wellness check-in answers, education answers, 'I' call) are used.

    SDL_VIDEODRIVER=dummy python -m unittest tests.test_presence_off_navigation -v

Runs spatial_os.MotiBeamOS.run() headlessly with scripted key presses.
Needs pygame; skipped without it. Opens no network connection: presence and
weather are off, and network use (connect, bind, listen, sendto) is trapped and counted.
"""
import io
import json
import os
import random
import socket
import sys
import tempfile
import time
import types
import unittest
import contextlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
try:
    import pygame
except ImportError:                     # pragma: no cover
    pygame = None


class _Done(BaseException):   # never swallowed by 'except Exception' in the wall
    pass


PILOT_CFG = {"voice_input_enabled": False, "presence_enabled": False, "weather_enabled": False}


def load_wall(cfg):
    tmp = tempfile.mkdtemp()
    cfgp = os.path.join(tmp, "notification_beam.json")
    with open(cfgp, "w") as f:
        json.dump(cfg, f)
    os.environ.update(SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", HOME=tmp, MOTIBEAM_CONFIG=cfgp)
    path = os.path.join(ROOT, "spatial_os.py")
    with open(path) as f:
        src = f.read()
    try:
        import requests  # noqa: F401  (used only for weather, which is off)
    except ImportError:
        sys.modules["requests"] = types.SimpleNamespace(get=lambda *a, **k: (_ for _ in ()).throw(
            AssertionError("network request attempted with weather off")))
    lock = '_LOCK_PATH = "/tmp/motibeam.lock"'
    assert src.count(lock) == 1
    src = src.replace(lock, "_LOCK_PATH = %r" % os.path.join(tmp, "motibeam.lock"))
    mod = types.ModuleType("spatial_os_under_test")
    mod.__file__ = path
    for k in ("voice_input", "presence_node", "voice_pipeline", "notification_cards"):
        sys.modules.pop(k, None)
    with contextlib.redirect_stdout(io.StringIO()):
        exec(compile(src, path, "exec"), mod.__dict__)
    if sys.platform == "darwin":
        _mac_font_shim(mod)
    return mod


def _mac_font_shim(mod):
    """Mac only: no emoji font (zero-width renders) and slow per-call font
    loading. Cache fonts and render '?' for glyphs the Mac cannot draw. The
    authoritative run is on the Pi, with its real fonts and no shim."""
    real = mod.load_emoji_font
    cache = {}

    class Safe:
        def __init__(self, f):
            self.f = f

        def render(self, text, *a, **k):
            try:
                return self.f.render(text, *a, **k)
            except pygame.error:
                return self.f.render("?", *a, **k)

        def __getattr__(self, n):
            return getattr(self.f, n)

    def load(size=96):
        if size not in cache:
            cache[size] = Safe(real(size))
        return cache[size]
    mod.load_emoji_font = load
    mod._emoji_cache = cache


def _mac_font_shim_reset(mod):
    cache = getattr(mod, "_emoji_cache", None)
    if cache is not None:
        cache.clear()


class Driver:
    """Feeds one key per frame into the real run() loop."""

    def __init__(self, app, keys):
        self.app, self.keys, self.i, self.states = app, list(keys), 0, []
        self.down = None

    def pressed(self):
        """pygame.key.get_pressed(): the scripted key is held for its frame
        (some realms poll key state instead of reading events)."""
        down = self.down

        class Pressed:
            def __getitem__(s, k):
                return k == down

            def __len__(s):
                return 512
        return Pressed()

    def events(self):
        if self.i >= len(self.keys):
            raise _Done()
        k = self.keys[self.i]
        self.i += 1
        if isinstance(k, tuple) and k[0] == "wait":      # let real-time fades/timeouts run
            time.sleep(k[1])
            k = None
        self.down = k
        return [] if k is None else [pygame.event.Event(pygame.KEYDOWN, key=k, mod=0, unicode="")]

    def tick(self, *a):
        self.states.append(self.app.state)
        if self.app.state == "home_realm":
            time.sleep(0.07)     # that realm debounces polled keys for 180 ms of real time
        return 33


@unittest.skipIf(pygame is None, "pygame not installed")
class PresenceOffNavigation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sockets = []
        cls._real_socket = socket.socket

        # Count network USE (connect/bind/listen/send), not socket creation:
        # on Debian, importing requests -> urllib3 creates and closes an unbound
        # AF_INET6 socket to probe IPv6 support (urllib3.util.connection
        # _has_ipv6), which sends nothing. Found on the Pi 5, 2026-12-08.
        def trap(name):
            real = getattr(socket.socket, name)

            def f(s, *a, **k):
                addr = a[0] if a else None
                loopback_probe = (name == "bind" and isinstance(addr, tuple)
                                  and addr[0] in ("::1", "127.0.0.1") and addr[1] == 0)
                if not loopback_probe:      # urllib3's IPv6 probe binds ::1 port 0
                    cls.sockets.append((name,) + a[:1])
                return real(s, *a, **k)
            return f

        class Trap(socket.socket):
            connect = trap("connect")
            connect_ex = trap("connect_ex")
            bind = trap("bind")
            listen = trap("listen")
            sendto = trap("sendto")
        socket.socket = Trap
        cls.mod = load_wall(PILOT_CFG)

    @classmethod
    def tearDownClass(cls):
        socket.socket = cls._real_socket

    def run_keys(self, keys):
        # Each MotiBeamOS() re-runs pygame.quit()/init(), which invalidates
        # cached fonts; the device creates exactly one app, the tests several.
        self.mod._FONT_CACHE.clear()
        if hasattr(self.mod.load_emoji_font, "__closure__") and sys.platform == "darwin":
            _mac_font_shim_reset(self.mod)
        with contextlib.redirect_stdout(io.StringIO()) as buf:
            app = self.mod.MotiBeamOS(width=1280, height=720)
            d = Driver(app, keys)
            orig_get, orig_wait, orig_delay = pygame.event.get, pygame.time.wait, pygame.time.delay
            orig_pressed = pygame.key.get_pressed
            pygame.event.get = lambda *a, **k: d.events()
            pygame.key.get_pressed = d.pressed
            pygame.time.wait = pygame.time.delay = lambda *a, **k: 0
            app.clock = types.SimpleNamespace(tick=d.tick, get_fps=lambda: 30.0)
            try:
                app.run()
            except _Done:
                pass
            finally:
                pygame.event.get, pygame.time.wait, pygame.time.delay = orig_get, orig_wait, orig_delay
                pygame.key.get_pressed = orig_pressed
        return app, d, buf.getvalue()

    def test_switches_are_off_and_nothing_is_opened(self):
        self.assertFalse(self.mod.VOICE_ENABLED)
        self.assertFalse(self.mod.PRESENCE_ENABLED)
        self.assertFalse(self.mod.WEATHER_ENABLED)
        app, _, out = self.run_keys([None] * 5)
        self.assertIsNone(app.presence)
        self.assertIsNone(app.voice)
        self.assertNotIn("presence_node", sys.modules)
        self.assertEqual(self.sockets, [], "no socket may be created with presence and weather off")
        self.assertNotIn("CircleBeam", app._build_ticker())
        self.assertNotIn("Weather unavailable", app._build_ticker())

    def test_every_realm_every_key_no_crash_and_back_home(self):
        K = pygame
        realm_keys = [K.K_1, K.K_2, K.K_3, K.K_4, K.K_5, K.K_6]
        poke = ([getattr(K, "K_" + c) for c in "abcdefghijklmnoprstuvwxyz"]     # no Q (quit)
                + [K.K_RETURN, K.K_SPACE, K.K_UP, K.K_DOWN, K.K_LEFT, K.K_RIGHT, K.K_1, K.K_2, K.K_3])
        back = [K.K_ESCAPE, None, K.K_b, None] * 6
        keys = []
        for rk in realm_keys:
            keys += [rk, None, K.K_RETURN, None]
            for p in poke:
                keys += [p, None, None]
            # CircleBeam's 'ending' fade ignores keys for 1.5 s of real time.
            keys += [K.K_ESCAPE, None, ("wait", 1.7), None] + back
        app, d, out = self.run_keys(keys)
        self.assertEqual(d.i, len(keys), "main loop stopped early")
        self.assertNotIn("Traceback", out)
        # Navigation is not stranded: after each realm's back-out sequence the
        # wall returned to the home grid at least once per realm.
        visits = sum(1 for a, b in zip(d.states, d.states[1:]) if a != "home" and b == "home")
        self.assertGreaterEqual(visits, len(realm_keys), "navigation did not return home from every realm")
        self.assertEqual(self.sockets, [])

    def test_presence_dependent_actions(self):
        K = pygame
        keys = [K.K_i, None, None, None,                    # 'I' = call Dad (presence broadcast path)
                K.K_n, None, K.K_a, None, None, K.K_d, None,    # simulated incoming call accept/decline
                K.K_1, None, K.K_RETURN, None, K.K_c, None, K.K_m, None, K.K_n, None, K.K_h, None,
                K.K_ESCAPE, None, K.K_ESCAPE, None, K.K_ESCAPE, None, K.K_ESCAPE, None]
        app, d, out = self.run_keys(keys)
        self.assertEqual(d.i, len(keys))
        self.assertNotIn("Traceback", out)
        self.assertEqual(self.sockets, [])

    def test_random_key_storm(self):
        K = pygame
        pool = [getattr(K, "K_" + c) for c in "abcdefghijklmnoprstuvwxyz0123456789"] + \
               [K.K_RETURN, K.K_SPACE, K.K_ESCAPE, K.K_UP, K.K_DOWN, K.K_LEFT, K.K_RIGHT, None, None]
        rnd = random.Random(20261208)
        keys = [rnd.choice(pool) for _ in range(3000)]
        app, d, out = self.run_keys(keys)
        self.assertEqual(d.i, len(keys))
        self.assertEqual(self.sockets, [])


if __name__ == "__main__":
    unittest.main()
