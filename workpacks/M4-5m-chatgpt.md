# Workpack M4-5m (ChatGPT #2) — Live TCG Trace of `clrA(92)` (`0x40FFC7FC`) + DSP 1 Metering & Lens `0x2870`

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-5m`
- **Branch**: `m4/trace-clra92-and-dsp1`
- **Framing**: Pure open-source GPL-2.0 QEMU 10.2.4 TCG instrumentation experiment (read-only on QEMU source).
- **Zero Rebuild Required**: Reuse `../z502-c103-m3-4l/.local/build` (QEMU 10.2.4) and a fresh copy of the M3-4l formatted 4 GiB SD card (`NIKON Z50_2`). Compile only a local read-only TCG plugin under `.local/m4-5m/`. Do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Motivation
- `M4-5c` proved there are **only 2 `clrA(92)` sites in the entire C1.03 image**, both inside `0x40FFC7FC` (`switch` case `0x041E0001`):
  1. `0x40FFD018` checks `[0x0A03F548B0] == 2` → `0x40FFD06C` `clrA(92)`.
  2. `0x40FFE020` checks `0x40D73888(0x3e7) == 1` → `0x40FFE064` `clrA(92)`.
- Meanwhile `M4-5l` proved that Z6III/Zf HUD shutter/aperture/ISO require DSP 1 metering (`0x1a`/`0x1b`) and a valid lens `0x2870` aperture byte.

## Single Controlled Live Run (< 5 min)
Boot Z50II with `lens=on,G0=0,C12=1,mcu-mode-adc=1531,battery-standin=on,sio-sink=9:8:7,z9-capture=on`, real MCU (`-smp 4,maxcpus=5`), DX 5600×3728 RGGB14 bars, fresh SD copy, for **6.0 s** (stop cleanly via QMP, zero `guest_writes`).
1. **TCG PC trace**:
   - `0x40FFC7FC` (entry: log virtual ns, CPU, `w0`/`x0`, `x1`, `x2`, `LR`)
   - `0x40FFD018`, `0x40FFD06C`, `0x40FFE020`, `0x40FFE024` (after `0x40D73888(0x3e7)` call, log return `w0`), `0x40FFE064`
   - At `stop` (6.0 s), read via HMP `xp`: `0x0A03F548B0` (u32), `0x0A03CF1134` (bit 92).
2. **DSP 1 & Lens `0x2870` telemetry from QEMU stderr/log** (if existing trace/stderr logs show DSP mailbox `0x1a`/`0x1b` or lens `0x2870` replies, summarize exact counts and payload bytes; if stderr is silent on DSP/lens, explicitly note that and do NOT rebuild QEMU).

## Deliverables
- `docs/evidence/M4-5m-clra92-and-dsp1-live.md` (≤ 45 lines, crisp table of hits, `[0x0A03F548B0]`, `bit 92`, and DSP/lens observations; raw logs & plugin stay in `.local/m4-5m/`).
- Run `python tools/check_project.py` → PASS, then commit on `m4/trace-clra92-and-dsp1`.
