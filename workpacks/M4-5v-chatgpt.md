# Workpack M4-5v (ChatGPT #1) — Live TCG Trace of `0x40FFE550` / `0x40FFE5B0` / `0x4100C9E8` / `0x40D75B44` / `0x40D75C0C`

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-5v`
- **Branch**: `m4/trace-aesv-4100c9e8-live`
- **Framing**: Pure open-source GPL-2.0 QEMU 10.2.4 TCG instrumentation experiment (read-only on QEMU source).
- **Zero Rebuild Required**: Reuse `../z502-c103-m3-4l/.local/build` (QEMU 10.2.4) and a fresh copy of the M3-4l formatted 4 GiB SD (`NIKON Z50_2`). Compile only a local read-only TCG plugin under `.local/m4-5v/`. Do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Motivation
- `M4-5q` + `M4-5r` proved `AESV` (`0x0A035D2EA0`) `bit 2`/`bit 5` are 0× during 6 s cold boot, and their ONLY callers are `0x4100CBA0` (`0x40D75B44`) and `0x4100CA88` (`0x40D75C0C`) inside `0x4100C9E8` (called from `0x40FFE5B0` on message `0x0411000A`).

## Single Controlled 6.0 s Live Run (< 5 min)
Boot Z50II with `lens=on,G0=0,C12=1,mcu-mode-adc=1531,battery-standin=on,sio-sink=9:8:7,z9-capture=on`, real MCU (`-smp 4,maxcpus=5`), DX 5600×3728 RGGB14 bars, fresh SD copy, for **6.0 s** (stop cleanly via QMP, zero `guest_writes`).
1. **TCG PC trace** (log hit counts + first 5 hits with virtual ns, CPU, `x0`, `x1`, `x2`, `LR`):
   - `0x40FFE550` (`cmp w0, 0x0411000A` inside `0x40FFE3A8`)
   - `0x40FFE5B0` (`bl 0x4100C9E8`)
   - `0x4100C9E8` (entry)
   - `0x4100CA88` (`bl 0x40D75C0C`, bit 5)
   - `0x4100CBA0` (`bl 0x40D75B44`, bit 2)
   - `0x40D75B44` (bit 2 setter entry)
   - `0x40D75C0C` (bit 5 setter entry)
2. **At `stop` (6.0 s)**:
   - HMP `xp /1wx 0x0A035D2F20`, `xp /1wx 0x0A03CF1134` (`bit 92`), and `xp /1wx 0x0A03F548B0`.
   - If `0x4100C9E8` was hit ≥ 1 time, also log the first 8 u32 words at the `x0` pointer passed to `0x4100C9E8` (via HMP at stop).

## Deliverables
- `docs/evidence/M4-5v-aesv-4100c9e8-live.md` (≤ 45 lines, crisp table of all 7 PC hit counts + HMP values; raw logs & plugin stay in `.local/m4-5v/`).
- Run `python tools/check_project.py` → PASS, then commit on `m4/trace-aesv-4100c9e8-live`.
