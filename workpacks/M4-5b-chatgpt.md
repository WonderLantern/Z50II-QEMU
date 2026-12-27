# Workpack M4-5b (ChatGPT #2) — Live Audit of `Statistics` Stall (5 Frames / 3 Acks) & `Z9_150C` Zero Completions

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-5b`
- **Branch**: `m4/audit-statistics-and-150c-stall`
- **Framing**: Pure open-source GPL-2.0 QEMU 10.2.4 read-only QOM & MMIO diagnostics.
- **Zero Rebuild Required**: Reuse `../z502-c103-m3-4l/.local/build` (QEMU 10.2.4) and a fresh copy of the M3-4l native-formatted 4 GiB SD card (`NIKON Z50_2`). Do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Context (`M4-4h` + `M4-4i`)
- `M4-4h` discovered that while `RAW 1514` (`MIPU_LV`) kept running continuously (`43 → 95 → 148`), **`Statistics` (metering/AE!) stopped at 5 frames / 5 completions / 3 acks** and **`Z9_150C` had 0 processed jobs and 0 completion events** (with 877 STOP writes!).
- `M4-4i` §3 noted that `statistics_tick()` (`nikon-z63-z9lab.c:9790-9797`) checks `150d` descriptor fields (`r[0x310/4]==3`, `r[0x314/4]==1`, `r[0x340/4]==1`, `r[0x3a8/4]==1536`, `r[0x348/4]<=0xff`) and increments `statistics_rejects` if mismatched.

## Read-Only Live Check (< 4 min)
Boot once (`lens=on,G0=0,C12=1,mcu-mode-adc=1531,battery-standin=on,sio-sink=9:8:7`, real MCU, formatted SD copy) to M-mode DX HUD (~8 s):
1. Query all `z9lab` / capture QOM properties via QMP (`qom-list` + `qom-get` on the `z9lab` object) at **t=3 s, t=5 s, and t=8 s** — specifically recording `statistics_rejects`, `statistics` frames/completions/acks, `z63_frames`, `engine150c` starts/processed/completions, `raw` completions, and `d980` counters.
2. Dump via HMP `xp` the actual guest `150d` statistics descriptor registers (`0x150d0310`, `0x150d0314`, `0x150d0340`, `0x150d0348`, `0x150d03a8` — verify exact `150d` MMIO base in `nikon-z63-z9lab.c`) at t=5 s and t=8 s to see whether C1.03's `150d` descriptor changed or got rejected after frame 5!

## Deliverables
- `docs/evidence/M4-5b-statistics-and-150c.md` (≤ 45 lines, time-series QOM counter table at 3s/5s/8s + `150d` register snapshot; raw logs stay under `.local/m4-5b/`).
- Run `python tools/check_project.py` → PASS, then commit on `m4/audit-statistics-and-150c-stall`.
