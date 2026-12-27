# Workpack M2-2d (ChatGPT) — Wire Z50II FT5x-Style I2C Touch (`0x38`, 720×480) & Zf-Compatible Eye Sensor (`bank3/0x38` + `GPIO44`)

> **Project**: Open-source QEMU 10.2.4 (`GPL-2.0-or-later`) machine model `nikon-z502-c103`
> **Workspace**: `f:\qwen3.8\nikonea\z502-c103-qemu` (create an isolated git worktree on branch `m2/z502-touch-eye`, e.g. `../z502-c103-m2-2d`, based on latest `main`)

## 1. Objective (Pure Open-Source QEMU Device Modeling)

Complete **M2-2** for `nikon-z502-c103` by adding:
1. The Z50II rear touch controller model (`qemu/hw/arm/nikon-z502-touch.h`) matching `.local/specs/M2-2c-touch-proto-spec.md` (I2C bank 0, 7-bit address `0x38`, FT5x06-like register protocol, `720×480` coordinate space, `EXT_INT_14` on `port3/bit14`, `PWR=port7/bit10`, `RST=port3/bit0`), wired to the machine's `touch` QMP property and QEMU multi-touch input.
2. The Zf-compatible eye sensor (`nikon-zf-eye.h` GPIO44 `port3/bit13` / `EXT_INT_13` + `nikon-zf-eye-i2c.h` I2C `bank 3 / 0x38`) enabled on `nikon-z502-c103` so the guest no longer logs `bank3/0x38` I2C NACKs during boot and supports QMP eye near/far switching.

## 2. Authoritative Input Specifications & References

1. Clean hardware specifications (read first):
   - `.local/specs/M2-2-touch-eye-spec.md`
   - `.local/specs/M2-2c-touch-proto-spec.md`
2. Reference headers in `../zf-qemu/qemu/hw/arm/`:
   - `nikon-z63-touch.h` (how QMP `touch` property, multi-touch handler, and `EXT_INT_14` hook into `nikon-z63.c`)
   - `nikon-zf-eye.h` and `nikon-zf-eye-i2c.h` (exact GPIO44 `port3/bit13` + I2C `bank 3 / 0x38` eye sensor implementation)
   - `nikon-z63.c` (how `is_zf` enables `zf-eye` / `zf-eye-i2c` and how `nikon-z63-touch.h` is dispatched on I2C bank 0)

## 3. Deliverables & Constraints

1. **New modular header `qemu/hw/arm/nikon-z502-touch.h`**:
   - I2C `bank 0`, 7-bit address `0x38` (strictly for `nikon-z502-c103`; keep `nikon-z63`/`nikon-zf` at `0x55` unchanged).
   - Power (`port7/bit10` active-high) and Reset (`port3/bit0` active-low) tracking; clearing `RST` resets device state cleanly.
   - Register responses matching `.local/specs/M2-2c-touch-proto-spec.md`:
     - `0xA6` read (1B): return `0x04` (ready without entering recovery).
     - `0x8A` read (1B): return `0xAA` (periodic health-check pass).
     - `0x02` read (1B): active touch point count `n` (`0..9`; `0` on release).
     - `0x03` read (`6*n` bytes): FT5x06 6-byte records per point:
       `b0 = (event << 6) | ((x >> 8) & 0x0f)`, `b1 = x & 0xff`,
       `b2 = ((id & 0x0f) << 4) | ((y >> 8) & 0x0f)`, `b3 = y & 0xff`,
       `b4 = weight`, `b5 = 0`.
     - Coordinate range `0..720` × `0..480` (scaling QEMU `0..0x7fff` multi-touch input to `720×480` and accepting direct `x:y` QMP `touch` strings).
     - Assert/release `EXT_INT_14` (`port3/bit14` falling edge) when touch state changes while powered and not in reset.
2. **New minimal patch `qemu/z502-touch-eye.patch`** (appended to `tools/build.py` `PATCHES` + `nikon-z502-touch.h` synced in `sync_board()`, update `tests/test_build.py`):
   - Dispatch `nikon-z502-touch.h` on `nikon-z502-c103` instead of `0x55` Z63 touch.
   - Enable Zf eye sensor (`nikon-zf-eye.h` + `nikon-zf-eye-i2c.h`) on `nikon-z502-c103` with QMP properties (same property contract as `nikon-zf`).
   - **Zero regression** on `nikon-z63` and `nikon-zf`.
   - Do **NOT** modify existing patches (`z502-sd.patch`, `still-0059-0060.patch`, `z502-matrix.patch`, `z502-dx-sensor.patch`).
3. **Tests**:
   - Host unit test (`tests/test_touch_z502.py`, runs under `python tools/check_project.py` on Windows): verify FT5x06 6-byte record encoding/decoding, `0xA6`/`0x8A` responses, `720×480` coordinate bounds, and reset/power gating.
   - WSL integration test (`tests/touch_eye_z502.py`):
     1. Cold boot `nikon-z502-c103` and verify **zero** `bank 3` `0x38` I2C NACKs in QEMU stderr (confirming eye sensor I2C responds).
     2. Confirm QMP eye-sensor property toggling (`near` / `far`) succeeds with 0 unmodeled MMIO.
     3. After clearing startup prompt to HUD (`mcu-keys=full`), send a QMP `touch` tap (e.g. `360:240` then `up`) and confirm guest completes cleanly with 0 unmodeled MMIO (and verify touch controller registers were read / no I2C NACK on `bank 0` `0x38`).
4. **Strict Boundaries**:
   - Do **NOT** modify `project/roadmap.json` or `dashboard/index.html`.
   - Do **NOT** commit `.local/` files or screenshots/logs.

## 4. Verification Commands

```powershell
wsl.exe --exec python3 tools/build.py --source ../qemu-10.2.4 --subprojects /home/a/z63-qemu-work/subprojects --jobs 12
wsl.exe --exec python3 tests/touch_eye_z502.py
wsl.exe --exec python3 tests/inputs_z502.py
wsl.exe --exec python3 tests/sensor_z502.py
wsl.exe --exec python3 tests/smoke_z502.py --count
wsl.exe --exec python3 tests/still_z502.py
wsl.exe --exec python3 tests/sd_z502.py
python tools/check_project.py
```

Commit on branch `m2/z502-touch-eye` and report commit hash, file list, and real test outputs.
