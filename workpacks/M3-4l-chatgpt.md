# Workpack M3-4l (ChatGPT #1) — Wire Verified PG0 + PB11/PA9 Lens Pins & Close M3-3

- **Base**: `main` (latest commit after `M3-4j`/`M3-4k`/`M4-1w` merge)
- **Worktree**: `../z502-c103-m3-4l`
- **Branch**: `m3/lens-pg0-pb11-close`
- **Framing**: Pure open-source GPL-2.0 QEMU 10.2.4 hardware-modeling & integration test workpack.

## Background (Double-Verified Evidence)
- `docs/evidence/M3-4j-true-lens-pins.md` (static) and `docs/evidence/M3-4k-lens-pg0-verify.md` (live) jointly proved:
  1. Z50II true Z-mount lens detect is **PG0 active-low** (`GPIOG` port 6, bit 0; `0 = mounted`). With `PG0=0`, EG immediately raises `SIO 3` REQ (`port 4 bit 11`) 8 times; with `PG0=1`, 0 times.
  2. Z50II true Z-mount lens power rails are **PB11 active-high** (`GPIOB` port 1, bit 11 — NOT `PB0`!) and **PA9 active-high** (`GPIOA` port 0, bit 9). In `M3-4k`, live HMP read `GPIOB ODR = 0x4980`, which already has **bit 11 (`0x0800`) = 1**!
  3. Previous `PC12`/`PC11` mapping was hot-shoe `SbCtl` (`SPI3`), not the Z-mount lens.

## Scope & Required Changes
1. **`qemu/hw/arm/nikon-z502-shutter-lens.h`**:
   - Replace `PC12`/`PC11` lens constants/helpers with Z50II true Z-mount pins:
     - Detect: `GPIOG` (port 6), pin 0 (`PG0`), active-low.
     - Power: `GPIOB` (port 1), pin 11 (`PB11`) OR `GPIOA` (port 0), pin 9 (`PA9`), active-high (`z502_lens_power_port(port)` matches `port == 1 || port == 0`).
     - Keep `z502_shutter_*` logic untouched.
2. **`qemu/z502-shutter-lens.patch`**:
   - Update `z63_lens_present()`, `z63_lens_power_on()`, `z63_stm32_reset()`, and `z63_stm32_init()` for Z50II to evaluate `GPIOG` pin 0 (detect) and `GPIOB` pin 11 / `GPIOA` pin 9 (power).
   - Keep `nikon-z63` and `nikon-zf` behavior unchanged (`PB0`/`PA9`, `PG0`).
3. **Tests**:
   - Update `tests/shutter_lens_z502_contract.c` (and `tests/test_shutter_lens_z502.py` if needed) to verify `PG0` detect + `PB11`/`PA9` power contract.
   - Update `tests/m3_lens_sd_lv.py` to mount the lens via `G0=0` (keeping `C12=1` / released hot-shoe).
4. **Full WSL Build & Acceptance**:
   - Rebuild QEMU 10.2.4 in WSL (`python3 tools/build.py --source ../qemu-10.2.4 --subprojects /home/a/z63-qemu-work/subprojects --jobs 12`).
   - Run `python3 tests/m3_lens_sd_lv.py` — target **EXIT 0** (DX 5600×3728 RGGB14 Live View + 4×DISP + native 4 GiB SD format `NIKON Z50_2` + reboot + **synthetic Z lens valid frames > 0**; `UNMODELLED=0`, `Z63_STOP=0`, `0x38 NACK=0`).
   - **Bonus M4 check (read-only)**: Once `lens=on` with `G0=0` produces valid lens frames, capture a brief M-mode HUD HMP snapshot of `0x0A03CF1134` (`bit 92`) and try one `half -> full -> release` shutter sequence to record whether connecting the lens cleared `bit 92`.
   - Run regressions: `smoke_z502.py --count`, `sd_z502.py`, `sensor_z502.py`, `mode_dial_z502.py`, WSL `test_shutter_lens_z502.py`, and Windows `python tools/check_project.py`.

## Deliverables & Constraints
- Do NOT touch `project/roadmap.json` or `dashboard/index.html`.
- Update `docs/evidence/M3-3-liveview-sd.md` (concise, ≤ 50 lines) with the exact pass/fail results and the `bit 92` lens-connected observation.
- Commit all changes cleanly on `m3/lens-pg0-pb11-close` once verified.
