# Workpack M4-2c (ChatGPT #1) — Live Trace of `0x40F58EC0`, `0x40FFA658 (bit14)` & `[0x0A03F55AA0+0x10]` on Lens-Connected Build

- **Base**: `main` (latest commit after `M3-4l` merge & M3 closeout)
- **Worktree**: `../z502-c103-m4-2c`
- **Branch**: `m4/trace-40f58ec0-and-bit14-live`
- **Framing**: Pure open-source GPL-2.0 QEMU 10.2.4 read-only TCG instrumentation & diagnostics.
- **Zero Rebuild Required**: Reuse the already-built QEMU 10.2.4 binary from `../z502-c103-m3-4l/.local/build` (which already has `PG0 + PB11/PA9` lens wired and verified!) and a copy of the native-formatted 4 GiB SD card. Do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Context (`M3-4l` + `M4-1x`)
- `M3-4l` achieved **223 valid Z-mount lens frames** on `lens=on,G0=0,C12=1`, yet `bit 92` (`[0x0A03CF1134] = 0x10000000`) remained set.
- `M4-1x` found that `S[0x14..0x15]` is written at **`0x40F59A18`** inside **`0x40F58EC0`** from `[[x19 + 0x590] + 0x24E0]` (with `S[0x17] = 1`), and that the alternate `0x4100C9E8` path (`0x40FFC078 → 0x40FFC198`) requires `0x40FFA658` event `w19 bit14 (0x4000)` + `[0x0A03F55AA0 + 0x10] != 0`.

## Read-Only Live Trace Goals (on Lens-Connected M-Mode Boot + Half/Full Press)
Boot with `lens=on`, `G0=0,C12=1`, `mcu-mode-adc=1531`, native-formatted SD copy, and a lightweight read-only TCG plugin hooking:
1. **`0x40F58EC0`** and **`0x40F59A18`**: hit counts across boot → HUD → half (1s) → half+full (0.5s) → release (2s). If `0x40F59A18` hits, log `x8 (S)`, `w10 ([[x19+0x590]+0x24E0])`, and `x9 ([x19+0x590])`.
2. **`0x40FFA658`** (log bitwise-OR of all `w19` event masks ever seen, specifically checking `bit14 = 0x4000`) and the three `bit14` set sites **`0x40FFF88C`**, **`0x40FFF980`**, **`0x40FFFAC8`** (hit counts).
3. **`0x40D73D7C`**, **`0x40D750A8`**, **`0x40D75A9C`** (hit counts on the `0x041E0001` notification path).
4. **HMP memory snapshots** at HUD steady-state and during full press:
   - `[0x0A03F55AA0 + 0x10]` (u32, check `!= 0` condition for `0x40FFC078`).
   - `[0x0A03CF1134]` (bit 92 word) and `[0x0A03F54888 + 0x08]` (shared `S` pointer from `M4-1x`).
   - If `x20` at `0x40FFA658` or `x19` at `0x40F58EC0` is observed, read `[[base + 0x590] + 0x24E0]` (u16).

## Deliverables
- `docs/evidence/M4-2c-40f58ec0-bit14-live.md` (≤ 45 lines, crisp tables & exact values; raw logs stay under `.local/m4-2c/`).
- Run `python tools/check_project.py` → PASS, then commit on `m4/trace-40f58ec0-and-bit14-live`.
