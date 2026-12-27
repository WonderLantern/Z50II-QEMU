# Workpack M4-5e (ChatGPT #1) — Live MMIO/IRQ Trace of `0x150c020c`/`0x150c0210` & `Statistics` Frame 1–5 Deadlock (`pending=0x20`)

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-5e`
- **Branch**: `m4/trace-150c-stats-deadlock`
- **Framing**: Pure open-source GPL-2.0 QEMU 10.2.4 read-only TCG MMIO & IRQ diagnostics.
- **Zero Rebuild Required**: Reuse `../z502-c103-m3-4l/.local/build` (QEMU 10.2.4) and a fresh copy of the M3-4l native-formatted 4 GiB SD card (`NIKON Z50_2`). Do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Context (`M4-5b` + `M4-5d`)
- `M4-5b` + `M4-5d` proved `Statistics` (metering/AE) completes 5 frames and then **deadlocks permanently with `statistics_pending = 0x20`** (`5 frames / 5 completions / 3 acks` frozen from 5 s to 8 s, `descriptor_rejects = 0`).
- We need to see **why the guest ACKed frames 1–3 (`0x150c0210` W1C `0x20`) and stopped ACKing frame 5!**

## Read-Only Live Trace Goals (Single 6 s Cold Boot to M-Mode HUD)
Boot once (`lens=on,G0=0,C12=1,mcu-mode-adc=1531,battery-standin=on,sio-sink=9:8:7`, real MCU, formatted SD copy) with a minimal read-only TCG physical-MMIO probe hooking **`0x150c020c`** (IRQ enable mask) and **`0x150c0210`** (IRQ status / W1C):
1. Log EVERY write to `0x150c020c` and EVERY read/write to `0x150c0210` (virtual ns, CPU, guest PC, R/W, 32-bit value) — specifically highlighting bit 5 (`0x20`) enable/mask changes and the 3 W1C `0x20` ACKs!
2. Also record the GIC `engine150c_irq` INTID (verify exact INTID in `nikon-z63-z9lab.c` / `nikon-z63.c`) assertion (`level=1`) and CPU `ICC_IAR` acknowledge timestamps around frame 4 and frame 5!
3. State clearly whether at frame 5: (a) `0x150c020c` bit 5 was masked (`0`) so no IRQ fired, (b) the IRQ fired and was ACKed at GIC but guest ISR never wrote `0x150c0210`, or (c) the IRQ never asserted.

## Deliverables
- `docs/evidence/M4-5e-150c-stats-deadlock.md` (≤ 45 lines, chronological table of `0x150c020c/0210` bit 5 events + frame 4/5 GIC IRQ verdict; raw logs stay under `.local/m4-5e/`).
- Run `python tools/check_project.py` → PASS, then commit on `m4/trace-150c-stats-deadlock`.
