"""Run the daemon's main loop against a fake evdev fed from a real recording."""
import os
import sys
import types
import unittest
from unittest import mock

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

from palmfilter import daemon  # noqa: E402
from palmfilter.contacts import ABS_MT_POSITION_X  # noqa: E402
from palmfilter.recording import load  # noqa: E402
from tests.test_rewrite import CloneState  # noqa: E402

EV_SYN, EV_ABS = 0, 3


class Ev:
    def __init__(self, t_us, etype, code, value):
        self.sec, self.usec = divmod(t_us, 1_000_000)
        self.type, self.code, self.value = etype, code, value


def fake_evdev(path, drop_at=None, on_read=None):
    (tp,) = [d for d in load(path) if ABS_MT_POSITION_X in d.absinfo]
    events = []
    for i, (t, frame) in enumerate(tp.frames):
        if i == drop_at:
            events.append(Ev(t, EV_SYN, daemon.SYN_DROPPED, 0))
        events += [Ev(t, *e) for e in frame] + [Ev(t, EV_SYN, 0, 0)]
    abs_caps = [(code, types.SimpleNamespace(min=a.minimum, max=a.maximum, resolution=a.resolution))
               for code, a in tp.absinfo.items()]

    class Device:
        name, phys, path, fd = "Apple SPI Touchpad", "spi", "/dev/input/fake", 0
        info = types.SimpleNamespace(vendor=0x06CB, product=0x0557, version=0, bustype=0x1C)
        grabbed = None

        def __init__(self, path):
            self.queue = list(events)

        def capabilities(self, absinfo=True):
            return {EV_SYN: [0], EV_ABS: abs_caps}

        def input_props(self):
            return [0, 2]

        def grab(self):
            Device.grabbed = True

        def ungrab(self):
            Device.grabbed = False

        reads = 0

        def read(self):
            if on_read:
                on_read(Device.reads)
            Device.reads += 1
            batch, self.queue = self.queue[:500], self.queue[500:]
            if not batch:
                raise KeyboardInterrupt  # recording finished: stop the loop like Ctrl+C would
            return batch

        def close(self):
            pass

    class UInput:
        made = []

        def __init__(self, **kw):
            self.kw, self.frames, self.pending, self.closed = kw, [], [], False
            UInput.made.append(self)

        def write(self, etype, code, value):
            self.pending.append((etype, code, value))

        def syn(self):
            self.frames.append(self.pending)
            self.pending = []

        def close(self):
            self.closed = True

    mod = types.SimpleNamespace(
        list_devices=lambda: ["/dev/input/fake"], InputDevice=Device, UInput=UInput,
        ecodes=types.SimpleNamespace(EV_SYN=EV_SYN, EV_ABS=EV_ABS),
    )
    return mod, Device, UInput


REAL_MUTEFILE = daemon.MuteFile


def run_daemon(path, *args, drop_at=None, on_read=None):
    mod, Device, UInput = fake_evdev(path, drop_at, on_read)
    with mock.patch.dict(sys.modules, {"evdev": mod}), \
            mock.patch.object(daemon.os, "geteuid", return_value=0), \
            mock.patch.object(daemon.select, "select", side_effect=lambda r, w, x, t: (r, [], [])), \
            mock.patch.object(daemon, "MuteFile", lambda p: REAL_MUTEFILE(p, interval=0)), \
            mock.patch.object(daemon, "log"):
        try:
            daemon.main(list(args))
        except KeyboardInterrupt:
            pass
    return Device, UInput


