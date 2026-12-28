# mbp14-linux — Project Hub

last checked 2026-12-28

> The single source of truth for architecture decisions, current state, and session-to-session context. `/govkit-session status` reads this file. Keep it current — a stale hub poisons the next session's context.

## Current Status

- **Stage:** building. Linux tuning for a MacBookPro14,1 (Omarchy/Hyprland): libinput quirks, palm filter daemon, speakers, wifi recovery (sleep hook, boot service, `fixwifi`), UPower battery thresholds.
- **Health:** `npm run release-gate` GREEN (syntax, quirks, tracker freshness; ShellCheck runs with `--full` and in CI). CI: `.github/workflows/ci.yml`, job `Checks`.
- **Now:** battery replaced 2026-12-15 (DSY pack; measured 55.4 Wh, gauge learned 4862 mAh). It died at 4% before UPower's 2% hibernate, so a UPower drop-in now acts at 7% (DEC-007). Hibernate on battery is verified. The rebuilt speaker driver works on 7.3.11 (#18). Next: Thunderbolt 3 resume (#14). See `docs/PRIORITY-ROADMAP.md`.
- **Hardware:** battery is an aftermarket DSY pack (bq20z451 gauge), installed 2026-12-15, labelled 5200 mAh / 59.28 Wh; `charge_full` 4862000 after the first calibration cycle.

## Key Decisions Log

