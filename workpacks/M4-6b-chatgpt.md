# Workpack M4-6b (ChatGPT #2) — Safe Merged `z63-vd-statistics=off` Live Test (Preserving `engine150c` Defaults)

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-6b`
- **Branch**: `m4/safe-vd-stats-off-live`
- **Framing**: Pure open-source GPL-2.0 QEMU 10.2.4 integration experiment (read-only on QEMU source).
- **Zero Rebuild Required**: Reuse `../z502-c103-m4-5w/.local/build` (latest QEMU 10.2.4 `c32dd0124739`) and a fresh copy of the M3-4l formatted 4 GiB SD (`NIKON Z50_2`). Do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Motivation
- In `M4-5s` Run B, passing a partial `z9-capture-props=z63-vd-statistics=off;statistics-model=on` replaced the entire default string and disabled `engine150c`, producing a black screen.
- `tools/compare_z502_configs.py --merge --override "z63-vd-statistics=off"` now produces a complete, safe merged `z9-capture-props=...` string preserving `engine150c`, `z63-still-capture`, `statistics-model`, etc.

## Single Controlled 8.0 s Live Run (< 5 min)
1. Generate the full merged property string via `python3 tools/compare_z502_configs.py --merge --override "z63-vd-statistics=off"` (and verify `--validate` passes).
2. Boot Z50II with real MCU (`-smp 4,maxcpus=5`), `lens=on,G0=0,C12=1,mcu-mode-adc=1531,battery-standin=on,sio-sink=9:8:7,z9-capture=on` + the full merged `z9-capture-props=...` string, DX 5600×3728 RGGB14 bars, fresh SD copy, for **8.0 s** (stop cleanly via QMP, zero `guest_writes`).
3. Verify via QOM: `engine150c-state.enabled == true`, `statistics-state` (`frames`, `acks`, `descriptor_rejects`, `cancelled_pending`, `pending`), `720×480` HUD screendump, HMP `0x0A03CF1134` (`bit 92`) and `0x0A03F548B0`.
4. Run `tools/z502_log_diagnostics.py --log <qemu.log>` and `tools/compare_hud_diff.py --image <hud.ppm>` to summarize telemetry. If `bit 92 == 0` OR HUD shutter/aperture/ISO light up, test `half` (1 s) → `half+full` (0.5 s) → release (3 s) and record D980/TENC/SD writes!

## Deliverables
- `docs/evidence/M4-6b-safe-vd-stats-off-live.md` (≤ 45 lines, crisp comparison table vs default `z63-vd-statistics=on`; raw logs/screenshots stay in `.local/m4-6b/`).
- Run `python tools/check_project.py` → PASS, then commit on `m4/safe-vd-stats-off-live`.
