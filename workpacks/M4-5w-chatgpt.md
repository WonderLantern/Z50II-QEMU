# Workpack M4-5w (ChatGPT #2) — Implement `M4-5t` Minimal Patch (`lens_profile` + PC-Gated RAMDMP `0x40c07cb4`) & Verify Native Reset All Settings

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-5w`
- **Branch**: `m4/lens-profile-and-ramdmp-pc-gate`
- **Framing**: Pure open-source GPL-2.0 QEMU 10.2.4 modular patch & WSL verification. Do NOT modify `project/roadmap.json` or `dashboard/index.html`.

## Exact Scope (Follow `docs/evidence/M4-5t-z502-zf-guards-and-150801f0-audit.md` §4)
1. **Lens Profile Default**:
   - In `qemu/z502-shutter-lens.patch` (targeting `nikon-z63.c:5181-5184`), widen the `nikon-zf` default `zf_profile` (`50:100`) condition to `is_zf || s->is_z502` so `nikon-z502-c103` with `lens=on` automatically gets the 50mm profile (while still allowing `zf-lens-settings=` override).
2. **PC-Gated Z50II RAMDMP Pass-Through (`0x40c07cb4`)**:
   - In `qemu/z502-sensorif-dump.patch` (targeting `z63_ramdmp_load()` in `nikon-z63.c:1371-1388`), add a strict `s->is_z502` branch returning `true` (zero-read) ONLY when `cpu && cpu->env.pc == 0x40c07cb4ULL && size == 4 && !(addr & 3)` and `addr` lies in `{0x15080000, 0x3c4}` (so `tests/battery_z502.py` QTest `readl 0x150801F0` MUST still fail-stop!).
   - Keep `zf_temperature`, extra Zf `SENSOR-IF`, and Zf `DEV199` masks strictly `is_zf`-only.
3. **WSL Rebuild & Verification**:
   - Rebuild QEMU 10.2.4 via `python3 tools/build.py --source ../qemu-10.2.4 --subprojects /home/a/z63-qemu-work/subprojects --jobs 12`.
   - Run WSL regressions: `tests/battery_z502.py`, `tests/smoke_z502.py --count`, `tests/sensor_z502.py`, `tests/sd_z502.py`, `tests/m3_lens_sd_lv.py`.
   - Run **1 controlled live test of native Setup Menu → Reset all settings** (confirming zero stop on `0x150801f0..0x15080218`, clean return to HUD, and record post-reset HUD state + `bit 92` + `compare_hud_diff.py` summary).
   - Run `python tools/check_project.py` → PASS.

## Deliverables
- Updated `qemu/z502-shutter-lens.patch`, `qemu/z502-sensorif-dump.patch` (and unit/build test updates if needed).
- `docs/evidence/M4-5w-lens-profile-and-reset-pass.md` (≤ 45 lines).
- Commit cleanly on `m4/lens-profile-and-ramdmp-pc-gate`.
