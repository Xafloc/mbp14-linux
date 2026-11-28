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
| `bin/palmd` | The live palm filter: grabs the touchpad and re-emits filtered events through a virtual clone |
| `bin/palmd-install` | Installs palmd as a systemd service (or removes it with `--uninstall`) |
| `system/` | The systemd unit and the udev rule that marks the clone as a built-in touchpad |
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

## Palm filter

`palmfilter/` is the userspace filter from roadmap step 2. `tools/replay.py` scores it on
recordings; `bin/palmd` runs it live (needs `python-evdev` and root).

### Installing it as a service

```sh
sudo pacman -S python-evdev
sudo bin/palmd-install                 # install or update, and start it now and at every boot
systemctl status palmd                 # is it running?
journalctl -u palmd                    # its log
sudo systemctl stop palmd              # turn it off until the next boot
sudo systemctl disable --now palmd     # turn it off for good (still installed)
sudo bin/palmd-install --uninstall     # remove it completely
```

The installer copies the code to `/usr/local/lib/mbp14-linux` (root-owned: a root service must not
run files your account can edit), so re-run it after changing `palmfilter/`. It also installs:

- `/etc/udev/rules.d/90-palmfilter.rules`: tags the clone as a built-in touchpad. Without it the
  clone has no integration property, and libinput won't pair it with the keyboard for
  disable-while-typing.
- `/etc/systemd/system/palmd.service`: restarts palmd if it fails, gives up after 5 failures a
  minute, and runs it with most of the system locked away (no network, read-only home and system).

Omarchy's touchpad toggle keeps working. It switches off the first touchpad Hyprland lists, which is
the real one (silent while palmd holds it), and writes a state file; palmd watches that file
(`--mute-file`) and silences the clone too. If palmd isn't running, the toggle works as before.

### Running it by hand

```sh
sudo bin/palmd --dry-run              # watch only: logs each touch's verdict, changes nothing
sudo bin/palmd --duration 60 -v       # filter for 60 s, then hand the touchpad back
sudo bin/palmd                        # filter until Ctrl+C
```

`palmd` grabs the touchpad so nothing else sees it, and creates a virtual clone with the same
name and IDs (so the libinput quirks still apply). Fingers pass through; palms and held edge
touches don't reach the clone at all. Finger counts are recomputed so a hidden palm next to a
finger doesn't turn a one-finger move into a two-finger scroll.

If `palmd` exits for any reason, the kernel releases the grab and removes the clone, and the
real touchpad works again. The keyboard is never touched.

```sh
tools/replay.py recordings/*.yml       # per-touch verdicts and a summary
tools/replay.py -q --size 700 recordings/*.yml   # try a different threshold
npm test
```

A recording's label comes from its filename (`palm` or `finger`). On the 2026-11-28 recordings,
the rules (8 mm side zones and a 5 mm top zone with a 200 ms grace period, size above 800, and
shape: major more than 1.6x minor once major is 100+) catch 6 of 7 palms, drop 0 of 36 fingers, and let no palm frames through before catching it. The miss is
a small mid-pad touch at the start of the palm recording that looks like a finger.

In a minute of normal typing (`typing-mixed`, touchpad only) they drop 85 of 87 touches. The top
zone is what catches the right thumb brushing the pad on the space bar: without it, 13 got through.

`typing-kbd` records the touchpad and both keyboard nodes while typing with pointer use in
between. The filter forwards 22 of 85 touches, all deliberate moves; every brush started at an
edge. Brushes mostly land 0–160 ms after a keypress and deliberate touches 171 ms or later, but
since the zones already catch every brush, a keypress rule isn't added until mid-pad brushes show up.

`palm-midpad` is palms placed in the middle of the pad, where the edge zones can't help. Size
alone caught 18 of 21 but leaked 1-3 frames on most, which the live daemon could turn into a tap.
Shape catches them on landing: on this touchpad a fingertip reports major < minor, while a palm's
major is 2-3x its minor from its first frame. Result: 20 of 21, 17 on their first frame. Fingertips
only reach a high ratio when tiny (touching down or lifting off, e.g. 62/42), hence the 100 floor;
above it, the highest finger ratio seen is 1.39. Still weak: the thumb pad (round like a fingertip,
caught after ~300 ms) and one single-frame touch at the bottom edge.

Record several devices with `timeout -s INT`: libinput record writes every device after the first
only on a clean exit, and plain `timeout` (SIGTERM) loses them.
