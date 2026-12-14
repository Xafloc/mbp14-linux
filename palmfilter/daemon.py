"""Live palm filter: grab the touchpad, re-emit filtered events through a clone.

    sudo bin/palmd --dry-run            # watch only: log verdicts, touch nothing
    sudo bin/palmd --duration 60        # filter for 60 s, then give the touchpad back
    sudo bin/palmd                      # filter until stopped (Ctrl+C / SIGTERM)

The clone copies the touchpad's name, bus, vendor and product, so the libinput
quirks for "Apple SPI Touchpad" still apply to it as a backstop.

Fail-safe: the grab belongs to this process. If it exits for any reason, the
kernel drops the grab and destroys the clone, and the real touchpad is back.
"""
import argparse
import os
import select
import signal
import sys
import time

from .filter import FINGER, PALM, Config, Geometry
from .recording import AbsInfo, Device
from .rewrite import BTN_TOOL, BTN_TOUCH, EV_KEY, EV_SYN, SYN_REPORT, Rewriter
from .contacts import ABS_MT_SLOT, ABS_MT_TRACKING_ID, EV_ABS

SYN_DROPPED = 3
TOUCHPAD_NAME = "Apple SPI Touchpad"


def log(*args):
    print(time.strftime("%H:%M:%S"), *args, file=sys.stderr, flush=True)


def find_touchpad(evdev, name=TOUCHPAD_NAME, wait=0.0, poll=0.5):
    """Open the real touchpad, never palmd's own clone.

    At boot the service can start before applespi has created the device, so keep
    looking for up to `wait` seconds before giving up.
    """
    deadline = time.monotonic() + wait
    while True:
        for path in evdev.list_devices():
            dev = evdev.InputDevice(path)
            if dev.name == name and dev.phys != "palmfilter":
                return dev
            dev.close()
        if time.monotonic() >= deadline:
            raise SystemExit(f"palmd: no input device named {name!r}"
                             + (f" after waiting {wait:g}s" if wait else ""))
        time.sleep(poll)


def geometry_of(dev, evdev):
    absinfo = {code: AbsInfo(info.min, info.max, info.resolution)
               for code, info in dev.capabilities(absinfo=True).get(evdev.ecodes.EV_ABS, [])}
    return Geometry.from_device(Device(node=dev.path, absinfo=absinfo))


def make_clone(dev, evdev):
    caps = dev.capabilities(absinfo=True)
    caps.pop(evdev.ecodes.EV_SYN, None)
    return evdev.UInput(
        events=caps, name=dev.name, vendor=dev.info.vendor, product=dev.info.product,
        version=dev.info.version, bustype=dev.info.bustype, phys="palmfilter",
        input_props=dev.input_props(),
    )


class Verdicts:
    """Log one line per touch when it lifts: where it started and what it was."""

    def __init__(self, enabled):
        self.enabled, self.seen = enabled, {}

    def update(self, rw, states):
        if not self.enabled:
            return
        for c in rw.tracker.contacts.values():
            st = states.get(c.tracking_id)
            s = self.seen.setdefault(c.tracking_id, {"x": c.start_x, "y": c.start_y, "shown": False, "palm": False})
            if s["x"] is None:
                s["x"], s["y"] = c.start_x, c.start_y
            s["shown"] |= st == FINGER
            s["palm"] |= st == PALM
        live = {c.tracking_id for c in rw.tracker.contacts.values()}
        for tid in [t for t in self.seen if t not in live]:
            s = self.seen.pop(tid)
            verdict = "palm" if s["palm"] or not s["shown"] else "finger"
            why = rw.filter.reason.get(tid, "held" if verdict == "palm" else "")
            log(f"touch {tid}: {verdict:6} {why:5} start x={s['x']} y={s['y']}")


def lift_all(ui, rw):
    """Release every visible contact and synthesized key on the clone."""
    for slot in list(rw.visible):
        ui.write(EV_ABS, ABS_MT_SLOT, slot)
        ui.write(EV_ABS, ABS_MT_TRACKING_ID, -1)
    rw.visible.clear()
    for code in [BTN_TOUCH, *BTN_TOOL.values()]:
        if rw.keys.get(code):
            ui.write(EV_KEY, code, 0)
            rw.keys[code] = 0
    rw.out_slot = None  # the slot written above isn't tracked; make the next frame set it
    ui.syn()