### DEC-008: Carry an unmerged upstream fix as a patch file
**2026-12-28** · `bin/cs8409-build` applies `patches/cs8409-jack-list.patch` (from davidjo/snd_hda_macbookpro PR #238) on top of the pinned driver commit. · Kernel 7.3.6 turned the HDA jack table into a linked list, so the pinned driver no longer compiles, and it is still upstream's newest commit. #238 detects the change from the kernel headers, not the version number. The struct-layout check still runs. · Active; drop the patch once upstream merges a fix and the pin moves.

### DEC-007: Run UPower's low-battery action at 7%, via a drop-in
**2026-12-16** · `system/70-mbp14-battery.conf`, installed by `bin/battery-policy-install` into `/etc/UPower/UPower.conf.d/`, sets `PercentageCritical=10` and `PercentageAction=7` (stock 5 and 2); `CriticalPowerAction` stays `Auto`. · The replacement battery powered off hard at a 4% gauge reading on its first full discharge, so the 2% action never ran. A drop-in survives `upower` package updates, which own `UPower.conf`. · Active; hibernate on battery verified 2026-12-16. Revisit once the gauge has recalibrated.

### DEC-006: Recover a wedged wifi chip at boot by PCI remove + rescan
**2026-12-14** · `mbp14-wifi-boot.service` (installed by `bin/wifi-boot-install`) waits for brcmfmac to bind the BCM4350 and, if the probe failed, unloads the driver, removes the device, rescans the PCIe bus and reloads (two tries). `Type=exec` so boot doesn't wait on it. `fixwifi` now skips the PCIe reset and goes straight to remove + rescan when no driver is bound. · On the 2026-12-14 10:24 boot, reload and PCIe reset both failed and remove + rescan worked; the wedge hit 3 of 12 boots. · Active; supersedes DEC-002.

### DEC-005: Unload brcmfmac around every suspend and hibernate
**2026-11-30** · `system/mbp14-wifi-sleep`, installed by `bin/wifi-sleep-install` into `/usr/lib/systemd/system-sleep`, runs `modprobe -r brcmfmac_wcc brcmfmac` before sleep and reloads it after. · The BCM4350 firmware crashes on thaw (AXI timeout) and the driver's memdump path oopses; on hibernate's pre-write thaw that hung the machine and drained the battery. With no driver loaded there is nothing to thaw. systemd 262 reads hooks only from `/usr/lib`. · Active; verified with hibernate and lid-close suspend.

### DEC-003: Run the palm filter as a root service from a root-owned copy
**2026-11-28** · `bin/palmd-install` copies the code to `/usr/local/lib/mbp14-linux` and runs it from a sandboxed systemd unit. · A root service must not execute files an unprivileged account can edit; reading `/dev/input` and creating a uinput device need root. · Active. Re-run the installer after changing `palmfilter/`.

### DEC-004: Follow Omarchy's touchpad toggle through its state file
**2026-11-28** · `palmd --mute-file` silences the clone while Omarchy's toggle file exists. · The toggle disables the first touchpad Hyprland lists, which is the grabbed real one; reading its file keeps the toggle working with or without palmd, without patching Omarchy. · Active.

### DEC-001: Adopt govkit with a dev → main flow
**2026-11-28** · Scaffolded every govkit guardrail; new work lands on `dev`, `main` changes only by PR. · The owner wants the full guardrail set here. · Active. A minimal `package.json` carries govkit's scripts; the release gate and CI run shell/python/node syntax checks and ShellCheck; changes to `bin/` or `quirks/` must update `README.md` (doc-sync gate).

### DEC-002: fixwifi escalates to a PCIe reset
**2026-11-28** · After a driver reload, `fixwifi` resets the BCM4350 on the PCIe bus, then removes and rescans it, before telling you to power-cycle. · A driver reload alone left the chip wedged (`MMIO read failed: 0xffffffff`) after a warm restart. · Superseded by DEC-006: the PCIe reset didn't help on 2026-12-14.

## Session Handoff

### Session 11 — 2026-12-28 — kernel 7.3 broke the speaker driver
- Kernel went 7.2.15 → 7.3.6 (2026-12-14) → 7.3.11 (2026-12-28) and the patched cs8409 driver was never rebuilt, so the in-tree one has been loaded since 2026-12-14 (from the logs; not checked by ear).
- The pinned driver doesn't compile on 7.3.6+. Added the fix as a patch (DEC-008); it builds and passes the struct check on 7.3.11. Installed; it loads by itself after a reboot (#18).
- The laptop was in S3 from 2026-12-17 to 2026-12-28. Wifi came back by itself; Thunderbolt did not (#14: 65 s xhci wait) until the reboot.
- Stereo came out centred: the slots now measure left, right, left, right (they were left, right, right, left on 7.2.15; cause unknown). Fixed both audio configs; left/right confirmed by ear before and after a reboot.
- Next: test unloading `thunderbolt` around sleep (#14), and re-read `charge_full` at `Full`.

### Session 10 — 2026-12-16 — replacement battery
- Battery replaced 2026-12-15 with a DSY pack (bq20z451, labelled 5200 mAh / 59.28 Wh). On day one the gauge reported `charge_full` = design and cycle 1, which are defaults, not a measurement.
- Calibration discharge (from another session; log in `~/battery-test/discharge.csv`, 30 s samples): idle, lid open, ~0.4 A, 06:35 to 18:41 (12.1 h), delivered 4824 mAh / 55.4 Wh. Died hard at a gauge reading of 4% (242 mAh, 9.47 V). The previous boot's journal stops at 18:40:48 with no critical action: UPower's `PercentageAction=2.0` was never reached.
- After the reboot the gauge learned `charge_full` = 4862000 (93.5% of the label), cycle count 2. Verdict: the label is overstated, but capacity is a little above the original A1713 (~4780 mAh).
- Added `system/70-mbp14-battery.conf` + `bin/battery-policy-install` (DEC-007) and a README section. 6 new tests (59 total).
- Owner installed it (and `bin/wifi-boot-install`). Hibernate verified twice: 20:59 plugged in, and 21:01 on battery (UPower history shows discharging from 21:01:34; resumed 21:02:38 into the same session; wifi hook unloaded and reloaded `brcmfmac`, no errors). Battery hibernate, open since session 7, is done.
- Next: re-read `/sys/class/power_supply/BAT0/charge_full` once back at 100%. On the next deep discharge, check whether the 4% shutoff is gone. PR #17 still waits on a real wedged boot for the wifi recovery.

### Session 9 — 2026-12-14 — wifi boot wedge
- After a reboot palmd came up fine (filtering event5 1 s after start), but wifi was missing again: `MMIO read failed: 0xffffffff`, probe failed. Journals show this on 3 of the last 12 boots.
- `fixwifi` showed which step works: driver reload failed, PCIe function reset failed, PCI remove + bus rescan brought the chip back.
- Added `system/mbp14-wifi-boot` + `mbp14-wifi-boot.service` + `bin/wifi-boot-install` to do that automatically at boot; `fixwifi` drops the reset step. 5 new tests (53 total).
- Next: owner runs `sudo bin/wifi-boot-install` and `install -m755 bin/fixwifi ~/.local/bin/fixwifi`; on the next failing boot, check `journalctl -b -u mbp14-wifi-boot`.

### Session 8 — 2026-12-14 — palmd trial review, boot race
- Reviewed the verbose trial (`journalctl -u palmd`): about 5,900 verdicts over 5 days of use, no crashes or errors; no misbehaviour notes were kept. Owner says palm rejection works well. Drop-in removed; palmd runs without `-v`.
- Found: on the 2026-11-30 16:18 boot palmd started before applespi created the touchpad, failed 5 times in about 10 s, hit the start limit and stayed off until the 2026-12-04 reboot.
- Fix: `palmd --wait 30` keeps looking for the touchpad for 30 s before failing; the service passes it. A udev `SYSTEMD_WANTS` trigger was tried and dropped: it would restart palmd at boot even after `systemctl disable`. 4 new tests (48 total).
- Next: owner runs `sudo bin/palmd-install`; check `journalctl -u palmd -b` over the next few boots.

### Session 7 — 2026-11-30 — hibernate hang traced to wifi; sleep hook
- Sunday's hibernate hang (battery drained, `PM: Image not found`) traced to brcmfmac crashing on thaw; `resume_offset` and all `pm_test` stages were fine.
- Wrote `system/mbp14-wifi-sleep` + `bin/wifi-sleep-install` + tests (#13). The first install went to `/etc/systemd/system-sleep`, which systemd 262 ignores; the installer now uses `/usr/lib` and removes the stale copy.
- Verified: a plugged-in hibernate and a lid-close suspend both logged the unload/reload, with no firmware crash, and wifi reconnected.
- Found: on suspend resume, the Thunderbolt 3 controller doesn't leave D3cold; xhci `07:00.0` blocks the resume for ~2 minutes (black screen) and then disappears until reboot (#14).
- Next: fix #14. Hibernate on battery is still untested.

### Session 6 — 2026-11-28 — speakers working
- Installed and rebooted: patched module loads from `updates/`, Apple path in the kernel log, Surround 4.0 active. Speakers play, no noise.
- Fixed stereo: measured the slots (left, right, right, left) and set `audio.position = [ FL FR RR RL ]` in the WirePlumber rule; left/right confirmed with `speaker-test -c 2`.
- Raised ALSA `PCM` softvol from 89% (−5.4 dB) to 100%.
- Speaker processing: `system/52-mbp14-speaker-dsp.conf` (filter chain: high-pass, EQ fitted to a built-in-mic measurement, sc4 compressor, lookahead limiter, direct 4-slot fan-out; needs `swh-plugins`). Owner: "much better". The "quiet" was mostly the DSP sink left at 30% (Omarchy's keys move the physical sink, by design).
- Next: get feedback from other 14,1 owners (r/omarchy post drafted); maybe package as an Omarchy speaker tuning. Rebuild the module after each kernel update.

### Session 5 — 2026-11-28 — speakers (cs8409), heat check
- Heat: palmd uses ~1% of a core; the warmth is the `performance` power profile (Omarchy default on AC) plus Chrome.
- Speakers: built and verified the patched cs8409 driver (`bin/cs8409-build`), installed the WirePlumber 4.0-profile rule, volume 20%. Issue #11.
- Next: owner runs `sudo bin/cs8409-install` and reboots; then check the kernel log for the Apple path, test at low volume, and PR.

### Session 4 — 2026-11-28 — palm filter stage D (service)
- Shipped: `bin/palmd-install`, `system/palmd.service` (sandboxed, restart on failure), `system/90-palmfilter.rules` (clone tagged internal), `--mute-file` for Omarchy's toggle. 37 tests.
- Verified installed: service active and enabled; clone `event12` has `ID_INPUT_TOUCHPAD_INTEGRATION=internal`; Omarchy toggle off/on muted and restored the clone (journal).
- Next: daily use; then step 3.
- Trial: a week of verbose logging (2026-11-28 to about 2026-12-05) via the drop-in `/etc/systemd/system/palmd.service.d/verbose.conf`; the owner notes misbehaviour times to match against `journalctl -u palmd`. Remove the drop-in afterwards.

### Session 3 — 2026-11-28 — palm filter stage C (live daemon)
- Built: `palmfilter/rewrite.py` (frame rewriter: hides palms, re-shows edge touches that move inward with full state, recomputes BTN_TOUCH/BTN_TOOL_* and ABS_X/Y), `palmfilter/daemon.py` + `bin/palmd` (grab, uinput clone with the touchpad's name/IDs, `--dry-run`, `--duration`, SYN_DROPPED resync, clean release on exit).
- Tests: 36, including every recording rewritten and checked as a valid MT stream, and the daemon loop run against a fake evdev fed from recordings.
- Live: owner ran `--dry-run`, then 60 s and 120 s filtering runs. Felt normal; every palm verdict started at a side edge or the top strip, every finger mid-pad; two-finger scrolls intact; clean release.
- Found for stage D (#6): the clone has no `ID_INPUT_TOUCHPAD_INTEGRATION` (real one is `internal`), so libinput DWT likely won't pair; needs a udev rule. Hyprland lists the real touchpad (`apple-spi-touchpad`, silent while grabbed) and the clone (`apple-spi-touchpad-1`); `omarchy-hw-touchpad` picks the first, so Omarchy's touchpad toggle would disable the wrong one. Hyprland touchpad settings are global, so they reach the clone.
- Watch: a finger clicking at the far right edge is hidden (the click passes); top-edge touches are dropped.

### Session 2 — 2026-11-28 — palm filter stage A
- Shipped: `palmfilter/` (recording parser, slot tracker, edge + size rules), `tools/replay.py`, 13 tests in `npm test` (gate + CI). Issues #3–#6 filed under milestone "Palm rejection".
- Results: 6/7 palms, 0/36 fingers dropped, 0 leaked frames. Found and fixed: a new contact must inherit its slot's last values (the kernel doesn't resend unchanged X).
- Typing recording (touchpad only: the keyboards were lost because `timeout` sends SIGTERM and libinput record writes extra devices on a clean exit; use `timeout -s INT`). It showed space-bar thumb brushes at the top edge; added a 5 mm top zone: 13 leaked brushes → 1.
- Touchpad + keyboard recording (`typing-kbd`; key content checked: only `a`). Found and fixed a leak: a contact on a never-used slot has no position in its first frame; it now stays pending until one arrives. 22/85 forwarded, all deliberate.
- Keypress timing: brushes 0–160 ms after a key, deliberate touches ≥171 ms. Not added as a rule: zones already catch every brush, and the margin is thin.
- Mid-pad palm recording: size caught 18/21 but leaked 1-3 frames (a tap risk once live). Added a shape rule (major > 1.6x minor, major >= 100): 20/21, 17 on the first frame; no finger dropped in any recording.
- Next: the live daemon (#5), which needs `python-evdev`. Open weak spots: thumb pad (caught after ~300 ms), single-frame bottom-edge touches.

### Session 1 — 2026-11-28 — fixwifi PCIe reset, govkit adopted
- Shipped: `fixwifi` escalation (merged to `main` as cb38e0b); govkit 0.13.2 scaffolded on `dev`; roadmap moved to `docs/PRIORITY-ROADMAP.md`.
- State: all 8 govkit guardrails installed (`/govkit-doctor` clean); pre-push hook verified blocking direct pushes to `main`. Released as v0.1.0.
- Next: install `shellcheck` locally (`sudo pacman -S shellcheck`) so `npm run release-gate:full` works; then palm rejection step 2.
