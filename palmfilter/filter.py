"""Decide, frame by frame, which contacts are palms.

Each live contact is in one of three states:

  FINGER   forwarded to the compositor.
  PENDING  held back while the filter decides (it started in an edge zone).
  PALM     suppressed until it lifts. Palm is sticky: a palm that shrinks is
           still a palm, as in libinput.

The decision only uses what has been seen so far, so it can run live.
"""
from dataclasses import dataclass

from .contacts import ABS_MT_POSITION_X

FINGER, PENDING, PALM = "finger", "pending", "palm"


@dataclass
class Config:
    edge_mm: float = 8.0  # outer zone on the left and right edges
    edge_timeout_ms: int = 200  # time an edge contact has to move out before it's a palm
    size_threshold: int = 800  # touch major or minor above this is a palm


@dataclass
class Geometry:
    x_min: int
    x_max: int
    x_res: int  # units per mm

    @classmethod
    def from_device(cls, device):
        a = device.absinfo[ABS_MT_POSITION_X]
        return cls(a.minimum, a.maximum, a.resolution or 1)


class PalmFilter:
    def __init__(self, geometry, config=None):
        self.geo = geometry
        self.cfg = config or Config()
        self.state = {}  # tracking_id -> state
        self.reason = {}  # tracking_id -> why it became a palm

    def _in_edge(self, x):
        zone = self.cfg.edge_mm * self.geo.x_res
        return x < self.geo.x_min + zone or x > self.geo.x_max - zone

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
            st = self.state.get(tid)
            if st is None:
                st = PENDING if self._in_edge(c.start_x) else FINGER
                self.state[tid] = st
            if st != PALM and (c.major > self.cfg.size_threshold or c.minor > self.cfg.size_threshold):
                self._palm(c, "size")
            elif st == PENDING:
                if not self._in_edge(c.x):
                    self.state[tid] = FINGER
                elif time_us - c.start_us >= self.cfg.edge_timeout_ms * 1000:
                    self._palm(c, "edge")
            out[tid] = self.state[tid]
        return out