def forget_clone_state(rw):
    """After output was discarded (muted), the clone shows nothing: make the rewriter agree,
    so the next frame shows current fingers as fresh touches with their full state."""
    rw.visible.clear()
    rw.keys.clear()
    rw.single.clear()
    rw.out_slot = None


class MuteFile:
    """Omarchy's touchpad toggle writes this file when the touchpad is switched off
    and deletes it when it's switched on. While it exists, the clone stays silent."""

    def __init__(self, path, interval=0.25):
        self.path, self.interval, self.checked, self.value = path, interval, -1e9, False

    def muted(self):
        if not self.path:
            return False
        now = time.monotonic()
        if now - self.checked >= self.interval:
            self.checked, self.value = now, os.path.exists(self.path)
        return self.value


def main(argv=None):
    ap = argparse.ArgumentParser(prog="palmd", description="Userspace palm filter for the applespi touchpad")
    ap.add_argument("--dry-run", action="store_true", help="don't grab or create a clone; only log verdicts")
    ap.add_argument("--duration", type=float, default=0, help="stop after this many seconds (0 = run until stopped)")
    ap.add_argument("-v", "--verbose", action="store_true", help="log every touch's verdict")
    ap.add_argument("--device", default=TOUCHPAD_NAME, help="input device name")
    ap.add_argument("--wait", type=float, default=0, help="wait up to this many seconds for the touchpad to appear")
    ap.add_argument("--mute-file", help="stay silent while this file exists (Omarchy's touchpad toggle state file)")
    args = ap.parse_args(argv)

    try:
        import evdev
    except ImportError:
        raise SystemExit("palmd: python-evdev is missing (sudo pacman -S python-evdev)")
    if os.geteuid() != 0:
        raise SystemExit("palmd: needs root to read the touchpad and create a uinput device")

    dev = find_touchpad(evdev, args.device, wait=args.wait)
    rw = Rewriter(geometry_of(dev, evdev), Config())
    verdicts = Verdicts(args.verbose or args.dry_run)
    ui = None
    if not args.dry_run:
        ui = make_clone(dev, evdev)
        dev.grab()
    log(f"palmd: {'watching' if args.dry_run else 'filtering'} {dev.path} ({dev.name})"
        + (f" for {args.duration:g}s" if args.duration else ""))

    stop = []
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.append(True))
    deadline = time.monotonic() + args.duration if args.duration else None

    mute, muted = MuteFile(args.mute_file), False
    frame, dropping = [], False
    try:
        while not stop:
            if ui and mute.muted() != muted:
                muted = not muted
                if muted:
                    lift_all(ui, rw)
                log(f"palmd: touchpad switched {'off' if muted else 'on'} by {args.mute_file}")
            timeout = 0.5 if deadline is None else max(0.0, min(0.5, deadline - time.monotonic()))
            if deadline is not None and time.monotonic() >= deadline:
                break
            if not select.select([dev.fd], [], [], timeout)[0]:
                continue
            for ev in dev.read():
                if ev.type == EV_SYN and ev.code == SYN_DROPPED:
                    # The kernel buffer overflowed: state is unknown until the next report.
                    dropping, frame = True, []
                    continue
                if ev.type == EV_SYN and ev.code == SYN_REPORT:
                    if dropping:
                        # Start over: lift everything; contacts already down stay hidden until they lift.
                        if ui:
                            lift_all(ui, rw)
                        rw = Rewriter(rw.filter.geo, rw.filter.cfg)
                        dropping, frame = False, []
                        log("palmd: events dropped by the kernel; resynced")
                        continue
                    t_us = ev.sec * 1_000_000 + ev.usec
                    out, states = rw.process(t_us, frame)
                    frame = []
                    verdicts.update(rw, states)
                    if muted:
                        forget_clone_state(rw)
                    elif ui and out:
                        for etype, code, value in out:
                            ui.write(etype, code, value)
                        ui.syn()
                elif not dropping:
                    frame.append((ev.type, ev.code, ev.value))
    finally:
        if ui:
            try:
                lift_all(ui, rw)
            finally:
                try:
                    dev.ungrab()
                except OSError:
                    pass
                ui.close()
        dev.close()
        log("palmd: stopped; the touchpad is back to normal")
    return 0


if __name__ == "__main__":
    sys.exit(main())
