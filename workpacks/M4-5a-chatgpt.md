# Workpack M4-5a (ChatGPT #1) — Live Write-Watchpoint on `0x0A03CF1134` (`bit 92`) to Catch the Exact First Setter

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-5a`
- **Branch**: `m4/watch-bit92-first-setter`
- **Framing**: Pure open-source GPL-2.0 QEMU 10.2.4 read-only TCG memory write-watchpoint diagnostics.
- **Zero Rebuild Required**: Reuse `../z502-c103-m3-4l/.local/build` (QEMU 10.2.4) and a fresh copy of the M3-4l native-formatted 4 GiB SD card (`NIKON Z50_2`). Do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Goal (Direct First-Scene Capture)
Instead of climbing further up the `clrA(92)` recovery chain, catch **the exact moment `bit 92` (`0x0A03CF1134`, bit 28 = `0x10000000`) is FIRST written from `0` to `1` during cold boot!**
Boot once (`lens=on,G0=0,C12=1,mcu-mode-adc=1531,battery-standin=on,sio-sink=9:8:7`, real MCU, formatted SD copy) to M-mode DX HUD (~7 s) with:
1. A lightweight read-only TCG memory-write watchpoint on physical address **`0x0A03CF1134`** (size 1–8 B overlap): log EVERY write's virtual time, CPU, guest PC, `LR (x30)`, `old_val → new_val` (read memory before/after or from store register), and `x0..x3`.
2. Also hook **`0x40FFC464`** (entry, log `w0` and `LR`), **`0x40FFC4FC`** (`setA(92)`), and the 3 sibling `setA(92)` sites from `M4-2h` (`0x41002784`, `0x41002AD4`, `0x41006D70`).
3. Load `z63log-c103.so` (or correlate virtual timestamp with `eg.log`) and extract the **10 EG log lines immediately preceding the first write that sets bit 28 (`0x10000000`)** on `0x0A03CF1134`!

## Deliverables
- `docs/evidence/M4-5a-bit92-first-setter.md` (≤ 45 lines, full table of every write to `0x0A03CF1134` with PC/LR/old→new + preceding 10 EG log lines; raw logs stay under `.local/m4-5a/`).
- Run `python tools/check_project.py` → PASS, then commit on `m4/watch-bit92-first-setter`.
