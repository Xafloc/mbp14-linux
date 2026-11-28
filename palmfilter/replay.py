"""Run the filter over a recording and score each touch."""
from dataclasses import dataclass

from .contacts import SlotTracker
from .filter import FINGER, PALM, PENDING, Config, Geometry, PalmFilter


@dataclass
class TouchResult:
    tracking_id: int
    start_x: int
    start_y: int
    max_major: int
    max_minor: int
    frames: int
    verdict: str  # FINGER or PALM: what it ended as
    reason: str  # why it became a palm, or ""
    forwarded: int  # frames passed through as a finger
    held: int  # frames held back while pending
    leaked_before_palm: int  # frames forwarded before it was caught (palms)


def replay(device, config=None):
    """Return a TouchResult per touch in the device's frames."""
    tracker = SlotTracker()
    filt = PalmFilter(Geometry.from_device(device), config or Config())
    counts, results = {}, []

    def finish(c):
        n = counts.pop(c.tracking_id)
        # A contact that lifted while still pending was never forwarded: it was dropped.
        dropped = n["palm"] or n[FINGER] == 0
        verdict = PALM if dropped else FINGER
        reason = filt.reason.get(c.tracking_id) or ("held" if dropped else "")
        results.append(TouchResult(
            c.tracking_id, c.start_x, c.start_y, c.max_major, c.max_minor, c.frames,
            verdict, reason, n[FINGER], n[PENDING],
            n["leak"] if n["palm"] else 0,
        ))

    for time_us, events in device.frames:
        live, ended = tracker.update(time_us, events)
        for c in ended:
            finish(c)
        states = filt.update(time_us, live, ended)
        for tid, st in states.items():
            n = counts.setdefault(tid, {FINGER: 0, PENDING: 0, "palm": False, "leak": 0})
            if st == PALM:
                if not n["palm"]:
                    n["leak"] = n[FINGER]
                n["palm"] = True
            else:
                n[st] += 1
    for c in list(tracker.contacts.values()):
        if c.tracking_id in counts:
            finish(c)
    return results
