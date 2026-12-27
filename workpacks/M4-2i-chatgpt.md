# Workpack M4-2i (ChatGPT #1) — Live `z63log-c103` & Shutter-Press Gate Trace on M-Mode Full-Press

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-2i`
- **Branch**: `m4/z63log-shutter-reject-trace`
- **Framing**: Pure open-source GPL-2.0 QEMU 10.2.4 read-only TCG plugin diagnostics.
- **Zero Rebuild Required**: Reuse the already-built QEMU 10.2.4 binary from `../z502-c103-m3-4l/.local/build` and a fresh copy of the M3-4l native-formatted 4 GiB SD card (`NIKON Z50_2`). Do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Goal
We have NOT yet captured native EG/MCU firmware logs (`tools/z63log-c103.c`) during an actual M-mode `half → half+full → release` press! Firmware logs almost always print the exact reason/code when a shutter release is rejected.

## Read-Only Live Capture
Boot once with `lens=on,G0=0,C12=1,mcu-mode-adc=1531`, real MCU (`-smp 4,maxcpus=5`), native-formatted SD copy, loading `z63log-c103.so` (built locally under `.local/m4-2i/` from `tools/z63log-c103.c`) plus a minimal read-only memory/PC probe:
1. Reach M-mode DX HUD (confirm frame hash), wait 1 s, then send `half` (1.0 s) → `half+full` (0.5 s) → `""` (release, observe 2.0 s).
2. **Capture every `z63log-c103` line emitted during the `[half-0.2s .. release+2.0s]` window** (both EG log `0x40c06cfc`, syslog `0x4017eb74`, and MCU `0x08021448`), deduplicating noisy heartbeats and highlighting every line triggered by `half` and `half+full`.
3. **Dump the full 5-word `A` (`0x0A03CF112C..0x0A03CF113C`) and 5-word `B` (`0x0A03CF1150..0x0A03CF1160`)** via HMP at HUD steady-state AND mid-full-press, AND check whether `0x40F55CAC` or `0x40F87724` (`testA(92)`) executed during `half` / `half+full`.

## Deliverables
- `docs/evidence/M4-2i-z63log-shutter-reject.md` (≤ 45 lines, verbatim key log lines around `half` & `half+full` + full `A`/`B` 5-word tables; raw full logs stay under `.local/m4-2i/`).
- Run `python tools/check_project.py` → PASS, then commit on `m4/z63log-shutter-reject-trace`.
