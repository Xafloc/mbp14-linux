# mbp14-linux

Linux tuning for the user's MacBookPro14,1. Read `docs/ROADMAP.md` first: it tracks
progress on palm rejection (step 1 done; steps 2 and 3 planned). Update the roadmap
when work is done.

- The live quirks file is `/etc/libinput/local-overrides.quirks` and should match
  `quirks/local-overrides.quirks`. Installing it needs sudo, so the user runs it.
- Reading `/dev/input/event*` needs root (the user isn't in the `input` group), so
  recordings are run by the user with `! sudo ...`.
- Touchpad is "Apple SPI Touchpad" (`applespi` driver), currently event5.
