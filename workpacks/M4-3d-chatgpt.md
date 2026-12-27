# Workpack M4-3d (ChatGPT #2) — Live Trace of `0x40F75054` Message Switch & `Z9_1508_GROUP` Unmodeled Output Detail

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-3d`
- **Branch**: `m4/trace-40f75054-and-1508-group`
- **Framing**: Pure open-source GPL-2.0 QEMU 10.2.4 read-only TCG & log diagnostics.
- **Zero Rebuild Required**: Reuse `../z502-c103-m3-4l/.local/build` (QEMU 10.2.4) and a fresh copy of the M3-4l native-formatted 4 GiB SD card (`NIKON Z50_2`). Do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Context (`M4-2n` + `M4-2p`)
- `M4-2n` traced `0x40F4052C` (`bit 5 = 0x20`) 4 levels up to: `0x40F3F7BC` ← `0x40F994A8/0x40F9F14C` ← `state=0x20` (`0x40F978F8/0x40F9EDA0`) ← `0x40F9739C` ← **`0x40F75054`** (`0x40F7672C`, table entry `[43]`).
- `M4-2p` also caught **12 `Z9_1508_GROUP` unmodeled output** lines during cold boot.

## Read-Only Live Trace Goals
Boot once (`lens=on,G0=0,C12=1,mcu-mode-adc=1531`, real MCU, formatted SD copy) to M-mode DX HUD (~6–8 s) with a minimal read-only TCG plugin hooking:
1. **`0x40F75054`** (entry): record frequency distribution of all `w0` message IDs received during boot → HUD.
2. **`0x40F7672C`**, **`0x40F9739C`**, **`0x40F978F8`**, **`0x40F9EDA0`**, **`0x40F994A8`**, **`0x40F9F14C`**, **`0x40F3F7BC`**: hit counts (and for `0x40F978F8` / `0x40F9EDA0`, log every distinct `w8` / `x0` state-code seen if hit!).
3. **Extract all 12 verbatim `Z9_1508_GROUP` unmodeled output lines** from `qemu.log` (showing exact group, register/output index, value, and guest PC).

## Deliverables
- `docs/evidence/M4-3d-40f75054-and-1508.md` (≤ 45 lines, crisp hit-count table + `0x40F75054` message histogram + all `Z9_1508_GROUP` lines; raw logs stay under `.local/m4-3d/`).
- Run `python tools/check_project.py` → PASS, then commit on `m4/trace-40f75054-and-1508-group`.
