# Workpack M4-5j (ChatGPT #2) — Live Trace of `0x40caf908` Callers (`0x40cafe20` / `0x40cb0afc`) Masking `0x150c020c` Bit 5 at 3.691 s

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-5j`
- **Branch**: `m4/trace-40caf908-bit5-mask`
- **Framing**: Pure open-source GPL-2.0 QEMU 10.2.4 read-only TCG diagnostics.
- **Zero Rebuild Required**: Reuse `../z502-c103-m3-4l/.local/build` (QEMU 10.2.4) and a fresh copy of the M3-4l native-formatted 4 GiB SD card (`NIKON Z50_2`). Do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Context (`M4-5e` + `M4-5g`)
- `M4-5e` proved C1.03 enables `0x150c020c` bit 5 at `3.603 s`, ACKs 4 Statistics frames, and then **explicitly masks bit 5 OFF at `3.691 s` via `0x40c207c8`**, never re-enabling it.
- `M4-5g` proved the ONLY paths that toggle `0x150c020c` bit 5 are `0x40caf908`: enable (`w1=1`) at `0x40caf8e0`, `0x40cafd40`, `0x40cb0878`; disable (`w1=0`) at **`0x40cafe20`** and **`0x40cb0afc`**.

## Read-Only Live Trace Goals (Single 6 s Cold Boot to M-Mode HUD)
Boot once (`lens=on,G0=0,C12=1,mcu-mode-adc=1531,battery-standin=on,sio-sink=9:8:7`, real MCU, formatted SD copy) with a minimal read-only TCG plugin hooking:
1. **`0x40caf908`** (entry: log virtual ns, CPU, `x0`, `w1`, `LR`) AND its 5 callers: **`0x40caf8e0`**, **`0x40cafd40`**, **`0x40cb0878`** (enable), **`0x40cafe20`**, **`0x40cb0afc`** (disable).
2. **`0x40caef14`** (the bit 5 consumer inside `0x40caead4` that calls `0x40cb0eac` / `0x40d309b4(0x0a302cb60, 0x200000)`): log hit count and virtual ns across the 4 ACKed frames!
3. Capture the caller `LR` (and one frame up via `x29` if valid) of the exact call at `~3.69 s` that disables bit 5!

## Deliverables
- `docs/evidence/M4-5j-40caf908-live.md` (≤ 45 lines, chronological table of all `0x40caf908` enable/disable hits & `0x40caef14` counts; raw logs stay under `.local/m4-5j/`).
- Run `python tools/check_project.py` → PASS, then commit on `m4/trace-40caf908-bit5-mask`.
