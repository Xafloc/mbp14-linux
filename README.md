# Linux on the MacBook Pro 14,1 (13", 2017, no Touch Bar)

Fixes and tuning for running Linux (tested on Omarchy / Arch, kernels 7.2 and 7.3, libinput 1.32)
on the MacBookPro14,1.

## What's here

| Path | What it does |
|---|---|
| `quirks/local-overrides.quirks` | libinput quirks for the `applespi` keyboard and touchpad, tuned for palm rejection |
| `bin/fixwifi` | Recovers the BCM4350 wifi after a bad restart: removes the chip and rescans the PCIe bus |
| `bin/wifi-boot-install` | Installs `system/mbp14-wifi-boot` and its service, which does the same automatically at boot when the chip fails to probe |
| `bin/wifi-sleep-install` | Installs `system/mbp14-wifi-sleep`, a systemd-sleep hook that unloads `brcmfmac` around suspend and hibernate |
| `bin/battery-policy-install` | Installs `system/70-mbp14-battery.conf`, a UPower drop-in that runs the low-battery action at 7% instead of 2% |
| `tools/touch-stats.py` | Per-touch size/position summary of a `libinput record` file |
| `palmfilter/` | Userspace palm filter (roadmap step 2): recording parser, slot tracker, palm rules |
| `tools/replay.py` | Scores the palm filter against labeled recordings (`palm`/`finger` in the filename) |
| `tests/` | Unit and regression tests for the palm filter (`npm test`) |
| `bin/palmd` | The live palm filter: grabs the touchpad and re-emits filtered events through a virtual clone |
| `bin/palmd-install` | Installs palmd as a systemd service (or removes it with `--uninstall`) |
| `system/` | The palmd systemd unit and udev rule; the WirePlumber rule for the speakers; the wifi sleep hook and boot recovery; the UPower battery thresholds |
| `bin/cs8409-build`, `bin/cs8409-install` | Build, verify and install the patched cs8409 driver that makes the speakers work |
| `recordings/` | Raw touchpad recordings (palms only, fingers only) used for tuning |
| `docs/PRIORITY-ROADMAP.md` | Planned work: a userspace palm filter, then a trained classifier |
| `docs/PROJECT-HUB.md` | Current status, decisions, and session handoffs (govkit) |

## Install

```sh
sudo install -m644 quirks/local-overrides.quirks /etc/libinput/local-overrides.quirks
install -m755 bin/fixwifi ~/.local/bin/fixwifi
sudo bin/wifi-sleep-install
sudo bin/wifi-boot-install
sudo bin/battery-policy-install
```

Log out and back in (or reboot) for the quirks to take effect.

## Findings

### Wifi sometimes missing after a restart

Symptom in `journalctl -k`:

```
brcmfmac: brcmf_chip_recognition: MMIO read failed: 0xffffffff
brcmfmac: brcmf_pcie_probe: failed 14e4:43a3
```

The chip doesn't respond on PCIe because a warm restart doesn't fully reset it. It
happened on 3 of 12 boots between 2026-11-30 and 2026-12-14. Reloading `brcmfmac` and
a PCIe function reset don't bring it back; removing the device and rescanning the PCIe
bus does (verified 2026-12-14).

`sudo bin/wifi-boot-install` does that automatically: `mbp14-wifi-boot.service` waits for
`brcmfmac` to bind the chip at boot and, if the probe failed, removes and rescans it (two
tries). Working wifi, or a driver that never loads, is left alone. It doesn't hold up boot.
Check it with `journalctl -b -u mbp14-wifi-boot`. By hand, run `fixwifi`. If neither
works, shut down fully and power on again.

### Hibernate hangs and drains the battery (wifi driver)

