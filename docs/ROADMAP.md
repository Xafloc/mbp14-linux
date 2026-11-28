# Roadmap

## 1. Tune libinput quirks — done 2026-11-28
Edge palm detection enabled (`ModelAppleTouchpad=0` overrides the stock applespi section), size threshold 1600 → 800.
Next: confirm it holds up in daily use, and record more data (thumbs, firm presses,
typing sessions) to check the threshold.

## 2. Userspace palm filter (next)
A daemon that grabs the real touchpad (`EVIOCGRAB`) and re-emits filtered events
through a `uinput` clone, so the compositor only sees the clone.

- Prototype in Python (`python-evdev`), port to C/Rust only if latency matters.
- Use more signals than libinput: contact size and ellipse ratio, start position
  (edges and bottom), staying still while another finger moves, landing shortly
  after a keypress (needs keyboard events too), and how fast the contact grows.
- Replay `recordings/*.yml` through the filter offline so tuning is repeatable.
- Ship as a systemd service. If it dies, the grab drops and the real touchpad
  works as normal.

## 3. Toward macOS-quality rejection
- **Trained classifier.** Use the step 2 daemon to log labeled touches, train a
  small model (e.g. a gradient-boosted tree on per-frame features), and run it
  inside the daemon. This is realistic and is where step 2 naturally leads.
- **Richer sensor data.** Investigate whether this touchpad can report a full
  image of the surface rather than parsed contacts (study `applespi`, compare
  `bcm5974` and the Magic Trackpad drivers, and see how macOS talks to it).
  This is a research project and may not pay off.
- **Upstream.** Contribute the quirks to libinput (propose dropping `ModelAppleTouchpad`
  from the stock applespi section, or exempting it from the edge-palm opt-out, with recordings as evidence) and any driver fixes to the kernel.
