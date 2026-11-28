# mbp14-linux — Project Hub

last checked 2026-11-28

> The single source of truth for architecture decisions, current state, and session-to-session context. `/govkit-session status` reads this file. Keep it current — a stale hub poisons the next session's context.

## Current Status

- **Stage:** building. Linux tuning for a MacBookPro14,1 (Omarchy/Hyprland): libinput quirks, a wifi recovery script, touchpad analysis tools.
- **Health:** `npm run release-gate` GREEN (syntax, quirks, tracker freshness; ShellCheck runs with `--full` and in CI). CI: `.github/workflows/ci.yml`, job `Checks`.
- **Now:** palm rejection step 2. Stage A (offline filter, `palmfilter/`) done; stage B needs touchpad+keyboard recordings (#4). See `docs/PRIORITY-ROADMAP.md`.

## Key Decisions Log

### DEC-001: Adopt govkit with a dev → main flow
**2026-11-28** · Scaffolded every govkit guardrail; new work lands on `dev`, `main` changes only by PR. · The owner wants the full guardrail set here. · Active. A minimal `package.json` carries govkit's scripts; the release gate and CI run shell/python/node syntax checks and ShellCheck; changes to `bin/` or `quirks/` must update `README.md` (doc-sync gate).

### DEC-002: fixwifi escalates to a PCIe reset
**2026-11-28** · After a driver reload, `fixwifi` resets the BCM4350 on the PCIe bus, then removes and rescans it, before telling you to power-cycle. · A driver reload alone left the chip wedged (`MMIO read failed: 0xffffffff`) after a warm restart. · Active; unverified against a real failure.

## Session Handoff

### Session 2 — 2026-11-28 — palm filter stage A
- Shipped: `palmfilter/` (recording parser, slot tracker, edge + size rules), `tools/replay.py`, 13 tests in `npm test` (gate + CI). Issues #3–#6 filed under milestone "Palm rejection".
- Results: 6/7 palms, 0/36 fingers dropped, 0 leaked frames. Found and fixed: a new contact must inherit its slot's last values (the kernel doesn't resend unchanged X).
- Typing recording (touchpad only: the keyboards were lost because `timeout` sends SIGTERM and libinput record writes extra devices on a clean exit; use `timeout -s INT`). It showed space-bar thumb brushes at the top edge; added a 5 mm top zone: 13 leaked brushes → 1.
- Touchpad + keyboard recording (`typing-kbd`; key content checked: only `a`). Found and fixed a leak: a contact on a never-used slot has no position in its first frame; it now stays pending until one arrives. 22/85 forwarded, all deliberate.
- Keypress timing: brushes 0–160 ms after a key, deliberate touches ≥171 ms. Not added as a rule: zones already catch every brush, and the margin is thin.
- Next: a recording with palms resting mid-pad (the remaining gap, #4); then the live daemon (#5), which needs `python-evdev`.

### Session 1 — 2026-11-28 — fixwifi PCIe reset, govkit adopted
- Shipped: `fixwifi` escalation (merged to `main` as cb38e0b); govkit 0.13.2 scaffolded on `dev`; roadmap moved to `docs/PRIORITY-ROADMAP.md`.
- State: all 8 govkit guardrails installed (`/govkit-doctor` clean); pre-push hook verified blocking direct pushes to `main`. Released as v0.1.0.
- Next: install `shellcheck` locally (`sudo pacman -S shellcheck`) so `npm run release-gate:full` works; then palm rejection step 2.
