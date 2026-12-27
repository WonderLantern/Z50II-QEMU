# Workpack M4-2o (ChatGPT #1) — Live Trace of `0x40F4052C` Enclosing Function & Sibling `0x40F55CAC` Callers

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-2o`
- **Branch**: `m4/trace-40f4052c-and-siblings-live`
- **Framing**: Pure open-source GPL-2.0 QEMU 10.2.4 read-only TCG diagnostics.
- **Zero Rebuild Required**: Reuse the already-built QEMU 10.2.4 binary from `../z502-c103-m3-4l/.local/build` and a fresh copy of the M3-4l native-formatted 4 GiB SD card (`NIKON Z50_2`). Do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Context (`M4-2k` + `M4-2l`)
- `[0x0A03CE2F10] = 0x000BFE00` at HUD steady-state already has bits `9,14,16,19`, and ONLY lacks **`bit 5 (0x20)`**, whose sole caller in the firmware is **`0x40F4052C`**.

## Read-Only Live Trace Goals
Boot once (`lens=on,G0=0,C12=1,mcu-mode-adc=1531`, real MCU, formatted SD copy) to M-mode DX HUD (plus 1 s half + 0.5 s full press) using a lightweight read-only TCG plugin hooking:
1. **`0x40F4052C`** AND the entry point of its enclosing function (locate entry statically in 1 second by scanning backward from `0x40F4052C` to its prologue `stp x29,x30` / `sub sp`, and hook both entry and `0x40F4052C` so we know immediately whether the enclosing function is NEVER called vs called and returning early!).
2. **All sibling low-bit / key `0x40F55CAC` callers** from `M4-2l`:
   - `0x40F3CC10` (`bit 0`), `0x40F40C8C` (`bit 0`), `0x40F40CA8` (`bit 1`), `0x40F40CCC` (`bit 2`), `0x40F55764` (`bit 3`), `0x40F55830` (`bit 4`), `0x40F4052C` (`bit 5`), `0x40F44A74` (`bit 14`), `0x40F60010` (`bit 9`).
   - Also check `0x40F39050` (the caller of the 2 `w0=0x10000` hits seen in `M4-2k`).
3. If `0x40F4052C`'s enclosing function IS entered, log its `x0..x3`, `LR`, and which branch exits early before `0x40F4052C`.

## Deliverables
- `docs/evidence/M4-2o-40f4052c-live.md` (≤ 45 lines, crisp hit-count table + early-exit branch if entered; raw logs stay under `.local/m4-2o/`).
- Run `python tools/check_project.py` → PASS, then commit on `m4/trace-40f4052c-and-siblings-live`.
