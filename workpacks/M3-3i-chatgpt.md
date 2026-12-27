# Workpack M3-3i (ChatGPT #2) — Restore Z50II Lens Serial to `SIO 3` (`0x0E700300`) & Verify Lens Trace

> **Project**: Open-source QEMU 10.2.4 (`GPL-2.0-or-later`) machine model `nikon-z502-c103`
> **Workspace**: `f:\qwen3.8\nikonea\z502-c103-qemu` (create an isolated git worktree on branch `m3/lens-sio3-restore`, e.g. `../z502-c103-m3-3i`, based on latest `main`)

## 1. Objective (Pure Open-Source QEMU Hardware Wiring Fix)

`M3-3g` proved statically that `nikon-z502-c103`'s EXPEED RTOS lens driver (`0x41143750`) uses **SIO instance 3** (`0x0E700300`, same as Z63/Zf), while `SIO 5` (`pc=0xffff00000045a15c`) belongs to CPU3 Linux.

1. **Restore Z50II Lens Serial Instance to `SIO 3`**:
   - Update `qemu/hw/arm/nikon-z502-shutter-lens.h` and `qemu/z502-shutter-lens.patch` so `nikon-z502-c103` attaches `s->lens` back to **SIO instance 3** (keeping Z50II's verified `PD5` active-low lens detect, `PD3/PF1/PF5/PG8` lens power, Z50II shutter pins, and `Z502_SHUTTER_TRACE` intact).
2. **Add Bounded Optional Lens Diagnostic Trace (`Z502_LENS_TRACE=1`, default off)**:
   - When `Z502_LENS_TRACE=1` is set, log up to 8 bounded lines when `z63_lens_power` toggles or `SIO 3` sees TX/REQ activity, so we can confirm whether the guest ever asserts `REQ` (`pin58 / port4 bit11`) or clocks `SIO 3` while `lens=on, D5=0`.
3. **Run WSL Verification**:
   - Rebuild QEMU 10.2.4 via `tools/build.py`.
   - Run `tests/m3_lens_sd_lv.py` with `Z502_LENS_TRACE=1` and report exact lens power/REQ/SIO3 observations in `docs/evidence/M3-3-liveview-sd.md`.
   - Run full quick regression (`smoke_z502.py --count`, `sd_z502.py`, `sensor_z502.py`, `tenc_z502.py`, `still_z502.py`, `battery_z502.py`, `inputs_z502.py`, `check_project.py`).

## 2. Strict Boundaries

- Do **NOT** modify `project/roadmap.json`, `dashboard/index.html`, `tools/run_smoke_suite.py`, or `z502_webui/`.
- Do **NOT** commit `.local/` files.

## 3. Verification Commands

```powershell
wsl.exe --exec python3 tools/build.py --source ../qemu-10.2.4 --subprojects /home/a/z63-qemu-work/subprojects --jobs 12
wsl.exe --exec python3 tests/smoke_z502.py --count
wsl.exe --exec python3 tests/still_z502.py
wsl.exe --exec python3 tests/sd_z502.py
wsl.exe --exec python3 tests/battery_z502.py
python tools/check_project.py
```

Commit on branch `m3/lens-sio3-restore` and report commit hash, file list, and real test outputs.