Hibernate (Omarchy's swapfile setup) works, but `brcmfmac` doesn't survive it. On
resume the chip's firmware traps and the driver's crash-dump path oopses:

```
brcmfmac: brcmf_pcie_bus_console_read: CONSOLE: ... AXI timeout
ieee80211 phy0: brcmf_fw_crashed: Firmware has halted or crashed
BUG: unable to handle page fault ... RIP: ioread32 ... brcmf_pcie_get_memdump
```

Hibernate thaws devices twice: after the snapshot (to write the image) and on resume.
When the crash hit the first thaw, no image was written, the Mac never powered off,
and it ran flat overnight with the lid closed; the next boot showed the flashing
folder and `PM: Image not found (code -22)`. `/sys/power/pm_test` stages `devices`
through `core` all passed, which pointed past the drivers' freeze to the write phase.

Fix: `sudo bin/wifi-sleep-install`. The hook unloads `brcmfmac` before any suspend
or hibernate and loads it after, so there is no wifi state to thaw. Wifi reconnects a
few seconds after resume. If it doesn't come back, run `fixwifi`. Verified 2026-11-30
with a plugged-in hibernate and a lid-close suspend: no firmware crash, wifi back on its own.

The hook must live in `/usr/lib/systemd/system-sleep`: systemd 262's `systemd-sleep`
doesn't read `/etc/systemd/system-sleep`, so the installer removes any copy left there.

### Battery dies before UPower hibernates (replacement battery)

The original battery was replaced on 2026-12-15 with a DSY pack (bq20z451 gauge, labelled
5200 mAh / 59.28 Wh). A full idle discharge on 2026-12-16 (lid open, about 0.45 A, 12.1 h)
delivered **4824 mAh / 55.4 Wh**, then the laptop **powered off hard at a gauge reading of
4%** (9.47 V). UPower's stock `PercentageAction=2.0` was never reached, so its critical action
(hibernate) never ran and the journal just stops. After the recharge the gauge learned
`charge_full` = 4862000 µAh (93.5% of the label; the original A1713 is about 4780 mAh).

Fix: `sudo bin/battery-policy-install` (undo with `--uninstall`). It adds
`/etc/UPower/UPower.conf.d/70-mbp14-battery.conf`, which overrides only the percentages:

| | stock | here |
|---|---|---|
| `PercentageLow` (warning) | 20% | 20% |
| `PercentageCritical` (urgent warning) | 5% | 10% |
| `PercentageAction` (runs `CriticalPowerAction`) | 2% | 7% |

7% is 3 points above where the pack died: about 20 minutes at idle draw, a few minutes
under load, which is enough to write the hibernate image. The installer restarts `upower`,
because it reads its config only at start. As the battery runs down,
`upower -i /org/freedesktop/UPower/devices/battery_BAT0` shows `warning-level` change to
`critical` at 10% and `action` at 7%.

`CriticalPowerAction` stays at UPower.conf's `Auto` (hybrid sleep or hibernate). Hibernating
on battery was verified on 2026-12-16 (charger unplugged, about 13%): the image was written,
the machine powered off, resumed into the same session, and wifi came back. The early shutoff may also go away once the gauge has
recalibrated; check on the next deep discharge.

### Speakers silent (audio device present)

The card shows up, the volume moves, nothing comes out. The in-tree `snd_hda_codec_cs8409`
driver configures the CS8409 generically (`line_outs=2 ... type:speaker` in `journalctl -k`) but
never powers up this model's speaker amplifiers. The fix is the out-of-tree
[davidjo/snd_hda_macbookpro](https://github.com/davidjo/snd_hda_macbookpro) driver, which patches
the kernel's own cs8409 source.

```sh
bin/cs8409-build              # as you: builds for the running kernel and verifies it (~30 s)
sudo bin/cs8409-install       # copies it to /lib/modules/$(uname -r)/updates, then reboot
sudo bin/cs8409-install --uninstall
```

`cs8409-build` pins the driver to a reviewed commit, applies `patches/cs8409-jack-list.patch`
(kernel 7.3.6 changed the sound jack table and upstream's fix,
[#238](https://github.com/davidjo/snd_hda_macbookpro/pull/238), isn't merged yet), checks the kernel.org source checksum, and
then compares every struct the module shares with the running kernel (over 500, and the field layout of
the 84 sound ones) against the kernel's BTF. The module is built from kernel.org source but runs on
Omarchy's kernel; if a distro patch changed a sound struct, the module would crash the kernel on
first use (the driver's issues #193, #205). Any difference fails the build. Tested: a build with one
extra field in `hda_gen_spec` is rejected.

Also needed, both from [#217](https://github.com/davidjo/snd_hda_macbookpro/issues/217), which is
this exact machine on Omarchy:

- `system/51-mbp14-cs8409.conf` in `~/.config/wireplumber/wireplumber.conf.d/`. On this model
  2-channel playback comes out as **full-scale noise at any volume**; 4-channel is clean. The rule
  forces the Surround 4.0 profile, upmixes stereo into it, and uses PipeWire's own volume (the
  codec has no hardware volume). Install it before the driver.
  It also declares the channel order, `[ FL FR RL RR ]`: measured one slot at a time on kernel
  7.3.11, the speakers sit left, right, left, right. On 7.2.15 they measured left, right, right,
  left, so check again after a kernel or driver change, and keep the slot links in
  `52-mbp14-speaker-dsp.conf` in step. With the wrong order, stereo
  left and right both reach both sides and everything sounds centred. Test with a stereo stream
  (`speaker-test -D pipewire -c 2 -t wav -l 1`), not `Front_Left.wav`, which is mono.
  It also never suspends the speaker sink: the driver never powers the amps off, and left
  unclocked after the device closes they hiss louder than when fed silence (costs ~0.5% of a core).
- ALSA's `PCM` control is a softvol PipeWire no longer moves; it was at 89% (−5.4 dB). Set it to
  unity once: `amixer -c0 set PCM 100%` (saved at shutdown by `alsa-restore`).
- `power_save=0` for `snd_hda_intel` (written by `cs8409-install`): with power saving the codec
  breaks after 10 s idle.

**Making them sound like speakers.** Raw, they are thin and quiet: macOS drives them through
heavy processing. `system/52-mbp14-speaker-dsp.conf` adds a "MacBook Speakers" output that does
the same job: a high-pass at 120 Hz, an EQ fitted to a built-in-mic measurement (bass falls about
6 dB/octave below 600 Hz; the EQ lifts 200–500 Hz by up to ~11 dB), a compressor, and a −1 dB
lookahead limiter so the speakers never get a clipped signal. It feeds all four drivers directly.

```sh
sudo pacman -S swh-plugins     # the compressor and limiter
cp system/52-mbp14-speaker-dsp.conf ~/.config/pipewire/pipewire.conf.d/
systemctl --user restart pipewire pipewire-pulse wireplumber
```

Keep "MacBook Speakers" at **100%**. Omarchy's volume keys deliberately skip a processing output
and move the real speakers underneath, so a lower setting just starves the chain (at 30% it was
31 dB down and sounded quiet and hollow). To turn the processing off, pick "Built-in Audio Analog
Surround 4.0" as the output.

**After every kernel update** the speakers go silent again (the new kernel has no copy of the
module and falls back to the in-tree driver, which is harmless). Boot the new kernel, then run
`bin/cs8409-build` and `sudo bin/cs8409-install` again.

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
- `/etc/systemd/system/palmd.service`: runs palmd with `--wait 30`, so at boot it waits up to 30 s
  for the touchpad instead of failing if the driver hasn't created it yet. It restarts palmd if it
  fails, gives up after 5 failures a minute, and runs it with most of the system locked away (no
  network, read-only home and system).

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
