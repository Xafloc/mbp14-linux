import glob
import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

from palmfilter.contacts import (  # noqa: E402
    ABS_MT_POSITION_X, ABS_MT_POSITION_Y, ABS_MT_SLOT, ABS_MT_TOUCH_MAJOR,
    ABS_MT_TOUCH_MINOR, ABS_MT_TRACKING_ID, EV_ABS,
)
from palmfilter.filter import Geometry  # noqa: E402
from palmfilter.recording import load  # noqa: E402
from palmfilter.rewrite import BTN_TOOL, BTN_TOUCH, EV_KEY, Rewriter  # noqa: E402

GEO = Geometry(x_min=-6243, x_max=6749, x_res=96, y_min=-170, y_res=94)
TOOL_TO_COUNT = {code: n for n, code in BTN_TOOL.items()}
BTN_LEFT = 272


def a(code, value):
    return (EV_ABS, code, value)


def touch(slot, tid, x, y, major=350, minor=650):
    return [a(ABS_MT_SLOT, slot), a(ABS_MT_TRACKING_ID, tid), a(ABS_MT_POSITION_X, x),
            a(ABS_MT_POSITION_Y, y), a(ABS_MT_TOUCH_MAJOR, major), a(ABS_MT_TOUCH_MINOR, minor)]


def keys(n):
    """The BTN_TOUCH/BTN_TOOL_* a real device sends for n contacts."""
    ev = [(EV_KEY, BTN_TOUCH, int(n > 0))]
    ev += [(EV_KEY, code, int(count == n)) for count, code in BTN_TOOL.items()]
    return ev


class CloneState:
    """What a kernel/libinput would track from the clone's stream, with validity checks."""

    def __init__(self, test):
        self.t, self.slot, self.active, self.keys = test, 0, {}, {}

    def apply(self, events):
        for etype, code, value in events:
            if etype == EV_ABS and code == ABS_MT_SLOT:
                self.slot = value
            elif etype == EV_ABS and code == ABS_MT_TRACKING_ID:
                if value < 0:
                    self.t.assertIn(self.slot, self.active, "lifted a slot that had no touch")
                    del self.active[self.slot]
                else:
                    self.t.assertNotIn(self.slot, self.active, "new touch on an occupied slot")
                    self.active[self.slot] = value
            elif etype == EV_ABS and 48 <= code <= 61:
                self.t.assertIn(self.slot, self.active, f"MT event {code} for a slot with no touch")
            elif etype == EV_KEY:
                self.keys[code] = value
        n = len(self.active)
        self.t.assertEqual(self.keys.get(BTN_TOUCH, 0), int(n > 0), "BTN_TOUCH disagrees with contacts")
        down = [TOOL_TO_COUNT[c] for c, v in self.keys.items() if c in TOOL_TO_COUNT and v]
        self.t.assertEqual(down, [min(n, 5)] if n else [], "BTN_TOOL_* disagrees with contacts")


def run(test, frames):
    rw, clone, outs = Rewriter(GEO), CloneState(test), []
    for t_ms, ev in frames:
        out, _ = rw.process(t_ms * 1000, ev)
        clone.apply(out)
        outs.append(out)
    return outs, clone


class Rewrite(unittest.TestCase):
    def test_finger_passes_through(self):
        outs, clone = run(self, [(0, touch(0, 5, 1000, 4000) + keys(1)),
                                 (8, [a(ABS_MT_SLOT, 0), a(ABS_MT_POSITION_X, 1010), a(0, 1010)])])
        self.assertEqual(clone.active, {0: 5})
        self.assertIn(a(ABS_MT_POSITION_X, 1010), outs[1])

    def test_palm_is_invisible(self):
        outs, clone = run(self, [(0, touch(0, 5, 1000, 4000, major=2000, minor=800) + keys(1))])
        self.assertEqual(clone.active, {})
        self.assertNotIn(a(ABS_MT_TRACKING_ID, 5), outs[0])

    def test_finger_with_hidden_palm_counts_as_one_finger(self):
        frames = [(0, touch(0, 5, 1000, 4000) + touch(1, 6, 3000, 4000, major=2000, minor=800) + keys(2))]
        _, clone = run(self, frames)
        self.assertEqual(clone.active, {0: 5})
        self.assertEqual(clone.keys[BTN_TOOL[1]], 1)
        self.assertEqual(clone.keys.get(BTN_TOOL[2], 0), 0)

    def test_finger_that_becomes_palm_is_lifted(self):
        frames = [(0, touch(0, 5, 1000, 4000) + keys(1)),
                  (8, [a(ABS_MT_SLOT, 0), a(ABS_MT_TOUCH_MAJOR, 2000)])]
        outs, clone = run(self, frames)
        self.assertEqual(clone.active, {})
        self.assertIn(a(ABS_MT_TRACKING_ID, -1), outs[1])

    def test_edge_touch_moving_inward_appears_with_its_position(self):
        frames = [(0, touch(0, 5, -6200, 4000) + keys(1)),
                  (50, [a(ABS_MT_SLOT, 0), a(ABS_MT_POSITION_X, -4000)])]
        outs, clone = run(self, frames)
        self.assertEqual(outs[0], [])  # held: nothing reaches the compositor
        self.assertEqual(clone.active, {0: 5})
        self.assertIn(a(ABS_MT_POSITION_X, -4000), outs[1])
        self.assertIn(a(ABS_MT_POSITION_Y, 4000), outs[1])  # unchanged, but resent for the new touch

    def test_physical_click_passes_through(self):
        outs, _ = run(self, [(0, touch(0, 5, -6200, 4000, major=2000, minor=800) + keys(1) + [(EV_KEY, BTN_LEFT, 1)])])
        self.assertIn((EV_KEY, BTN_LEFT, 1), outs[0])


class Recordings(unittest.TestCase):
    """Every recording, rewritten, must stay a valid MT stream frame by frame."""

    def test_all_recordings_rewrite_to_valid_streams(self):
        files = sorted(glob.glob(os.path.join(ROOT, "recordings", "*.yml")))
        self.assertGreaterEqual(len(files), 5)
        for path in files:
            with self.subTest(os.path.basename(path)):
                (tp,) = [d for d in load(path) if ABS_MT_POSITION_X in d.absinfo]
                rw, clone = Rewriter(Geometry.from_device(tp)), CloneState(self)
                for t, ev in tp.frames:
                    out, _ = rw.process(t, ev)
                    clone.apply(out)

    def test_finger_recording_comes_through_whole(self):
        (tp,) = load(os.path.join(ROOT, "recordings", "2026-11-28-finger.yml"))
        rw, shown = Rewriter(Geometry.from_device(tp)), set()
        for t, ev in tp.frames:
            out, _ = rw.process(t, ev)
            shown |= {v for ty, c, v in out if ty == EV_ABS and c == ABS_MT_TRACKING_ID and v >= 0}
        self.assertEqual(len(shown), 36)


if __name__ == "__main__":
    unittest.main()
