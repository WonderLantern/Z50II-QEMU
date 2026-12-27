# Workpack M4-2g (ChatGPT #2) — Live Trace of the 3 Boot Hits on `0x40D750A8` / `0x40D75A9C` & `0x40FFC7FC` Messages

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-2g`
- **Branch**: `m4/trace-40d750a8-boot-hits`
- **Framing**: Pure open-source GPL-2.0 QEMU 10.2.4 read-only TCG instrumentation & diagnostics.
- **Zero Rebuild Required**: Reuse the already-built QEMU 10.2.4 binary from `../z502-c103-m3-4l/.local/build` and a fresh copy of the M3-4l native-formatted 4 GiB SD card. Do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Context (`M4-2c`)
- `M4-2c` discovered that on the lens-connected build (`lens=on,G0=0,C12=1`), **`0x40D750A8`** and **`0x40D75A9C`** (on the `bit5` / `0x041E0001` notification path) ALREADY executed **3 times** during cold boot → HUD, yet `0x041E0001` never reached `clrA(92)` (`0x40FFD048`).

## Read-Only Live Trace Goals
Boot once with `lens=on,G0=0,C12=1,mcu-mode-adc=1531` to M-mode DX HUD (no shutter needed beyond confirming HUD) using a minimal read-only TCG plugin hooking:
1. **`0x40D750A8`** (entry & return): log CPU, `x0..x4`, `x30 (LR)`, and return `x0` for all 3 boot hits.
2. **`0x40D75A9C`** (entry & return): log `x0..x3`, `x30 (LR)`, `S = [[x0]+0xA58]` (or `[x0+0xA58]`), `S[0x14]`, `S[0x15]`, and return value for all hits.
3. **`0x40D73BF8`** (entry): log `x0..x3` (especially the event/bitmask passed in) and whether `bit2 (0x4)` / `bit5 (0x20)` ever appear.
4. **`0x40FFC7FC`** (entry): log frequency distribution of all `w0` message IDs received during boot → HUD (confirming whether `0x041E0001` or related `0x041Exxxx` IDs ever arrive).

## Deliverables
- `docs/evidence/M4-2g-40d750a8-boot-hits.md` (≤ 45 lines, exact register/message tables; raw logs stay under `.local/m4-2g/`).
- Run `python tools/check_project.py` → PASS, then commit on `m4/trace-40d750a8-boot-hits`.
