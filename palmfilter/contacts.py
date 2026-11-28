"""Track multitouch contacts (protocol B slots) frame by frame."""
from dataclasses import dataclass

EV_ABS = 3
ABS_MT_SLOT = 47
ABS_MT_TOUCH_MAJOR = 48
ABS_MT_TOUCH_MINOR = 49
ABS_MT_POSITION_X = 53
ABS_MT_POSITION_Y = 54
ABS_MT_TRACKING_ID = 57


@dataclass
class Contact:
    tracking_id: int
    slot: int
    start_us: int
    x: int = 0
    y: int = 0
    major: int = 0
    minor: int = 0
    start_x: int = None
    start_y: int = None
    max_major: int = 0
    max_minor: int = 0
    frames: int = 0
    pos_known: bool = False  # False until the slot has reported a position for this contact


class SlotTracker:
    """Feed it one frame at a time; it keeps the state of every live contact."""

    def __init__(self):
        self.slot = 0
        self.contacts = {}  # slot -> Contact
        # The kernel only sends a slot's value when it changes, so a new contact
        # starts from whatever that slot last reported.
        self.last = {}  # slot -> {code: value}

    def update(self, time_us, events):
        """Apply one frame. Returns (live contacts, contacts that ended this frame)."""
        ended, touched = [], set()
        for etype, code, value in events:
            if etype != EV_ABS:
                continue
            if code == ABS_MT_SLOT:
                self.slot = value
            elif code == ABS_MT_TRACKING_ID:
                if value < 0:
                    if self.slot in self.contacts:
                        ended.append(self.contacts.pop(self.slot))
                else:
                    c = Contact(value, self.slot, time_us)
                    prev = self.last.get(self.slot, {})
                    c.x = prev.get(ABS_MT_POSITION_X, 0)
                    c.y = prev.get(ABS_MT_POSITION_Y, 0)
                    # A slot that never reported a position has nothing to inherit:
                    # wait for the first X instead of trusting the kernel's initial 0.
                    c.pos_known = ABS_MT_POSITION_X in prev
                    c.major = c.max_major = prev.get(ABS_MT_TOUCH_MAJOR, 0)
                    c.minor = c.max_minor = prev.get(ABS_MT_TOUCH_MINOR, 0)
                    self.contacts[self.slot] = c
                    touched.add(self.slot)
            else:
                self.last.setdefault(self.slot, {})[code] = value
                if self.slot not in self.contacts:
                    continue
                c = self.contacts[self.slot]
                touched.add(self.slot)
                if code == ABS_MT_POSITION_X:
                    c.x = value
                    c.pos_known = True
                elif code == ABS_MT_POSITION_Y:
                    c.y = value
                elif code == ABS_MT_TOUCH_MAJOR:
                    c.major = value
                    c.max_major = max(c.max_major, value)
                elif code == ABS_MT_TOUCH_MINOR:
                    c.minor = value
                    c.max_minor = max(c.max_minor, value)
        for c in self.contacts.values():
            if c.start_x is None and c.pos_known:
                c.start_x, c.start_y = c.x, c.y
            c.frames += 1
        return list(self.contacts.values()), ended
