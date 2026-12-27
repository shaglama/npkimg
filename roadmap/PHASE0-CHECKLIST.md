Model: Neon
Date: 2026-12-27

# `shaglama/npkimg` Phase-0 Bootstrap Checklist

- **Upstream Repository**: `https://github.com/shaglama/npkimg` (skeleton commit `91ed846d5d1c4a087cf807c65f21792a52e68d6f`)
- **Ecosystem Build Tier**: `Tier 0` (Linux-only)
- **Scope**: `28` Work Packages | `12` Frozen Interface Ports | `22` Acceptance Gates

## Included Blueprints
- `research/NPKIMG-MASTER-BLUEPRINT.md`

## Phase-0 Seeds

Each seed compiles with `npkc --extra-picky=no-wildx`, links and exits `0` at `-O0` and `-O2`. A NIKOS pass covers the calls the seed's harness makes with its fixed arguments; it does not cover every input or Nitpick's own traps (`IntOverflow`, `ShiftRange`, ...). See the header of `scripts/verify_seed.sh`.

- `src/seed/npkimg_seed.npk`: NIKOS `0` errors, `0` warnings (`70` checks: `50` `Ok`, `20` `Unreachable`)

## Quick Verification Command
```bash
./scripts/verify_seed.sh                  # skips NIKOS, out loud, when it is not installed
./scripts/verify_seed.sh --require-nikos  # CI and before landing
```
