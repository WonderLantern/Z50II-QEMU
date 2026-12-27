# Workpack M3-1b (ChatGPT) — Take Over & Finish DX (5600×3728) Sensor Geometry Wiring on Latest `main`

> **Project**: Open-source QEMU 10.2.4 (`GPL-2.0-or-later`) machine model `nikon-z502-c103`
> **Workspace**: `f:\qwen3.8\nikonea\z502-c103-qemu` (create a clean git worktree on branch `m3/dx-sensor-finish`, e.g. `../z502-c103-m3-1b-finish`, based on latest `main`)

## 1. Objective

Take over and finish the DX `5600×3728` 14-bit RGGB sensor geometry wiring into QEMU for `nikon-z502-c103`. A draft implementation already exists in `../z502-c103-m3-1b` (based on an older `main` commit `673eb17`), which you may inspect and port cleanly onto the latest `main` patch stack without touching unrelated M2/M4 patches.

## 2. Reference Files to Inspect First

1. Already merged on `main`:
   - `qemu/hw/arm/nikon-z502-sensor-geometry.h` (authoritative DX `5600×3728` 14-bit RGGB geometry constants)
   - `tools/make_dx_bayer.py` and `tests/test_dx_bayer.py`
   - `tools/build.py` (current `PATCHES` stack includes `z502-sd.patch`, `still-0059-0060.patch`, `z502-matrix.patch`)
2. Existing draft in `../z502-c103-m3-1b`:
   - `../z502-c103-m3-1b/qemu/z502-dx-sensor.patch`
   - `../z502-c103-m3-1b/tests/sensor_z502.py`
   - `../z502-c103-m3-1b/tools/build.py`

## 3. Deliverables & Constraints

1. **`qemu/z502-dx-sensor.patch`** (clean LF patch that applies cleanly at the end of current `tools/build.py` `PATCHES` stack):
   - Wire `nikon-z502-sensor-geometry.h` (`5600×3728`, 14-bit RGGB, stride/frame-byte length validation) into `nikon-z9-d980.h` / sensor DMA packing path **scoped strictly to `nikon-z502-c103`** (`is_z502` or machine geometry field).
   - **Zero regression** on `nikon-z63` and `nikon-zf` (`6048×4032`).
   - Do **NOT** modify `still-0059-0060.patch`, `z502-sd.patch`, or `z502-matrix.patch`.
2. **`tools/build.py` & `tests/test_build.py`**:
   - Add `z502-dx-sensor.patch` to `PATCHES` and sync `nikon-z502-sensor-geometry.h` in `sync_board()` (update `tests/test_build.py` fixtures accordingly).
3. **`tests/sensor_z502.py`**:
   - WSL integration test verifying:
     1. Generating a temporary `5600×3728` 14-bit RGGB raw / `NZ9RAW1` frame via `tools/make_dx_bayer.py`.
     2. Loading it into `nikon-z502-c103` succeeds cleanly; wrong-size (e.g. `6048×4032`) raw image is rejected cleanly when DX geometry is enforced.
     3. Brief cold boot with synthetic DX Bayer attached has 0 `UNMODELLED` / `Z63_STOP` halts.
4. **Strict Boundaries**:
   - Do **NOT** modify `project/roadmap.json` or `dashboard/index.html`.
   - Do **NOT** commit `.local/` files or temporary patch-generator scripts.

## 4. Verification Commands

Run in the isolated worktree and report exact outputs:

```powershell
wsl.exe --exec python3 tools/build.py --source ../qemu-10.2.4 --subprojects /home/a/z63-qemu-work/subprojects --jobs 12
wsl.exe --exec python3 tests/sensor_z502.py
wsl.exe --exec python3 tests/smoke_z502.py --count
wsl.exe --exec python3 tests/still_z502.py
wsl.exe --exec python3 tests/sd_z502.py
wsl.exe --exec python3 tests/inputs_z502.py
python tools/check_project.py
```

Commit on branch `m3/dx-sensor-finish` (or fast-forward to local `main` if clean) and report commit hash, file list, and real test outputs.
