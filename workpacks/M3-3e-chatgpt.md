# Workpack M3-3e (ChatGPT #1) — Wire Z50II Lens Serial to `SIO 5` (`0x0E700500`) & Verify Live Lens Frames + Shutter Trace

> **Project**: Open-source QEMU 10.2.4 (`GPL-2.0-or-later`) machine model `nikon-z502-c103`
> **Workspace**: `f:\qwen3.8\nikonea\z502-c103-qemu` (create an isolated git worktree on branch `m3/lens-sio5`, e.g. `../z502-c103-m3-3e`, based on latest `main`)

## 1. Objective (Pure Open-Source QEMU Hardware Wiring)

Per `.local/specs/M3-3d-err-and-lens-sio-spec.md`, `nikon-z502-c103` uses **SIO instance 5** (`0x0E700500`) for lens communication rather than Z63's hardcoded `Z63_LENS_SIO = 3` (`0x0E700300`), while `RDY` (`pin41 / port3 bit10 / EXT_INT_10`) and `REQ` (`pin58 / port4 bit11`) are identical to Z63.

1. **Wire Z50II Lens Peer to `SIO 5`**:
   - Update `qemu/hw/arm/nikon-z502-shutter-lens.h` and `qemu/z502-shutter-lens.patch` so `nikon-z502-c103` attaches `s->lens` to **SIO instance 5** (while keeping `nikon-z63` and `nikon-zf` on **SIO instance 3** with zero behavior change).
   - Verify in `tests/m3_lens_sd_lv.py` (with `lens=on` and `D5=0`) that:
     - `Z63_SIO: instance 5 has TX words and no peer to clock them` disappears (`0` occurrences).
     - `Z63_LENS` exchanges real frames with the guest (`frames > 0`, `headers > 0`).
2. **Capture Bounded Shutter Drive Telemetry (Diagnostic Log Only)**:
   - Add a bounded one-shot/rate-limited trace (e.g. `<= 8` lines when `Z502_SHUTTER_TRACE=1` env var is set, default off so normal logs stay clean) in the Z50II shutter tick showing `(PB11_mode/odr, PC1_mode/odr, TIM2_cr1/ccer/ccr2, TIM3_cr1/ccer/ccr2, PC9/PC11_idr)` whenever TIM2 or TIM3 CCR2 is non-zero, so we immediately see what the guest MCU writes during boot and menu exit.
3. **Re-Run M3-3 & M2-3 Checks**:
   - Check whether connecting `SIO 5` lens frames resolves the Live View center black screen, SD format, or startup/menu-exit Err, and update `docs/evidence/M3-3-liveview-sd.md` honestly with the exact observed results (lens frame counts, SIO 5 warning count, shutter trace summary, HUD/Live View/SD format outcome).

## 2. Authoritative Specification & References

- `.local/specs/M3-3d-err-and-lens-sio-spec.md`
- `qemu/hw/arm/nikon-z502-shutter-lens.h`
- `qemu/z502-shutter-lens.patch`
- `../zf-qemu/qemu/hw/arm/nikon-z63-lens.h` (`Z63_LENS_SIO`)
- `tests/m3_lens_sd_lv.py`

## 3. Strict Boundaries

- Do **NOT** modify `project/roadmap.json`, `dashboard/index.html`, `z502_webui/`, or `tools/m4_capture_runner.py` / `tools/m5_*`.
- Do **NOT** change `nikon-z63` or `nikon-zf` SIO 3 lens behavior.
- Do **NOT** commit `.local/` files.

## 4. Verification Commands

```powershell
wsl.exe --exec python3 tools/build.py --source ../qemu-10.2.4 --subprojects /home/a/z63-qemu-work/subprojects --jobs 12
wsl.exe --exec python3 tests/m3_lens_sd_lv.py
wsl.exe --exec python3 tests/smoke_z502.py --count
wsl.exe --exec python3 tests/still_z502.py
wsl.exe --exec python3 tests/sd_z502.py
wsl.exe --exec python3 tests/battery_z502.py
python tools/check_project.py
```

Commit on branch `m3/lens-sio5` and report commit hash, file list, lens frame count, SIO 5 warning count, and real test outputs.
