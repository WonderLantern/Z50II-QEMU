# Workpack M3-3t (ChatGPT #1) — Capture Live MCU GPIO/TIM Writes After `9/1/2 (0x00)` & Fix Z50II Shutter Drive (`9/1/3` Reply)

> **Project**: Open-source QEMU 10.2.4 (`GPL-2.0-or-later`) machine model `nikon-z502-c103`
> **Workspace**: `f:\qwen3.8\nikonea\z502-c103-qemu` (create an isolated git worktree on branch `m3/fix-shutter-drive`, e.g. `../z502-c103-m3-3t`, based on latest `main`)

## 1. Objective (Unblock `9/1/2 (0x00)` → `9/1/3` Reply for Both Menu Exit and Native SD Format)

With `c0a76d9` (`M3-3r`), cold boot now lands directly on Err-free DX `5600×3728` Live View (`9/2/1 status=0`). Both remaining failures (`inputs_z502`/`m2_menu_regression` exiting MENU, and `m3_lens_sd_lv` confirming SD Format `Yes → OK`) hit the exact same bottleneck:
- EXPEED sends `family=9, route=1, kind=2` (`payload[4]=0x00`), and the real Cortex-M4 MCU never sends `9/1/3` → 3.25s timeout → `0x34` Err.
- Just as `PC9/PC11` turned out to be `PC6/PC7`, `z502_shutter_power()` (`PB11+PC1` active-low) and `z502_shutter_pwm()` (`TIM2 CCR2` / `TIM3 CCR2`) were derived from the same misaligned static index table and have never logged a single `Z502_SHUTTER` motor move!

### Step 1: 1-Run Live Capture Around `9/1/2 (0x00)` (~25s Run)
- Boot `nikon-z502-c103` with DX colorbars attached → open `menu` → press `menu` again to trigger `9/1/2 (0x00)`.
- With a temporary `.local/` TCG watch plugin (same style as `M3-3o`/`M3-3p`), log all MCU writes during the **2.0s window right after MCU RX receives `9/1/2 (0x00)`** to:
  - `GPIOA..GPIOG` (`0x40020000..0x40021bff`) `MODER`, `ODR`, `BSRR`
  - `TIM1..TIM8` (`0x40000000..0x400017ff` and `0x40010000..0x400107ff`) `CR1`, `DIER`, `CCMR1/2`, `CCER`, `CCR1..4`
  - And any `GPIOC IDR` reads (`PC6`/`PC7`) during that window!
- This immediately reveals the **exact** motor power-enable GPIO pin(s)/polarity and **exact** PWM timer + channel(s) the MCU drives (or if the MCU is waiting on a specific TIM compare/EXTI/GPIO before driving the motor).

### Step 2: Fix `nikon-z502-shutter-lens.h` & `qemu/z502-shutter-lens.patch` + Verify `9/1/3`
- Update `qemu/hw/arm/nikon-z502-shutter-lens.h`, `qemu/z502-shutter-lens.patch`, and `tests/shutter_lens_z502_contract.c` (strictly for `nikon-z502-c103`; zero change to `nikon-z63`/`nikon-zf`).
- Rebuild QEMU 10.2.4 via `tools/build.py`.
- Verify:
  1. Exiting MENU triggers `Z502_SHUTTER` step(s), MCU replies **`9/1/3`**, and the screen returns cleanly to DX Live View HUD (**zero `0x34` Err**!).
  2. Test native SD Format (`menu → Format → Yes → OK` with `battery-standin=on` on a fresh 4 GiB sparse raw SD image): check whether `9/1/3` now completes and SDHCI writes a real FAT32 volume!
  3. Record exact findings in `docs/evidence/M3-3t-shutter-drive.md` (≤ 70 lines).

## 2. Strict Boundaries

- Do **NOT** modify `project/roadmap.json`, `dashboard/index.html`, `z502_webui/`, or `tools/m4_capture_runner.py`.
- Do **NOT** use fake MCU replies or `guest_writes`.
- Do **NOT** commit `.local/` files.

## 3. Verification Commands

```powershell
wsl.exe --exec python3 tools/build.py --source ../qemu-10.2.4 --subprojects /home/a/z63-qemu-work/subprojects --jobs 12
wsl.exe --exec python3 tests/smoke_z502.py --count
wsl.exe --exec python3 tests/still_z502.py
wsl.exe --exec python3 tests/sd_z502.py
python tools/check_project.py
```

Commit on branch `m3/fix-shutter-drive` and report commit hash, exact observed motor GPIO/TIM writes, whether `9/1/3` now fires, and menu-exit / SD-format outcomes.
