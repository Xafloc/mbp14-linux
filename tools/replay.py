#!/usr/bin/env python3
"""Score the palm filter against labeled `libinput record` files.

Usage: tools/replay.py [--edge-mm N] [--top-mm N] [--edge-timeout-ms N] [--size N] [--shape-ratio N] FILE...

A file's label comes from its name: "palm" or "finger" in the filename.
Prints each touch, then a summary: palms caught, fingers wrongly dropped,
and how many frames slipped through before a palm was caught.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from palmfilter.filter import PALM, Config  # noqa: E402
from palmfilter.recording import load  # noqa: E402
from palmfilter.replay import replay  # noqa: E402


def label_of(path):
    name = os.path.basename(path).lower()
    if "palm" in name:
        return "palm"
    if "finger" in name:
        return "finger"
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("files", nargs="+")
    ap.add_argument("--edge-mm", type=float, default=Config.edge_mm)
    ap.add_argument("--top-mm", type=float, default=Config.top_mm)
    ap.add_argument("--edge-timeout-ms", type=int, default=Config.edge_timeout_ms)
    ap.add_argument("--size", type=int, default=Config.size_threshold)
    ap.add_argument("--shape-ratio", type=float, default=Config.shape_ratio, help="0 turns it off")
    ap.add_argument("-q", "--quiet", action="store_true", help="summary only")
    args = ap.parse_args(argv)
    cfg = Config(edge_mm=args.edge_mm, top_mm=args.top_mm, edge_timeout_ms=args.edge_timeout_ms, size_threshold=args.size, shape_ratio=args.shape_ratio)

    tally = {"palm": [0, 0], "finger": [0, 0]}  # label -> [caught as palm, total]
    leaks = []
    for path in args.files:
        label = label_of(path)
        for dev in load(path):
            if 53 not in dev.absinfo:
                continue  # not a touchpad (e.g. the keyboard in a joint recording)
            if not args.quiet:
                print(f"== {path} [{dev.name}] label={label}")
                print(f"{'x0':>6} {'y0':>6} {'maj':>5} {'min':>5} {'frames':>6}  verdict  why   leaked held")
            for r in replay(dev, cfg):
                if not args.quiet:
                    print(f"{r.start_x!s:>6} {r.start_y!s:>6} {r.max_major:>5} {r.max_minor:>5} "
                          f"{r.frames:>6}  {r.verdict:<7}  {r.reason:<5} {r.leaked_before_palm:>6} {r.held:>4}")
                if label:
                    tally[label][1] += 1
                    if r.verdict == PALM:
                        tally[label][0] += 1
                        if label == "palm":
                            leaks.append(r.leaked_before_palm)

    pc, pt = tally["palm"]
    fc, ft = tally["finger"]
    print(f"\nPalms caught:            {pc}/{pt}")
    print(f"Fingers wrongly dropped: {fc}/{ft}")
    if leaks:
        print(f"Frames leaked before a palm was caught: max {max(leaks)}, total {sum(leaks)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
