# Workpack M4-4f (ChatGPT #1) — Live Trace of `0x04270101` Dispatch Target & `0x40F82870/0x40F828CC/0x40F82538` (`0→1` Gate)

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-4f`
- **Branch**: `m4/trace-04270101-and-40f82538`
- **Framing**: Pure open-source GPL-2.0 QEMU 10.2.4 read-only TCG diagnostics.
- **Zero Rebuild Required**: Reuse `../z502-c103-m3-4l/.local/build` (QEMU 10.2.4) and a fresh copy of the M3-4l native-formatted 4 GiB SD card (`NIKON Z50_2`). Do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Context (`M4-3d` + `M4-4c` + `M4-4e`)
- `M4-4e` proved `0x40F7672C` (`0x44C8EDC0[43]`) is mapped to `0x40F751AC` window `w0 = 0x04270101`, and `M4-3d` ALREADY saw `0x04270101` arrive once at `0x40F75054` — yet `0x40F7672C` had **0** hits!
- Meanwhile `M4-4c` proved `[0x0A03CE8470 + 0x10]` stays at `0`, and `M4-4e` proved the ONLY `0 → 1` transition is callback `0x40F828CC` (registered by `0x40F82870`, gated by `0x40F82538() == 1`).

## Read-Only Live Trace Goals (Single 7 s Cold Boot to M-Mode HUD)
Boot once (`lens=on,G0=0,C12=1,mcu-mode-adc=1531,sio-sink=9:8:7`, real MCU, formatted SD copy) to M-mode DX HUD with a minimal read-only TCG plugin hooking:
1. **`0x40F75054`** (when `w0 == 0x04270101`) AND **`0x40F751CC`** (`br x8`): log `x8` (exact jump target loaded from `[0x0A02AE1100]`) and HMP/TCG read of `[0x0A02AE1100]` (first 4 u64 entries) so we see immediately where `0x04270101` actually jumped!
2. **`0x40F82870`** (registers `0→1` callback), **`0x40F828CC`** (`0→1` callback), **`0x40F82538`** (entry & return `w0`), **`0x40F82A6C`** (`1→2`), **`0x40F82B24`** (`2→3` reg), **`0x40F82B7C`** (`2→3` cb): log exact hit counts, `LR`, and `0x40F82538` return values!

## Deliverables
- `docs/evidence/M4-4f-04270101-and-40f82538.md` (≤ 45 lines, crisp tables + exact `0x40F751CC` jump target & `0x40F82538` return values; raw logs stay under `.local/m4-4f/`).
- Run `python tools/check_project.py` → PASS, then commit on `m4/trace-04270101-and-40f82538`.
