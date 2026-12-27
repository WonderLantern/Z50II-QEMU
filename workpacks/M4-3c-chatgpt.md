# Workpack M4-3c (ChatGPT #1) — Zero-Rebuild CLI Matrix Test of `sio-sink=9:8:7`, `event1508-programmed-clock-model`, `primary-d980-live-single-model`, and `zf-still`

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-3c`
- **Branch**: `m4/cli-sensorif-sio7-matrix`
- **Framing**: Pure open-source GPL-2.0 QEMU 10.2.4 integration experiment (read-only on QEMU source).
- **Zero Rebuild Required**: Reuse `../z502-c103-m3-4l/.local/build` (QEMU 10.2.4) and fresh copies of the M3-4l native-formatted 4 GiB SD card (`NIKON Z50_2`). Do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Motivation (`M4-2p` + `M4-2q`)
- `M4-2p` observed **SIO 7 unclocked (8 DMA configs, first word `0x10f1`)** and **12 `Z9_1508_GROUP` unmodeled output** lines on Z50II cold boot.
- `M4-2q` independently proved `z63-qemu` passes `sio-sink=9:8:7`, and `zf-qemu` (`zf_qemu/runtime.py:24-30`) enables `event1508-programmed-clock-model=on`, `primary-d980-live-single-model=on`, `zf-still=on`, `zf-statistics=on`, whereas Z50II's `z9-capture=on` leaves those OFF.

## Three Controlled Zero-Rebuild Runs (< 6 min total)
Common baseline: `lens=on,G0=0,C12=1,mcu-mode-adc=1531`, real MCU (`-smp 4,maxcpus=5`), DX 5600×3728 RGGB14 bars, `battery-standin=on`, fresh copy of native-formatted 4 GiB SD card.
For each run, boot to M-mode DX HUD (or record earliest stop/error), read HMP `[0x0A03CE2F10]` (bit 5 check) & `[0x0A03CF1134]` (`bit 92`), inspect HUD for M-mode shutter speed / aperture, count `SIO 7` warnings & `Z9_1508_GROUP` lines, and if HUD is reached send `half` (1 s) → `half+full` (0.5 s) → release (3 s) and check D980 / TENC / SD writes:
1. **Run 1 (`sio-sink=9:8:7`)**: Add ONLY `sio-sink=9:8:7` to current `z9-capture=on` baseline.
2. **Run 2 (`sio-sink=9:8:7` + Sensor-IF clocks + live-single D980)**: Add `sio-sink=9:8:7,event1508-programmed-clock-model=on,primary-d980-live-single-model=on` (if any property conflicts with `z9-capture=on`, note exact QEMU error and test the non-conflicting subset).
3. **Run 3 (`zf-still=on` / `zf-statistics=on` profile)**: Test `zf_qemu/runtime.py:24-30` capture properties (`zf-still=on,zf-statistics=on,event1508-programmed-clock-model=on,primary-d980-live-single-model=on,raw-pipeline-input-pair-model=on,sio-sink=9:8:7`, omitting `z9-capture=on` since `zf-still` rejects mixing them).

## Deliverables
- `docs/evidence/M4-3c-cli-sensorif-matrix.md` (≤ 45 lines, crisp comparison table across Runs 1–3 with exact `[0x0A03CE2F10]`, `bit 92`, SIO 7 / `Z9_1508_GROUP` counts, HUD shutter speed, and capture/SD results; raw logs stay under `.local/m4-3c/`).
- Run `python tools/check_project.py` → PASS, then commit on `m4/cli-sensorif-sio7-matrix`.
