#!/usr/bin/env python3
"""Per-touch summary of a `libinput record` file.

Usage: touch-stats.py recording.yml [more.yml ...]
Prints, per touch: max touch major/minor, max width major, first X/Y, frames.
Use it to compare palm and finger recordings when tuning thresholds.
"""
import re
import sys

EV = re.compile(r"\[\s*\d+,\s*\d+,\s*3,\s*(\d+),\s*(-?\d+)\]")
SLOT, TMAJ, TMIN, WMAJ, X, Y, TID = 47, 48, 49, 50, 53, 54, 57


def touches(path):
    slot, cur, done = 0, {}, []
    for line in open(path):
        m = EV.search(line)
        if not m:
            continue
        code, val = int(m.group(1)), int(m.group(2))
        if code == SLOT:
            slot = val
        elif code == TID:
            if val < 0:
                if slot in cur:
                    done.append(cur.pop(slot))
            else:
                cur[slot] = {"tmaj": 0, "tmin": 0, "wmaj": 0, "x": None, "y": None, "n": 0}
        elif slot in cur:
            t = cur[slot]
            t["n"] += 1
            if code == TMAJ: t["tmaj"] = max(t["tmaj"], val)
            elif code == TMIN: t["tmin"] = max(t["tmin"], val)
            elif code == WMAJ: t["wmaj"] = max(t["wmaj"], val)
            elif code == X and t["x"] is None: t["x"] = val
            elif code == Y and t["y"] is None: t["y"] = val
    return done + list(cur.values())


for path in sys.argv[1:]:
    print(f"== {path}")
    print(f"{'tmaj':>6} {'tmin':>6} {'wmaj':>6} {'x0':>6} {'y0':>6} {'frames':>6}")
    for t in touches(path):
        print(f"{t['tmaj']:>6} {t['tmin']:>6} {t['wmaj']:>6} {t['x']!s:>6} {t['y']!s:>6} {t['n']:>6}")
