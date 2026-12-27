# Workpack M3-3c (ChatGPT #1) — Wire Z50II Shutter Mechanism & Lens Detect/Power Pins, Re-Verify M2-3 & M3-3 Gates

> **Project**: Open-source QEMU 10.2.4 (`GPL-2.0-or-later`) machine model `nikon-z502-c103`
> **Workspace**: `f:\qwen3.8\nikonea\z502-c103-qemu` (create an isolated git worktree on branch `m3/z502-shutter-lens`, e.g. `../z502-c103-m3-3c`, based on latest `main`)

## 1. Objective (Pure Open-Source QEMU Hardware Wiring)

Fix the shared hardware root cause behind M2-3's menu-exit/DISP `Err` and M3-3's `lens unpowered` / Live View / SD format blocks by wiring the Z50II-verified STM32 shutter mechanism and lens detect/power pins from `.local/specs/M3-3b-shutter-lens-final.md` strictly for `nikon-z502-c103` (zero impact on `nikon-z63` or `nikon-zf`).

## 2. Authoritative Input Specification (Read First)

1. `.local/specs/M3-3a-shutter-lens-spec.md` and `.local/specs/M3-3b-shutter-lens-final.md`:
   - **Shutter motor power enable**: `PB11` (`port 1, bit 11`) and `PC1` (`port 2, bit 1`) — both active-low (`0` = enabled when driven output-low). Do **NOT** use Z63's `PA11` (which is sub-dial D2 on Z50II).
   - **Shutter motor PWM drive**:
     - Forward (`dir = +1`): **TIM2 CCR2** (base `0x40000000`, channel 2)
     - Reverse (`dir = -1`): **TIM3 CCR2** (base `0x40000400`, channel 2)
   - **Shutter position sensors & capture**:
     - Sensor A: **`PC9`** (`port 2, bit 9`) → **TIM4_CH2** (`TI2`, base `0x40000800`)
     - Sensor B: **`PC11`** (`port 2, bit 11`) → **TIM4_CH4** (`TI4`, base `0x40000800`)
     - 4-state quadrature code table: `3, 2, 0, 1` (`HH, LH, LL, HL`), start state `2` (`LL`), identical state sequence to Z63.
   - **Lens mount detect & power**:
     - Lens present detect: **`PD5`** (`port 3, bit 5`), **active-low** (`0` = lens mounted; **NOT** Z63's `PG0`).
     - Lens power enable outputs (active-high, any enabled): **`PD3`** (`port 3, bit 3`, main power), **`PF1`** (`port 5, bit 1`), **`PF5`** (`port 5, bit 5`), **`PG8`** (`port 6, bit 8`).
2. Reference implementations in `../zf-qemu/qemu/hw/arm/`:
   - `nikon-z63-stm32.h` (lines ~2810–2930: `z63_stm32_shutter_pins` / `z63_stm32_shutter_tick`)
   - `nikon-z63-lens.h` (lines ~180–260: `z63_lens_present` / `z63_lens_power_on` / `z63_lens_power`)
   - `nikon-z63.c` (where GPIO ODR writes trigger `z63_lens_power(&s->lens)`)

## 3. Deliverables & Constraints

1. **New modular header `qemu/hw/arm/nikon-z502-shutter-lens.h`** + **minimal patch `qemu/z502-shutter-lens.patch`** (appended to `tools/build.py` `PATCHES` and `sync_board()`, update `tests/test_build.py`):
   - Strictly scoped to `nikon-z502-c103` (zero change to `nikon-z63` or `nikon-zf`).
   - Implement Z50II shutter power/PWM/sensor-capture tick (`PB11+PC1` low, `TIM2 CCR2` / `TIM3 CCR2`, `PC9`/`PC11` + `TIM4` TI2/TI4 input capture). Check whether `TIM4` is instantiated in `nikon-z63-stm32.h` and ensure `stm32f2xx_timer_input` reaches TIM4 CH2/CH4 cleanly.
   - Implement Z50II lens detect (`PD5` low) and lens power (`PD3`/`PF1`/`PF5`/`PG8` high), and ensure GPIO ODR writes on Ports D/F/G invoke `z63_lens_power(&s->lens)`.
   - Ensure default released pins in `nikon-z502-matrix.h` keep `D5=1` when `lens=off` (or drive `D5=0` automatically when `lens=on` unless overridden by `mcu-pins`), and update `tests/m3_lens_sd_lv.py` to use `D5=0` (instead of `G0=0`) when verifying `lens=on`.
2. **Host contract test (`tests/test_shutter_lens_z502.py`)**:
   - Pure host test (runs under `python tools/check_project.py` on Windows) verifying the Z50II shutter 4-state transitions, power/PWM direction rules, and lens detect/power predicates.
3. **End-to-End WSL Re-Verification**:
   - Rebuild QEMU 10.2.4 via `tools/build.py`.
   - Re-run **`tests/m2_menu_regression.py`** (check if startup Err / menu-exit Err / DISP Err clears!).
   - Re-run **`tests/m3_lens_sd_lv.py`** (check if lens powers on with valid frames, DX Live View displays synthetic Bayer bars instead of black, and native menu formats the 4 GiB virtual SD card!).
   - Run full regression (`smoke_z502.py --count`, `inputs_z502.py`, `touch_eye_z502.py`, `sd_z502.py`, `sensor_z502.py`, `tenc_z502.py`, `still_z502.py`, `check_project.py`).
   - Update `docs/evidence/M2-3-menu-regression.md` and `docs/evidence/M3-3-liveview-sd.md` with exact new observations (honestly reporting whatever passes and any remaining blocker).
4. **Strict Boundaries**:
   - Do **NOT** modify `project/roadmap.json`, `dashboard/index.html`, or `z502_webui/`.
   - Do **NOT** use fake MCU replies or `guest_writes`.
   - Do **NOT** commit `.local/` files.

## 4. Verification Commands

```powershell
wsl.exe --exec python3 tools/build.py --source ../qemu-10.2.4 --subprojects /home/a/z63-qemu-work/subprojects --jobs 12
wsl.exe --exec python3 tests/m2_menu_regression.py
wsl.exe --exec python3 tests/m3_lens_sd_lv.py
wsl.exe --exec python3 tests/smoke_z502.py --count
wsl.exe --exec python3 tests/still_z502.py
python tools/check_project.py
```

Commit on branch `m3/z502-shutter-lens` and report commit hash, file list, and real test outputs.
