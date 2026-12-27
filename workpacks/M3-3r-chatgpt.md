# Workpack M3-3r (ChatGPT) — Confirm Live Mask at `0x08032c70`, Fix Z50II Shutter Sensor Pins/Start State, & Re-Verify M2-3 / M3-3

> **Project**: Open-source QEMU 10.2.4 (`GPL-2.0-or-later`) machine model `nikon-z502-c103`
> **Workspace**: `f:\qwen3.8\nikonea\z502-c103-qemu` (create an isolated git worktree on branch `m3/fix-shutter-start-state`, e.g. `../z502-c103-m3-3r`, based on latest `main`)

## 1. Objective (Break the `status=6 / 0x39` Startup Lock & Re-Run M2-3 / M3-3)

`M3-3p` and `M3-3q` pinpointed an exact, testable contradiction at `t = 1.8616s`:
- Twice right before loading `status=6` at `0x0803c176`, MCU `0x08032c70` calls `0x0804374c(gpio, mask)` reading `GPIOC IDR = 0x1b12` (`MODER = 0x4444a1a4`, where `PC6/PC7` are AF `10` with IDR `0/0`, while `PC9/PC11` are OUTPUT `01` with IDR `1/1`).
- `0x0803c160` checks `0x803bed4(0)` (expecting **start state `0`**, NOT `2`!) and only jumps to `0x0803c176` (`status=6`) when `0x803bed4(0)` returns `0`.

Execute this fast 2-step plan:

### Step 1: 1-Line Live Mask Verification (2.5s Boot)
- Using the existing `.local/` TCG probe pattern from `M3-3p`, log `(R0, R1)` at `PC=0x08032c70` (right before `bl 0x0804374c`) and `(R0)` at `PC=0x0803c166` (`cbz r0, 0x0803c172`) during a 2.5s cold boot.
- This immediately proves with 100% certainty:
  - What exact GPIO base (`R0`) and pin mask (`R1`) the firmware actually reads at `0x08032c70` (e.g., `0x40`/`0x80` = `PC6/PC7`, or `0x200`/`0x800` = `PC9/PC11`, or another port/pin).
  - What physical levels (`0/0`, `0/1`, `1/0`, or `1/1`) make `0x0803c166` return `R0 != 0` so `status=6` is NEVER emitted!

### Step 2: Fix `nikon-z502-shutter-lens.h` & `qemu/z502-shutter-lens.patch` + Full Re-Verification
- Update `qemu/hw/arm/nikon-z502-shutter-lens.h` and `qemu/z502-shutter-lens.patch` (and `tests/shutter_lens_z502_contract.c` / `tests/test_shutter_lens_z502.py`) strictly for `nikon-z502-c103` (zero change to `nikon-z63` or `nikon-zf`) to drive the exact verified shutter sensor pins and verified initial state (and matching TIM capture input — e.g. `TIM3 TI1/TI2` if `PC6/PC7`, or `TIM4` if `PC9/PC11`).
- Rebuild QEMU 10.2.4 via `tools/build.py`.
- Verify:
  1. Cold boot (`2.5s` / `15s`) no longer emits EX→EG `9/2/1 status=6` (or report the new exact `9/2/1` payload and whether cold boot lands directly on the shooting HUD without pressing `full`!).
  2. Re-run `tests/m2_menu_regression.py` (check menu exit, DISP, eye sensor, 3× cold boot).
  3. Re-run `tests/m3_lens_sd_lv.py` (check lens SIO 3 frames, DX Live View, 4 GiB native SD format).
  4. Re-run core regression (`smoke_z502.py --count`, `inputs_z502.py`, `touch_eye_z502.py`, `sd_z502.py`, `sensor_z502.py`, `tenc_z502.py`, `still_z502.py`, `battery_z502.py`, `check_project.py`).
- Update `docs/evidence/M2-3-menu-regression.md` and `docs/evidence/M3-3-liveview-sd.md` (and note the exact verified `0x08032c70` `R0/R1` mask).

## 2. Strict Boundaries

- Do **NOT** modify `project/roadmap.json`, `dashboard/index.html`, or `z502_webui/`.
- Do **NOT** use fake MCU replies or `guest_writes`.
- Do **NOT** commit `.local/` files.

## 3. Verification Commands

```powershell
wsl.exe --exec python3 tools/build.py --source ../qemu-10.2.4 --subprojects /home/a/z63-qemu-work/subprojects --jobs 12
wsl.exe --exec python3 tests/m2_menu_regression.py
wsl.exe --exec python3 tests/m3_lens_sd_lv.py
wsl.exe --exec python3 tests/smoke_z502.py --count
wsl.exe --exec python3 tests/still_z502.py
python tools/check_project.py
```

Commit on branch `m3/fix-shutter-start-state` and report commit hash, verified `(R0, R1)` at `0x08032c70`, new `9/2/1` status byte, and real test outputs.
