"""Decide, frame by frame, which contacts are palms.

Each live contact is in one of three states:

  FINGER   forwarded to the compositor.
  PENDING  held back while the filter decides (it started in an edge zone).
  PALM     suppressed until it lifts. Palm is sticky: a palm that shrinks is
           still a palm, as in libinput.

The decision only uses what has been seen so far, so it can run live.
"""
from dataclasses import dataclass

from .contacts import ABS_MT_POSITION_X, ABS_MT_POSITION_Y

FINGER, PENDING, PALM = "finger", "pending", "palm"


@dataclass
class Config:
    edge_mm: float = 8.0  # outer zone on the left and right edges
    top_mm: float = 5.0  # zone along the top edge, next to the space bar (0 turns it off)
    edge_timeout_ms: int = 200  # time an edge contact has to move out before it's a palm
    size_threshold: int = 800  # touch major or minor above this is a palm
    # On applespi a fingertip reports major < minor; a palm's major is 2-3x its minor
    # from its first frame, long before it grows past size_threshold. 0 turns it off.
    # Tiny contacts (a fingertip touching down or lifting off) are noisy and reach
    # 1.48, so the rule only applies once major is at least shape_min_major.
    shape_ratio: float = 1.6
    shape_min_major: int = 100


@dataclass
class Geometry:
    x_min: int
    x_max: int
    x_res: int  # units per mm
    y_min: int = 0
    y_res: int = 1

    @classmethod
    def from_device(cls, device):
        a = device.absinfo[ABS_MT_POSITION_X]
        b = device.absinfo.get(ABS_MT_POSITION_Y)
        return cls(a.minimum, a.maximum, a.resolution or 1,
                   b.minimum if b else 0, (b.resolution or 1) if b else 1)


class PalmFilter:
    def __init__(self, geometry, config=None):
        self.geo = geometry
        self.cfg = config or Config()
        self.state = {}  # tracking_id -> state
        self.reason = {}  # tracking_id -> why it became a palm

    def _in_edge(self, x, y):
        zone = self.cfg.edge_mm * self.geo.x_res
        if x < self.geo.x_min + zone or x > self.geo.x_max - zone:
            return True
        return y < self.geo.y_min + self.cfg.top_mm * self.geo.y_res

    def _palm(self, c, why):
        self.state[c.tracking_id] = PALM
        self.reason[c.tracking_id] = why

    def update(self, time_us, contacts, ended=()):
        """Classify every live contact. Returns {tracking_id: state}."""
        for c in ended:
            self.state.pop(c.tracking_id, None)
        out = {}
        for c in contacts:
            tid = c.tracking_id
            if c.start_x is None:
                out[tid] = PENDING  # position not reported yet: don't guess
                continue
            st = self.state.get(tid)
            if st is None:
                st = PENDING if self._in_edge(c.start_x, c.start_y) else FINGER
                self.state[tid] = st
            if st != PALM and (c.major > self.cfg.size_threshold or c.minor > self.cfg.size_threshold):
                self._palm(c, "size")
            elif (st != PALM and self.cfg.shape_ratio and c.major >= self.cfg.shape_min_major
                  and c.major > self.cfg.shape_ratio * c.minor):
                self._palm(c, "shape")
            elif st == PENDING:
                if not self._in_edge(c.x, c.y):
                    self.state[tid] = FINGER
                elif time_us - c.start_us >= self.cfg.edge_timeout_ms * 1000:
                    self._palm(c, "edge")
            out[tid] = self.state[tid]
        return out
