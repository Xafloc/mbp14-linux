import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

from palmfilter.contacts import (  # noqa: E402
    ABS_MT_POSITION_X, ABS_MT_POSITION_Y, ABS_MT_SLOT, ABS_MT_TOUCH_MAJOR,
    ABS_MT_TOUCH_MINOR, ABS_MT_TRACKING_ID, EV_ABS, SlotTracker,
)
from palmfilter.filter import FINGER, PALM, PENDING, Config, Geometry, PalmFilter  # noqa: E402
from palmfilter.recording import AbsInfo, Device, load, parse  # noqa: E402
from palmfilter.replay import replay  # noqa: E402

GEO = Geometry(x_min=-6243, x_max=6749, x_res=96, y_min=-170, y_res=94)  # this touchpad
MS = 1000


def abs_(code, value):
    return (EV_ABS, code, value)


def down(tid, x, y, major=350, minor=650, slot=0):
    return [abs_(ABS_MT_SLOT, slot), abs_(ABS_MT_TRACKING_ID, tid), abs_(ABS_MT_POSITION_X, x),
            abs_(ABS_MT_POSITION_Y, y), abs_(ABS_MT_TOUCH_MAJOR, major), abs_(ABS_MT_TOUCH_MINOR, minor)]


def move(x=None, major=None, slot=0):
    ev = [abs_(ABS_MT_SLOT, slot)]
    if x is not None:
        ev.append(abs_(ABS_MT_POSITION_X, x))
    if major is not None:
        ev.append(abs_(ABS_MT_TOUCH_MAJOR, major))
    return ev


def up(slot=0):
    return [abs_(ABS_MT_SLOT, slot), abs_(ABS_MT_TRACKING_ID, -1)]


def run(frames, config=None):
    """frames: [(time_ms, events)] -> list of {tid: state}, one per frame."""
    tracker, filt, out = SlotTracker(), PalmFilter(GEO, config), []
    for t, ev in frames:
        live, ended = tracker.update(t * MS, ev)
        out.append(filt.update(t * MS, live, ended))
    return out


def device(frames):
    d = Device(node="/dev/input/test", absinfo={ABS_MT_POSITION_X: AbsInfo(GEO.x_min, GEO.x_max, GEO.x_res)})
    d.frames = [(t * MS, ev) for t, ev in frames]
    return d


class FilterRules(unittest.TestCase):
    def test_finger_in_the_middle_is_forwarded(self):
        states = run([(0, down(1, 1000, 4000)), (10, move(x=1100)), (20, up())])
        self.assertEqual(states[0][1], FINGER)
        self.assertEqual(states[1][1], FINGER)

    def test_edge_contact_that_stays_becomes_palm(self):
        states = run([(0, down(1, -6200, 4000)), (100, move(x=-6190)), (250, move(x=-6180))])
        self.assertEqual(states[0][1], PENDING)
        self.assertEqual(states[1][1], PENDING)
        self.assertEqual(states[2][1], PALM)

    def test_edge_contact_that_moves_in_quickly_is_a_finger(self):
        states = run([(0, down(1, -6200, 4000)), (50, move(x=-5000))])
        self.assertEqual(states[0][1], PENDING)
        self.assertEqual(states[1][1], FINGER)

    def test_thumb_brush_at_the_top_edge_is_held_and_dropped(self):
        states = run([(0, down(1, 3000, 0)), (250, move(x=3010))])
        self.assertEqual(states[0][1], PENDING)
        self.assertEqual(states[1][1], PALM)

    def test_finger_dragging_down_from_the_top_edge_is_a_finger(self):
        y = [abs_(ABS_MT_SLOT, 0), abs_(ABS_MT_POSITION_Y, 1500)]
        states = run([(0, down(1, 3000, 0)), (60, y)])
        self.assertEqual(states[1][1], FINGER)

    def test_top_zone_can_be_turned_off(self):
        states = run([(0, down(1, 3000, 0))], Config(top_mm=0))
        self.assertEqual(states[0][1], FINGER)

    def test_size_over_threshold_is_palm_and_stays_palm(self):
        states = run([(0, down(1, 1000, 4000)), (10, move(major=900)), (20, move(major=300))])
        self.assertEqual(states[0][1], FINGER)
        self.assertEqual(states[1][1], PALM)
        self.assertEqual(states[2][1], PALM)

    def test_elongated_contact_is_a_palm_on_its_first_frame(self):
        # A palm lands as major 2-3x minor, well before it's big enough for the size rule.
        states = run([(0, down(1, 1000, 4000, major=526, minor=242))])
        self.assertEqual(states[0][1], PALM)

    def test_fingertip_shape_is_not_a_palm(self):
        states = run([(0, down(1, 1000, 4000, major=330, minor=454))])
        self.assertEqual(states[0][1], FINGER)

    def test_tiny_noisy_contact_is_not_judged_by_shape(self):
        # A fingertip lifting off reached 62/42 (ratio 1.48) in a recording.
        states = run([(0, down(1, 1000, 4000, major=90, minor=40))])
        self.assertEqual(states[0][1], FINGER)

    def test_threshold_is_configurable(self):
        states = run([(0, down(1, 1000, 4000, major=700))], Config(size_threshold=600))
        self.assertEqual(states[0][1], PALM)

    def test_palm_does_not_affect_another_finger(self):
        frames = [(0, down(1, 6700, 4000, slot=0)), (5, down(2, 1000, 4000, slot=1)), (300, move(x=1200, slot=1))]
        states = run(frames)
        self.assertEqual(states[-1][1], PALM)
        self.assertEqual(states[-1][2], FINGER)


