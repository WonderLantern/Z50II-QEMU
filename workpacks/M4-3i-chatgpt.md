# Workpack M4-3i (ChatGPT #2) — Live Trace of Sensor-IF `0x15083408/18` Lane Bitmaps, `INTID 0xfe`, and `0x040D0001`/`0x040D0017` Context

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-3i`
- **Branch**: `m4/trace-1508-lanes-and-040d`
- **Framing**: Pure open-source GPL-2.0 QEMU 10.2.4 read-only TCG diagnostics.
- **Zero Rebuild Required**: Reuse `../z502-c103-m3-4l/.local/build` (QEMU 10.2.4) and a fresh copy of the M3-4l native-formatted 4 GiB SD card (`NIKON Z50_2`). Do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Context (`M4-3d` + `M4-3f`)
- `M4-3f` showed `Z9_1508_GROUP` prints `bitmap=0` only because QEMU clears `s->event_group_1508[group]` before logging, hiding the real 15-bit channel lane bitmap the C1.03 firmware wrote to `0x15083408` (START) and `0x15083418` (STOP)!
- Knowing which Sensor-IF channels (`ch 0..14`) C1.03 actually arms — and whether `INTID 0xfe` fires — tells us immediately whether `event1508-programmed-clock-model` is needed for C1.03.

## Read-Only Live Trace Goals
Boot once (`lens=on,G0=0,C12=1,mcu-mode-adc=1531,sio-sink=9:8:7`, real MCU, formatted SD copy) to M-mode DX HUD (~6 s) with a lightweight read-only TCG plugin:
1. **Sensor-IF group writes (`0x15083408`, `0x1508340c`, `0x15083418`, `0x1508341c`)**: log every write's guest PC, virtual time, offset, and exact 32-bit value (revealing the exact 15-bit channel bitmap C1.03 starts/stops!).
2. **`0x40F75054` hits for `w0 == 0x040D0001` and `w0 == 0x040D0017`**: log CPU, `x0..x4`, `LR`, and first 32 bytes of `x1` (if valid RAM pointer).
3. **GIC `INTID 0xfe` (254) and `INTID 0x107` (263)** delivery counts during boot → HUD (via QEMU `-d int` or minimal IRQ handler hook if cheaper).

## Deliverables
- `docs/evidence/M4-3i-1508-lanes-and-040d.md` (≤ 45 lines, exact `0x15083408/18` lane bitmaps + `0x040D0001/17` context + `INTID 0xfe/0x107` counts; raw logs stay under `.local/m4-3i/`).
- Run `python tools/check_project.py` → PASS, then commit on `m4/trace-1508-lanes-and-040d`.
