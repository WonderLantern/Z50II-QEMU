# Workpack M4-5f (ChatGPT #2) — Snapshot of `0x150c` Registers (`+0x00..+0x220`) & `z63log` Diff Between 3 s (Active) and 5.5 s (Deadlocked)

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-5f`
- **Branch**: `m4/150c-regs-and-log-3s-5s`
- **Framing**: Pure open-source GPL-2.0 QEMU 10.2.4 read-only HMP/QMP & `z63log` diagnostics.
- **Zero Rebuild Required**: Reuse `../z502-c103-m3-4l/.local/build` (QEMU 10.2.4) and a fresh copy of the M3-4l native-formatted 4 GiB SD card (`NIKON Z50_2`). Do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Context (`M4-5b` + `M4-5d`)
- At `t = 3.0 s`, `Statistics` is active (`4 frames / 4 completions / 3 acks`, `pending = 0x00`).
- By `t = 5.0 s`, `Statistics` is deadlocked (`5 frames / 5 completions / 3 acks`, `pending = 0x20`).

## Read-Only Live Check (< 4 min)
Boot once (`lens=on,G0=0,C12=1,mcu-mode-adc=1531,battery-standin=on,sio-sink=9:8:7`, real MCU, formatted SD copy) with `z63log-c103.so` loaded:
1. Pause at **`t = 3.0 s`** and **`t = 5.5 s`**:
   - Query QOM `engine150c-state` and `statistics-state` on `/machine/z9lab`.
   - Dump via HMP `xp /1wx` the key `0x150c0000` registers: `+0x00`, `+0x0c`, `+0x14`, `+0x34`, `+0x200`, `+0x204`, `+0x208`, `+0x20c`, `+0x210`.
2. Correlate the `z63log-c103` lines around frame 4 → frame 5 (`t ≈ 2.8 s .. 5.2 s`) using `tools/parse_z63log.py --t-start 2.8 --t-end 5.2 --fold-heartbeats` to spot any `150c` / `150d` / `statistics` / `AE` / `metering` / `timeout` / `stop` transition happening right when `Statistics` freezes!

## Deliverables
- `docs/evidence/M4-5f-150c-3s-vs-5s.md` (≤ 45 lines, crisp 3s vs 5.5s register & QOM diff table + key `z63log` transition lines; raw logs stay under `.local/m4-5f/`).
- Run `python tools/check_project.py` → PASS, then commit on `m4/150c-regs-and-log-3s-5s`.
