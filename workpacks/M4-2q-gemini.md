# Workpack M4-2q (Gemini #1 — Mainline) — Hardware Event & Interrupt Signal Parity Audit (`zf-qemu` / `z63-qemu` vs `z502-c103-qemu`)

- **Base**: `main` (latest commit)
- **Hard Scope Rule**: Create ONLY 1 new file: `docs/evidence/M4-2q-hw-signal-parity.md` (≤ 65 lines). Do NOT modify any existing files (`qemu/`, `tools/`, `tests/`, `project/roadmap.json`, `dashboard/index.html`).

## Mainline Goal (Unblock `bit 92` / M4 First Still Capture)
- `nikon-z502-c103` now has M0–M3 100% PASS (real MCU, DX 5600×3728 Live View, 4×DISP, native 4 GiB FAT32 SD, 223 valid Z-mount lens frames), yet EG `bit 92` stays `1` because `[0x0A03CE2F10]` never receives `bit 5 (0x20)` (and HUD M-mode shutter speed stays blank).
- Audit **every hardware-to-EG event/interrupt/protocol signal** present in `F:\qwen3.8\nikonea\zf-qemu` and `F:\qwen3.8\nikonea\z63-qemu` vs `F:\qwen3.8\nikonea\z502-c103-qemu/qemu/*.patch` and `qemu/hw/arm/nikon-z502-*.h`:
  1. **EXT_INT & GPIO wires (`nikon-z63.c`, `nikon-zf.c`, `nikon-z502-c103.c`)**: list every pin/EXT_INT/wire hooked on Z6III/Zf vs Z50II (check any missing wire beyond the 6 handshake/capture-sync lines + shutter contacts + lens RDY/REQ + eye sensor + touch INT).
  2. **I2C devices (`nikon-z63-i2c.h` / `nikon-z63.c`)**: compare every I2C bank/address emulated on Z6III/Zf (e.g., `bank0 0x3e`, `bank3 0x48`, `bank3 0x38`, RTC/IMU/power/touch) vs what Z50II mounts or skips!
  3. **SIO instances & `sio-sink` (`nikon-z63-sio.h`, `nikon-z63.c`)**: compare all SIO peers/sinks enabled on Z6III/Zf vs Z50II (especially `SIO 5`, `SIO 7/8/9`, audio/lens/MCU).
  4. **Sensor-IF / D980 / LiveView VBlank & Frame-Done IRQs (`nikon-z63-z9lab.c`, `nikon-z9-d980.h`, `still-0059-0060.patch`, `zf_qemu/runtime.py`)**: check every `zf-still` / `z9-capture` / `statistics` / `vblank` / `frame-done` property that `zf-qemu` enables by default in `runtime.py` vs what `nikon-z502-c103` currently runs with!
  5. **Ranked Top-5 Missing/Divergent Hardware Signals**: list exact file:line citations and which one is most likely to keep `FrontEndService` / shutter speed / `bit 92` uninitialized.

## Deliverable
- Write `docs/evidence/M4-2q-hw-signal-parity.md` (≤ 65 lines, crisp parity table + Top-5 ranked hardware deltas with exact `file:line` citations). No firmware bytes or private paths.
