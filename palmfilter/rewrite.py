"""Turn each touchpad frame into the frame the virtual clone should emit.

The filter says which contacts are fingers. This module hides everything
else from the compositor while keeping the event stream valid MT protocol B:

- A finger's slot events pass through unchanged.
- A contact that is pending or a palm is invisible: its events are dropped.
- A contact that turns into a finger after being held (an edge touch that
  moved inward) appears as a fresh touch: new tracking ID plus its full
  current state, so libinput doesn't see a touch with no position.
- A finger that turns into a palm is lifted (tracking ID -1).
- BTN_TOUCH, BTN_TOOL_FINGER..QUINTTAP and ABS_X/ABS_Y are recomputed from
  the visible contacts, so the finger count libinput sees matches the
  contacts it sees. Otherwise a hidden palm next to a finger would read as
  a two-finger touch and break scrolling and tapping.
- Everything else (BTN_LEFT, the physical click) passes through.

Pure: no I/O, so it is tested on synthetic frames and recordings.
"""
from .contacts import ABS_MT_SLOT, ABS_MT_TRACKING_ID, EV_ABS, SlotTracker
from .filter import FINGER, Config, PalmFilter

EV_SYN, EV_KEY = 0, 1
SYN_REPORT = 0
ABS_X, ABS_Y = 0, 1
BTN_TOUCH = 330
BTN_TOOL = {1: 325, 2: 333, 3: 334, 4: 335, 5: 328}  # FINGER, DOUBLETAP, TRIPLETAP, QUADTAP, QUINTTAP
TOOL_CODES = set(BTN_TOOL.values())
MT_FIRST, MT_LAST = 47, 61  # ABS_MT_SLOT .. ABS_MT_TOOL_Y


def _is_mt(etype, code):
    return etype == EV_ABS and MT_FIRST <= code <= MT_LAST


class Rewriter:
    def __init__(self, geometry, config=None):
        self.tracker = SlotTracker()
        self.filter = PalmFilter(geometry, config or Config())
        self.visible = {}  # slot -> tracking_id currently shown on the clone
        self.out_slot = None  # last ABS_MT_SLOT written to the clone
        self.keys = {}  # synthesized key code -> last value written
        self.single = {}  # ABS_X / ABS_Y last written

    def _slot(self, out, slot):
        if self.out_slot != slot:
            out.append((EV_ABS, ABS_MT_SLOT, slot))
            self.out_slot = slot

    def process(self, time_us, events):
        """events: one frame without its SYN_REPORT. Returns (out_events, states).

        out_events excludes SYN_REPORT; the caller writes one if it's non-empty.
        states is the filter's {tracking_id: state} for logging.
        """
        start_slot = self.tracker.slot  # the slot in effect when this frame starts
        live, ended = self.tracker.update(time_us, events)
        states = self.filter.update(time_us, live, ended)
        want = {c.slot: c.tracking_id for c in live if states.get(c.tracking_id) == FINGER}
        out = []

        # Lift what's no longer visible: ended, or became a palm.
        for slot, tid in list(self.visible.items()):
            if want.get(slot) != tid:
                self._slot(out, slot)
                out.append((EV_ABS, ABS_MT_TRACKING_ID, -1))
                del self.visible[slot]

        # Show newly visible contacts with their full current state.
        for slot, tid in want.items():
            if slot not in self.visible:
                self._slot(out, slot)
                out.append((EV_ABS, ABS_MT_TRACKING_ID, tid))
                for code, value in sorted(self.tracker.last.get(slot, {}).items()):
                    if code not in (ABS_MT_SLOT, ABS_MT_TRACKING_ID):
                        out.append((EV_ABS, code, value))
                self.visible[slot] = tid
                fresh = True
            else:
                fresh = False
            # Contacts already visible: pass their slot's events through.
            if not fresh:
                slot_events = self._events_for_slot(events, slot, start_slot)
                if slot_events:
                    self._slot(out, slot)
                    out.extend(slot_events)

        # Everything that isn't multitouch or synthesized passes through.
        for etype, code, value in events:
            if _is_mt(etype, code) or etype == EV_SYN:
                continue
            if etype == EV_KEY and (code == BTN_TOUCH or code in TOOL_CODES):
                continue
            if etype == EV_ABS and code in (ABS_X, ABS_Y):
                continue
            out.append((etype, code, value))

        self._synthesize(out, live)
        return out, states

    @staticmethod
    def _events_for_slot(events, slot, start_slot):
        """The MT events in this frame that belong to `slot`, minus SLOT/TRACKING_ID."""
        cur, picked = start_slot, []
        for etype, code, value in events:
            if etype == EV_ABS and code == ABS_MT_SLOT:
                cur = value
            elif _is_mt(etype, code) and cur == slot and code != ABS_MT_TRACKING_ID:
                picked.append((etype, code, value))
        return picked

    def _synthesize(self, out, live):
        n = len(self.visible)
        keys = {BTN_TOUCH: int(n > 0)}
        for count, code in BTN_TOOL.items():
            keys[code] = int(n == count or (count == 5 and n > 5))
        # Release before press, so libinput never sees two tools down at once.
        for code, value in sorted(keys.items(), key=lambda kv: kv[1]):
            if self.keys.get(code, 0) != value:
                out.append((EV_KEY, code, value))
                self.keys[code] = value
        if self.visible:
            first = min(self.visible)
            c = next(c for c in live if c.slot == first)
            for code, value in ((ABS_X, c.x), (ABS_Y, c.y)):
                if self.single.get(code) != value:
                    out.append((EV_ABS, code, value))
                    self.single[code] = value


__all__ = ["Rewriter"]