class SlotTracking(unittest.TestCase):
    def test_new_contact_inherits_unchanged_slot_values(self):
        # The kernel doesn't resend X when a new touch lands where the last one lifted.
        t = SlotTracker()
        t.update(0, down(1, -6240, 4000))
        t.update(10, up())
        live, _ = t.update(20, [abs_(ABS_MT_SLOT, 0), abs_(ABS_MT_TRACKING_ID, 2)])
        self.assertEqual(live[0].start_x, -6240)

    def test_contact_without_a_position_waits_for_one(self):
        # A never-used slot: the first frame has no X, the real one (the edge) comes next.
        frames = [(0, [abs_(ABS_MT_SLOT, 1), abs_(ABS_MT_TRACKING_ID, 7), abs_(ABS_MT_POSITION_Y, 3300)]),
                  (7, [abs_(ABS_MT_SLOT, 1), abs_(ABS_MT_POSITION_X, -6239)]),
                  (250, [abs_(ABS_MT_SLOT, 1), abs_(ABS_MT_POSITION_Y, 3310)])]
        states = run(frames)
        self.assertEqual([s[7] for s in states], [PENDING, PENDING, PALM])

    def test_ended_contacts_are_reported(self):
        t = SlotTracker()
        t.update(0, down(1, 0, 0))
        live, ended = t.update(10, up())
        self.assertEqual(live, [])
        self.assertEqual(ended[0].tracking_id, 1)


class Replay(unittest.TestCase):
    def test_edge_tap_lifted_while_pending_counts_as_dropped(self):
        results = replay(device([(0, down(1, -6200, 4000)), (50, up())]))
        self.assertEqual(results[0].verdict, PALM)
        self.assertEqual(results[0].reason, "held")

    def test_late_palm_reports_leaked_frames(self):
        results = replay(device([(0, down(1, 0, 4000)), (10, move(x=10)), (20, move(major=1000))]))
        self.assertEqual(results[0].verdict, PALM)
        self.assertEqual(results[0].leaked_before_palm, 2)


class Recording(unittest.TestCase):
    SAMPLE = """\
devices:
- node: /dev/input/event5
  evdev:
    name: "Apple SPI Touchpad"
    absinfo:
      53: [-6243, 6749, 0, 0, 96]
    properties: [0, 2]
  events:
  - evdev:
    - [  0,      0,   3,  57,     264] # EV_ABS / ABS_MT_TRACKING_ID
    - [  0,      0,   3,  53,    -972] # EV_ABS / ABS_MT_POSITION_X
    - [  0,      0,   0,   0,       0] # SYN_REPORT
  - evdev:
    - [  0,    824,   3,  53,    -953] # EV_ABS / ABS_MT_POSITION_X
    - [  0,    824,   0,   0,       0] # SYN_REPORT
"""

    def test_parses_device_absinfo_and_frames(self):
        (dev,) = parse(self.SAMPLE.splitlines(keepends=True))
        self.assertEqual(dev.name, "Apple SPI Touchpad")
        self.assertEqual(dev.absinfo[53].resolution, 96)
        self.assertEqual([t for t, _ in dev.frames], [0, 824])
        self.assertEqual(dev.frames[1][1], [(3, 53, -953)])


class Recordings(unittest.TestCase):
    """Regression check on the committed recordings."""

    def score(self, name):
        (dev,) = load(os.path.join(ROOT, "recordings", name))
        return replay(dev)

    def test_no_finger_is_dropped(self):
        results = self.score("2026-11-28-finger.yml")
        self.assertEqual(len(results), 36)
        self.assertEqual([r for r in results if r.verdict == PALM], [])

    def test_typing_brushes_are_dropped(self):
        # Touchpad-only recording of normal typing: everything but one deliberate
        # pointer move (and one border case) should be dropped.
        results = self.score("2026-11-28-typing-mixed.yml")
        forwarded = [r for r in results if r.verdict != PALM]
        self.assertEqual(len(results), 87)
        self.assertLessEqual(len(forwarded), 2)

    def test_typing_with_touchpad_use(self):
        # Touchpad + keyboard: typing with deliberate pointer use in between. Every
        # forwarded touch was a deliberate move; every brush was at an edge.
        devs = load(os.path.join(ROOT, "recordings", "2026-11-28-typing-kbd.yml"))
        self.assertEqual(len(devs), 3)
        (tp,) = [d for d in devs if ABS_MT_POSITION_X in d.absinfo]
        forwarded = [r for r in replay(tp) if r.verdict != PALM]
        self.assertLessEqual(len(forwarded), 22)
        self.assertTrue(all(GEO.x_min + 768 < r.start_x < GEO.x_max - 768 for r in forwarded))

    def test_midpad_palms_are_caught_on_landing(self):
        results = self.score("2026-11-28-palm-midpad.yml")
        palms = [r for r in results if r.verdict == PALM]
        self.assertGreaterEqual(len(palms), 20)
        self.assertGreaterEqual(sum(1 for r in palms if r.leaked_before_palm == 0), 18)

    def test_palms_are_caught_without_leaking(self):
        results = self.score("2026-11-28-palm.yml")
        palms = [r for r in results if r.verdict == PALM]
        self.assertGreaterEqual(len(palms), 6)
        self.assertEqual(sum(r.leaked_before_palm for r in palms), 0)


if __name__ == "__main__":
    unittest.main()
