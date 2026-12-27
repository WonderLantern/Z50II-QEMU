# Workpack M4-5r (ChatGPT #1) — Live TCG Trace of `0x40D73BF8` (`0x0A035D2EA0` Events) & QMP `statistics-state`

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-5r`
- **Branch**: `m4/trace-40d73bf8-events`
- **Framing**: Pure open-source GPL-2.0 QEMU 10.2.4 TCG instrumentation experiment (read-only on QEMU source).
- **Zero Rebuild Required**: Reuse `../z502-c103-m3-4l/.local/build` (QEMU 10.2.4) and a fresh copy of the M3-4l formatted 4 GiB SD (`NIKON Z50_2`). Compile only a local read-only TCG plugin under `.local/m4-5r/`. Do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Motivation
- `M4-5m` + `M4-5n` proved `0x40FFC7FC` received `0x041E0002` 42 times and `0x041E0001` **0 times**, while `[0x0A03F548B0]` is already `2`. The ONLY sender of `0x041E0001` is `0x40D73BF8` (`bit 2` → `0x40D73CF4` → `0x40D74688`; `bit 5` → `0x40D746C4` → `0x40D74AEC`).

## Single Controlled Live Run (< 5 min)
Boot Z50II with `lens=on,G0=0,C12=1,mcu-mode-adc=1531,battery-standin=on,sio-sink=9:8:7,z9-capture=on`, real MCU (`-smp 4,maxcpus=5`), DX 5600×3728 RGGB14 bars, fresh SD copy, for **6.0 s** (stop cleanly via QMP, zero `guest_writes`).
1. **TCG PC trace**:
   - `0x40D73BF8` (entry: log virtual ns, CPU, `w0`, `x1`, `x2`, `LR`, and tally histogram of `w0` / `w0 & 0x3f` bit masks!).
   - `0x40D73CF4`, `0x40D74688`, `0x40D746C4`, `0x40D74AEC` (exact hit counts + first 5 hits if any).
2. **At `stop` (6.0 s)**:
   - HMP `xp /16wx 0x0A035D2EA0` and `xp /1wx 0x0A03CF1134` (`bit 92`).
   - Query QMP `z63-z9lab-state` / `statistics-state` (or whichever QMP query exposes `statistics` counters `frames`, `acks`, `descriptor_rejects`, `cancelled_pending`, `config150d-latched`; if no such QMP command exists in this build, note exact `query-commands` match).

## Deliverables
- `docs/evidence/M4-5r-40d73bf8-events-live.md` (≤ 45 lines, histogram table of `0x40D73BF8` event bits + HMP & QMP telemetry; raw logs/plugin stay in `.local/m4-5r/`).
- Run `python tools/check_project.py` → PASS, then commit on `m4/trace-40d73bf8-events`.