class Daemon(unittest.TestCase):
    PALMS = os.path.join(ROOT, "recordings", "2026-11-28-palm-midpad.yml")
    TYPING = os.path.join(ROOT, "recordings", "2026-11-28-typing-kbd.yml")

    def check_stream(self, ui):
        clone = CloneState(self)
        for frame in ui.frames:
            clone.apply(frame)
        return clone

    def test_clone_copies_the_touchpad_identity(self):
        _, UInput = run_daemon(self.PALMS)
        kw = UInput.made[0].kw
        self.assertEqual((kw["name"], kw["vendor"], kw["product"], kw["bustype"]),
                         ("Apple SPI Touchpad", 0x06CB, 0x0557, 0x1C))
        self.assertEqual(kw["phys"], "palmfilter")

    def test_live_stream_is_valid_and_released_on_exit(self):
        for path in (self.PALMS, self.TYPING):
            with self.subTest(os.path.basename(path)):
                Device, UInput = run_daemon(path)
                ui = UInput.made[0]
                clone = self.check_stream(ui)
                self.assertEqual(clone.active, {}, "a touch was left down on the clone")
                self.assertFalse(Device.grabbed, "the touchpad was not ungrabbed")
                self.assertTrue(ui.closed)

    def test_typing_shows_only_deliberate_touches(self):
        _, UInput = run_daemon(self.TYPING)
        shown = {v for f in UInput.made[0].frames for (t, c, v) in f if t == EV_ABS and c == 57 and v >= 0}
        self.assertLessEqual(len(shown), 22)

    def test_dropped_events_resync_without_breaking_the_stream(self):
        _, UInput = run_daemon(self.TYPING, drop_at=3000)
        self.check_stream(UInput.made[0])

    def test_omarchy_toggle_mutes_and_unmutes_the_clone(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            flag = os.path.join(tmp, "touchpad-disabled-name")

            def toggle(n):  # off for the middle of the recording, then back on
                if n == 5:
                    open(flag, "w").write("apple-spi-touchpad\n")
                if n == 20:
                    os.remove(flag)

            _, UInput = run_daemon(self.TYPING, "--mute-file", flag, on_read=toggle)
            muted_ui = UInput.made[0]
            clone = self.check_stream(muted_ui)
            self.assertEqual(clone.active, {})
            _, UInput = run_daemon(self.TYPING)
        shown = lambda ui: {v for f in ui.frames for (t, c, v) in f if t == EV_ABS and c == 57 and v >= 0}
        self.assertLess(len(shown(muted_ui)), len(shown(UInput.made[0])))
        self.assertGreater(len(shown(muted_ui)), 0, "never came back after the toggle went on")

    def test_dry_run_neither_grabs_nor_creates_a_clone(self):
        Device, UInput = run_daemon(self.PALMS, "--dry-run")
        self.assertEqual(UInput.made, [])
        self.assertIsNone(Device.grabbed)


class FindTouchpad(unittest.TestCase):
    """At boot palmd can start before applespi creates the touchpad (2026-11-30)."""

    def fake(self, appears_after):
        calls = []

        class Dev:
            def __init__(self, path):
                self.path = path
                self.name, self.phys = ("Apple SPI Touchpad", path.split(":")[1])

            def close(self):
                pass

        def list_devices():
            calls.append(1)
            if len(calls) <= appears_after:
                return []
            return ["clone:palmfilter", "real:applespi/input1"]

        return types.SimpleNamespace(list_devices=list_devices, InputDevice=Dev), calls

    def test_waits_for_a_touchpad_that_appears_late(self):
        evdev, calls = self.fake(appears_after=3)
        with mock.patch.object(daemon.time, "sleep"):
            dev = daemon.find_touchpad(evdev, wait=30)
        self.assertEqual(dev.phys, "applespi/input1", "picked the clone, not the real touchpad")
        self.assertEqual(len(calls), 4)

    def test_gives_up_when_the_wait_runs_out(self):
        evdev, calls = self.fake(appears_after=10**6)
        clock = iter(range(0, 1000))
        with mock.patch.object(daemon.time, "sleep"), \
                mock.patch.object(daemon.time, "monotonic", side_effect=lambda: next(clock)):
            with self.assertRaises(SystemExit) as e:
                daemon.find_touchpad(evdev, wait=5)
        self.assertIn("after waiting 5s", str(e.exception))
        self.assertLess(len(calls), 10)

    def test_without_wait_fails_at_once(self):
        evdev, calls = self.fake(appears_after=1)
        with mock.patch.object(daemon.time, "sleep") as sleep, self.assertRaises(SystemExit):
            daemon.find_touchpad(evdev)
        self.assertEqual(len(calls), 1)
        sleep.assert_not_called()


class ServiceFiles(unittest.TestCase):
    def read(self, name):
        with open(os.path.join(ROOT, "system", name)) as f:
            return f.read()

    def test_service_waits_for_the_touchpad(self):
        execs = [l for l in self.read("palmd.service").splitlines() if l.startswith("ExecStart=")]
        self.assertEqual(len(execs), 1)
        self.assertIn(" --wait ", execs[0])

if __name__ == "__main__":
    unittest.main()
