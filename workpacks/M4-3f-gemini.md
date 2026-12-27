# Workpack M4-3f (Gemini #1 — Mainline) — `zf-qemu` `Z9_1508_GROUP` & `SENSOR-IF` Zf-Only Config Parity Spec

- **Base**: `main` (latest commit)
- **Hard Scope Rule**: Create ONLY 1 new file: `docs/evidence/M4-3f-sensorif-zf-parity.md` (≤ 65 lines). Pure source-code reading across `F:\qwen3.8\nikonea\zf-qemu` and `F:\qwen3.8\nikonea\z502-c103-qemu` (NO 80 MB firmware binary reading, NO WSL/git commands needed). Do NOT modify any existing files.

## Mainline Goal
In `M4-2p`, Z50II cold boot logged **12 `Z9_1508_GROUP` unmodeled output** lines and `SIO 7` unclocked; in `M4-2q`, you identified that `zf-qemu` enables several Zf-only `SENSOR-IF` (`nikon-z63.c:4874-4895,4986-4995`) and `z9lab` (`nikon-z63-z9lab.c/h`) output/clock/statistics paths that are currently gated off on `nikon-z502-c103`.

## Source Audit Tasks (Cite Exact `file:line`)
1. **`Z9_1508_GROUP` unmodeled output path**: locate the exact `error_report` / `Z9_1508_GROUP` handler in `zf-qemu/qemu/hw/arm/nikon-z63-z9lab.c` and explain what triggers `unmodeled output`, how `zf-qemu` configures/models those outputs (group number, output index, register offset, IRQ/callback), and why `nikon-z502-c103` hits it 12 times.
2. **Zf-only `SENSOR-IF` & `DEV199` register gates**: inspect `nikon-z63.c:4860-5010` and `nikon-z63-z9lab.h:645-715` to list every Zf-only `SENSOR-IF` / `DEV199` / `zf_still` / `event1508-programmed-clock-model` check that explicitly tests `nikon-zf` (excluding `nikon-z502-c103`).
3. **Minimal Patch Design Spec**: propose the smallest clean, modular patch design (which header/patch files, zero guesswork, keeping Z63/Zf untouched) should `M4-3c` confirm that enabling `sio-sink=9:8:7` / Sensor-IF clocks / `zf-still` outputs unblocks `bit 92` or clears the 12 `Z9_1508_GROUP` warnings.

## Deliverable
- Write `docs/evidence/M4-3f-sensorif-zf-parity.md` (≤ 65 lines, crisp table + exact `file:line` citations + minimal patch spec). No firmware bytes or private host paths.
