# Workpack M4-2k (ChatGPT #1) — Live Trace of `0x40F55CAC` Boot Hits & `[0x0A03CE2F10]` Bitmap

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-2k`
- **Branch**: `m4/trace-40f55cac-boot-hits`
- **Framing**: Pure open-source GPL-2.0 QEMU 10.2.4 read-only TCG diagnostics.
- **Zero Rebuild Required**: Reuse the already-built QEMU 10.2.4 binary from `../z502-c103-m3-4l/.local/build` and a fresh copy of the M3-4l native-formatted 4 GiB SD card (`NIKON Z50_2`). Do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Context (`M4-1z` + `M4-2i`)
- `M4-2i` proved `A ∩ B` at full-press has **ONLY `bit 92` (`0x0A03CF1134 = 0x10000000`)** left (`bit 123` is `0`).
- `M4-1z` proved `0x40F58EA8` (which populates `S[0x14..15]` → `0x041E0001` → `clrA(92)`) has ONE caller: **`0x40F55CAC`** (`0x40F58A48`), gated by bitmap `w28 = [0x0A03CE2F10] | w27` → `0x40F58990 bl 0x40F3F158(0x40)` → `[0x0A0292F4CC] != 1`.
- `M4-2i` observed **`0x40F55CAC` hit 2 times during cold boot** (`#812`, `#992`), yet `0x40F58EA8` never ran.

## Read-Only Live Trace Goals
Boot once (`lens=on,G0=0,C12=1,mcu-mode-adc=1531`, real MCU, formatted SD copy) to M-mode DX HUD using a minimal read-only TCG probe hooking:
1. **`0x40F55CAC`** (entry & exit): for every hit from boot to HUD, record CPU, `x0 (w0)`, `x1`, `x30 (LR)`, `[0x0A03CE2F10]` (u32 before & after), and `[0x0A0292F4CC]` (u32).
2. **`0x40F58990`**, **`0x40F58A1C`**, **`0x40F58A48`**, **`0x40F58EA8`**: hit counts (and if `0x40F58990` hits, log `x0` & return value).
3. **HMP snapshot at HUD steady-state**: read `[0x0A03CE2F10]` (u32), `[0x0A0292F4CC]` (u32), and `[0x0A03CF1134]` (u32) to see exactly which bitmap bits are set vs missing after boot.

## Deliverables
- `docs/evidence/M4-2k-40f55cac-live.md` (≤ 45 lines, exact register/bitmap tables; raw logs stay under `.local/m4-2k/`).
- Run `python tools/check_project.py` → PASS, then commit on `m4/trace-40f55cac-boot-hits`.
