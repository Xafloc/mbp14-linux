# Linux on the MacBook Pro 14,1 (13", 2017, no Touch Bar)

Fixes and tuning for running Linux (tested on Omarchy / Arch, kernel 7.2, libinput 1.32)
on the MacBookPro14,1.

## What's here

| Path | What it does |
|---|---|
| `quirks/local-overrides.quirks` | libinput quirks for the `applespi` keyboard and touchpad, tuned for palm rejection |
| `bin/fixwifi` | Reloads the `brcmfmac` driver when the BCM4350 wifi fails to come up after a restart |
| `tools/touch-stats.py` | Per-touch size/position summary of a `libinput record` file |
| `recordings/` | Raw touchpad recordings (palms only, fingers only) used for tuning |
| `docs/ROADMAP.md` | Planned work: a userspace palm filter, then a trained classifier |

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

`applespi` reports vendor `0x06cb`, so libinput's stock Apple quirks never match. The
obvious fix, copying them with `ModelAppleTouchpad=1`, makes things worse: in libinput 1.32
that flag **disables edge palm detection** (`tp_init_palmdetect_edge`, "hurts more than it
helps on Apple touchpads"). It also inherits `AttrPalmSizeThreshold=1600`, which only 1 of 7
recorded palm touches ever exceeded.

From the 2026-11-28 recordings (device units, X range -6243..6749, 96 units/mm, 135 mm wide):

| | touch major (max) | touch minor (max) | start X |
|---|---|---|---|
| Fingers (36 touches) | 250–478 | 584–718 | -1092..3379 |
| Palms (7 touches) | 188–1736 | 196–812 | 6 of 7 at the outer edge (±6240, ±6650) |

Edge detection (outer 8 mm = 768 units) catches 6 of 7 palms and 0 fingers. The size
threshold is lowered to 800 as a backup for palms in the middle of the pad. libinput
compares **major or minor** against it, and finger minor reaches 716, so it can't go much lower.

`AttrSizeHint` is dropped: the kernel reports a resolution, so libinput ignores the hint.

## Recording your own data

```sh
sudo timeout 20 libinput record -o palm.yml /dev/input/eventN    # palms only
sudo timeout 20 libinput record -o finger.yml /dev/input/eventN  # fingers only
tools/touch-stats.py palm.yml finger.yml
```

Find `eventN` with `libinput list-devices` (look for "Apple SPI Touchpad").
