# Workpack M4-3g (ChatGPT #1) — Zero-Rebuild `z9-capture-props` Live Test (`event1508-programmed-clock-model` + `primary-d980-live-single-model` + `statistics-model`)

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-3g`
- **Branch**: `m4/z9-capture-props-live-test`
- **Framing**: Pure open-source GPL-2.0 QEMU 10.2.4 integration experiment (read-only on QEMU source).
- **Zero Rebuild Required**: Reuse `../z502-c103-m3-4l/.local/build` (QEMU 10.2.4) and fresh copies of the M3-4l native-formatted 4 GiB SD card (`NIKON Z50_2`). Do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Motivation (`M4-3f` + `M4-3c`)
- `M4-3f` explained why `M4-3c` Run 2/3 failed: `event1508-programmed-clock-model=on`, `primary-d980-live-single-model=on`, `raw-pipeline-input-pair-model=on`, and `statistics-model=on` are NOT top-level `-machine` properties — they are semicolon-separated entries inside **`-machine z9-capture-props="..."`** (which replaces `z63_z9lab_default_props` in `zf-qemu/qemu/hw/arm/nikon-z63-z9lab.h:148-243,625-627`)!
- Therefore we have NOT yet tested them live on Z50II!

## Two Controlled Zero-Rebuild Runs (< 5 min total)
First, extract the exact full `z63_z9lab_default_props` string from `../zf-qemu/qemu/hw/arm/nikon-z63-z9lab.h:148-243` (replacing newlines/whitespace into a single valid semicolon-separated string). Common baseline: `z9-capture=on,sio-sink=9:8:7,lens=on,G0=0,C12=1,mcu-mode-adc=1531,battery-standin=on`, real MCU (`-smp 4,maxcpus=5`), DX 5600×3728 RGGB14 bars, fresh formatted SD copy.
1. **Run 1 (Default + Programmed Clock + Live-Single D980)**:
   - Pass `z9-capture-props="<full_default>;event1508-programmed-clock-model=on;primary-d980-live-single-model=on"`.
   - Boot to M-mode DX HUD (or record earliest stop/error), read HMP `[0x0A03CE2F10]` (bit 5) and `[0x0A03CF1134]` (`bit 92`), inspect HUD shutter speed / aperture, and run `half` (1 s) → `half+full` (0.5 s) → release (3 s), recording D980 / TENC / SD writes.
2. **Run 2 (Add `raw-pipeline-input-pair-model=on;statistics-model=on`)**:
   - Pass `z9-capture-props="<full_default>;event1508-programmed-clock-model=on;primary-d980-live-single-model=on;raw-pipeline-input-pair-model=on;statistics-model=on"` (if any single prop causes an unknown-MMIO stop or property error, record exact stop PC/address and test without that single prop).
   - Repeat the same HMP + HUD + shutter check.

## Deliverables
- `docs/evidence/M4-3g-z9-capture-props-live.md` (≤ 45 lines, crisp comparison table for Run 1 & Run 2 + exact `[0x0A03CE2F10]`, `bit 92`, HUD shutter speed, and D980/SD results; raw logs stay under `.local/m4-3g/`).
- Run `python tools/check_project.py` → PASS, then commit on `m4/z9-capture-props-live-test`.
