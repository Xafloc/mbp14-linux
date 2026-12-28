# mbp14-linux — Priority Roadmap

last checked 2026-12-28

> What to work on next, and why. Start each session by reading this + `gh issue list`. This file captures the WHY and ORDER; GitHub Issues capture the WHAT and STATUS.

## Current Priority Tiers

- **Tier 1 — now:**
  - Replacement battery (installed 2026-12-15): UPower drop-in installed (acts at 7%, DEC-007); hibernate on battery verified 2026-12-16. Left: re-read `charge_full` when the status says `Full`. On 2026-12-28 it still read 4862000 at a displayed 100%, but the pack was still drawing ~2.4 A.
  - Thunderbolt 3 resume (#14): after a lid-close suspend the TB3 bridges stay in D3cold, so the screen stays black for ~2 minutes and USB-C USB is gone until reboot. Still happens on 7.3.6 (2026-12-28). Tried and rejected: remove/rescan hook, `d3cold_allowed=0`, `pcie_port_pm=off`, `acpi_osi=!Darwin`; `s2idle` + `tb_ar_shim` works but draws ~4 W asleep. Next: unload the `thunderbolt` module around sleep, which another 14,1 owner reports gives a 0.7 s wake.
  - palmd boot race: on 2026-11-30 it started before the touchpad existed, hit the start limit and stayed off for four days. Fixed in v0.6.0 (`palmd --wait 30`); good on the 2026-12-14 10:24, 2026-12-16 18:41 and 2026-12-28 boots, keep watching.
- **Tier 2 — next:**
  - Palm rejection step 3: upstreaming the quirks to libinput. The trained classifier is optional: the verbose-logging trial (2026-11-28 to 2026-12-14) found no problems and the owner finds palmd works well.
  - Speakers (#11): after every kernel update, boot it and run `bin/cs8409-build` + `sudo bin/cs8409-install` again, then check stereo by ear (the slot order changed between 7.2.15 and 7.3.11). Working on 7.3.11 since 2026-12-28 (#18); drop `patches/cs8409-jack-list.patch` once upstream merges a fix. Speaker processing is in (`system/52-mbp14-speaker-dsp.conf`); gather feedback from other 14,1 owners, then consider offering it to Omarchy as a speaker tuning (`omarchy-audio-tuning` ships none for Macs).
  - Wifi boot wedge: `mbp14-wifi-boot.service` (merged in v0.7.0, installed) removes and rescans the BCM4350 when it fails to probe at boot. Not yet tested by a wedged boot; confirm on the next one (`journalctl -b -u mbp14-wifi-boot`).
- **Tier 3 — later:**
  - Battery: on the next deep discharge, check whether the gauge still shuts off around 4%; if it has recalibrated, the 7% action can come down.
  - Richer sensor data research (step 3, below).

## Palm rejection

### 1. Tune libinput quirks — done 2026-11-28
Edge palm detection enabled (`ModelAppleTouchpad=0` overrides the stock applespi section), size threshold 1600 → 800.
Next: confirm it holds up in daily use, and record more data (thumbs, firm presses,
typing sessions) to check the threshold.

### 2. Userspace palm filter — done 2026-11-28
Issues #3–#6 (milestone "Palm rejection"). Stage A (offline replay harness and baseline
filter, #3) done 2026-11-28: 6/7 palms caught, 0/36 fingers dropped. Stage B (recordings, #4) done 2026-11-28: typing
with and without the keyboard, and mid-pad palms; added top-zone and shape rules. Stage C (live daemon,
#5) and D (systemd service, udev integration rule, Omarchy toggle, #6) done 2026-11-28; installed
and running as `palmd.service`.

A daemon that grabs the real touchpad (`EVIOCGRAB`) and re-emits filtered events
through a `uinput` clone, so the compositor only sees the clone.

- Prototype in Python (`python-evdev`), port to C/Rust only if latency matters.
- Use more signals than libinput: contact size and ellipse ratio, start position
  (edges and bottom), staying still while another finger moves, landing shortly
  after a keypress (needs keyboard events too), and how fast the contact grows.
- Replay `recordings/*.yml` through the filter offline so tuning is repeatable.
- Ship as a systemd service. If it dies, the grab drops and the real touchpad
  works as normal.

### 3. Toward macOS-quality rejection
- **Trained classifier.** Use the step 2 daemon to log labeled touches, train a
  small model (e.g. a gradient-boosted tree on per-frame features), and run it
  inside the daemon. This is realistic and is where step 2 naturally leads.
- **Richer sensor data.** Investigate whether this touchpad can report a full
  image of the surface rather than parsed contacts (study `applespi`, compare
  `bcm5974` and the Magic Trackpad drivers, and see how macOS talks to it).
  This is a research project and may not pay off.
- **Upstream.** Contribute the quirks to libinput (propose dropping `ModelAppleTouchpad`
  from the stock applespi section, or exempting it from the edge-palm opt-out, with recordings as evidence) and any driver fixes to the kernel.

## Revision History

| Date | Session | Changes |
|------|---------|---------|
| 2026-11-28 | 1 | Roadmap scaffolded by govkit; palm-rejection plan moved in from `docs/ROADMAP.md`. |
| 2026-11-28 | 1 | Step 2 split into issues #3–#6; stage A (offline filter) done. |
| 2026-11-28 | 3 | Step 2 done: live daemon installed as a service (#5, #6). |
| 2026-11-28 | 6 | Speakers working (#11): channel order fixed; rebuild-after-kernel-update noted. |
| 2026-11-28 | 6 | Speaker processing (filter chain, measured EQ) added; feedback and upstreaming queued. |
| 2026-11-30 | 7 | Wifi sleep hook (#13) verified; Thunderbolt resume (#14) added to Tier 1. |
| 2026-12-14 | 8 | Verbose palmd trial ended; boot-race fix added to Tier 1; classifier made optional. |
| 2026-12-14 | 9 | Wifi boot wedge: remove+rescan confirmed as the fix; boot-time recovery service added. |
| 2026-12-16 | 10 | Battery replaced; died at 4% before UPower's 2% action. UPower drop-in at 7%; battery hibernate test moved to Tier 1. |
| 2026-12-16 | 10 | Battery policy installed; hibernate on battery verified. |
| 2026-12-28 | 11 | Speaker driver build fixed for 7.3.6+, installed and confirmed on 7.3.11, stereo slot order corrected; Thunderbolt next test chosen; stale wifi and battery notes corrected. |
