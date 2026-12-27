# Workpack M4-4h (ChatGPT #2) — Live Test of Command Dials (Main/Sub) on M-Mode HUD & `0x1EA7` / LV-Job Log Check

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-4h`
- **Branch**: `m4/dials-and-lv-job-check`
- **Framing**: Pure open-source GPL-2.0 QEMU 10.2.4 integration diagnostics (read-only on QEMU source).
- **Zero Rebuild Required**: Reuse `../z502-c103-m3-4l/.local/build` (QEMU 10.2.4) and a fresh copy of the M3-4l native-formatted 4 GiB SD card (`NIKON Z50_2`). Do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Motivation (`M4-4b`)
- `M4-4b` noted two concrete Z6III/Zf HUD-exposure mechanisms we have not tested on Z50II yet:
  1. Main command dial (`PE7/PE13`) steps M-mode shutter speed (`0x0205`), and sub dial steps aperture (`lens=on`). Does turning the main/sub dial in M mode cause shutter speed / aperture to appear on HUD, or do dials have no effect because exposure/LV is still gated?
  2. Battery report timing (`0x1EA7`) and LV 4-lane job completion (`FRECT_LV` / `MIPU_LV` / `z63-vd-statistics`) — check whether `z63log-c103` or QEMU stderr shows any `0x1EA7` error or incomplete LV frame jobs during cold boot!

## Controlled Live Check (< 4 min)
Boot once (`lens=on,G0=0,C12=1,mcu-mode-adc=1531,battery-standin=on,sio-sink=9:8:7`, real MCU, formatted SD copy) to M-mode DX HUD with `z63log-c103.so` loaded:
1. Capture HUD screenshot before dials, then step the **main command dial** and **sub command dial** (via QMP `mcu-dial` / `mcu-subdial` or `mcu-keys` — check exact QOM property names on `nikon-z502-c103` via `qom-list /machine`) 3 clicks each, capturing HUD screenshot after each dial to see whether shutter speed / aperture / ISO appear or change!
2. Search the captured `z63log-c103` + `qemu.log` for `0x1ea7` / `1ea7` (battery timeout), `battery-standin` replace timestamp vs boot time, and any `Z9_150C` / `FRECT` / `MIPU` / `D980` / `statistics` frame-completion counts.

## Deliverables
- `docs/evidence/M4-4h-dials-and-lv-check.md` (≤ 45 lines, crisp table of dial effects + HUD hash diff + `0x1EA7`/LV job counts; raw logs & screenshots stay under `.local/m4-4h/`).
- Run `python tools/check_project.py` → PASS, then commit on `m4/dials-and-lv-job-check`.
