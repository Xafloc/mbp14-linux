# Linux on the MacBook Pro 14,1 (13", 2017, no Touch Bar)

Fixes and tuning for running Linux (tested on Omarchy / Arch, kernel 7.2, libinput 1.32)
on the MacBookPro14,1.

## What's here

| Path | What it does |
|---|---|
| `quirks/local-overrides.quirks` | libinput quirks for the `applespi` keyboard and touchpad, tuned for palm rejection |
| `bin/fixwifi` | Recovers the BCM4350 wifi after a bad restart: reloads `brcmfmac`, then resets the chip on the PCIe bus |
| `tools/touch-stats.py` | Per-touch size/position summary of a `libinput record` file |
| `palmfilter/` | Userspace palm filter (roadmap step 2): recording parser, slot tracker, palm rules |
| `tools/replay.py` | Scores the palm filter against labeled recordings (`palm`/`finger` in the filename) |
| `tests/` | Unit and regression tests for the palm filter (`npm test`) |
| `recordings/` | Raw touchpad recordings (palms only, fingers only) used for tuning |
| `docs/PRIORITY-ROADMAP.md` | Planned work: a userspace palm filter, then a trained classifier |
| `docs/PROJECT-HUB.md` | Current status, decisions, and session handoffs (govkit) |

## Install

```sh
sudo install -m644 quirks/local-overrides.quirks /etc/libinput/local-overrides.quirks
install -m755 bin/fixwifi ~/.local/bin/fixwifi
```

Log out and back in (or reboot) for the quirks to take effect.

## Findings

### Wifi sometimes missing after a restart

Symptom in `journalctl -k`:

```
brcmfmac: brcmf_chip_recognition: MMIO read failed: 0xffffffff
brcmfmac: brcmf_pcie_probe: failed 14e4:43a3
```

The chip doesn't respond on PCIe because a warm restart doesn't fully reset it.
Run `fixwifi`. If that fails, shut down fully and power on again.

### Palm rejection

libinput ships a section for this touchpad, `[Apple Laptop Touchpad (SPI) applespi driver]`
in `50-system-apple.quirks`. It sets `ModelAppleTouchpad=1`, and in libinput 1.32 that flag
**disables edge palm detection** (`tp_init_palmdetect_edge`, "hurts more than it helps on
Apple touchpads"). It also sets `AttrPalmSizeThreshold=1600`, which only 1 of 7 recorded palm
touches ever exceeded. The override file switches the flag off with `ModelAppleTouchpad=0`
(libinput reads the value, so `0` really means off) and lowers the threshold.

Check what applies with `libinput quirks list /dev/input/eventN`.

From the 2026-11-28 recordings (device units, X range -6243..6749, 96 units/mm, 135 mm wide):

| | touch major (max) | touch minor (max) | start X |
|---|---|---|---|
| Fingers (36 touches) | 250–478 | 584–718 | -1092..3379 |
| Palms (7 touches) | 188–1736 | 196–812 | 6 of 7 at the outer edge (±6240, ±6650) |

Edge detection (outer 8 mm = 768 units) catches 6 of 7 palms and 0 fingers. The size
threshold is lowered to 800 as a backup for palms in the middle of the pad. libinput
compares **major or minor** against it, and finger minor reaches 716, so it can't go much lower.

`AttrSizeHint` from the stock section still shows up, but the kernel reports a resolution, so
libinput ignores it (the real size is 135x83 mm).

## Recording your own data

```sh
sudo timeout -s INT 20 libinput record -o palm.yml /dev/input/eventN    # palms only
sudo timeout -s INT 20 libinput record -o finger.yml /dev/input/eventN  # fingers only
tools/touch-stats.py palm.yml finger.yml
```

Find `eventN` with `libinput list-devices` (look for "Apple SPI Touchpad").

## Palm filter (in progress)

`palmfilter/` is the userspace filter from roadmap step 2. Stage A works offline only: it
replays recordings and reports what it would have dropped. The live daemon comes later.

```sh
tools/replay.py recordings/*.yml       # per-touch verdicts and a summary
tools/replay.py -q --size 700 recordings/*.yml   # try a different threshold
npm test
```

A recording's label comes from its filename (`palm` or `finger`). On the 2026-11-28 recordings,
the rules (8 mm side zones and a 5 mm top zone with a 200 ms grace period, size above 800) catch
6 of 7 palms, drop 0 of 36 fingers, and let no palm frames through before catching it. The miss is
a small mid-pad touch at the start of the palm recording that looks like a finger.

In a minute of normal typing (`typing-mixed`, touchpad only) they drop 85 of 87 touches. The top
zone is what catches the right thumb brushing the pad on the space bar: without it, 13 got through.

`typing-kbd` records the touchpad and both keyboard nodes while typing with pointer use in
between. The filter forwards 22 of 85 touches, all deliberate moves; every brush started at an
edge. Brushes mostly land 0–160 ms after a keypress and deliberate touches 171 ms or later, but
since the zones already catch every brush, a keypress rule isn't added until mid-pad brushes show up.

Record several devices with `timeout -s INT`: libinput record writes every device after the first
only on a clean exit, and plain `timeout` (SIGTERM) loses them.
