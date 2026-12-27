# Workpack M4-4c (ChatGPT #1) — Mode-Dial (`AUTO`/`P`/`A`/`S`) Live Still Test + `0x0A03CE8470` State-Machine HMP Snapshot

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-4c`
- **Branch**: `m4/mode-auto-p-and-ce8470-check`
- **Framing**: Pure open-source GPL-2.0 QEMU 10.2.4 integration experiment (read-only on QEMU source).
- **Zero Rebuild Required**: Reuse `../z502-c103-m3-4l/.local/build` (QEMU 10.2.4) and fresh copies of the M3-4l native-formatted 4 GiB SD card (`NIKON Z50_2`). Do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Motivation
- Every still-capture probe so far used **M mode (`mcu-mode-adc=1531`)**, where HUD shutter speed & aperture were blank. We have NEVER tested **`AUTO`**, **`P`**, **`A`**, or **`S`** mode for `bit 92` and shutter release!
- Also, `M4-3h` discovered the second state-machine path to `0x40F9739C` via **`0x0A03CE8470`** (`+0x10` state) and `0x40F4AE2C` flags **`0x0A03CE3AD0` / `0x0A03CE3BF0..0x0A03CE3C08`**.

## Controlled Zero-Rebuild Runs (< 5 min total)
Common baseline: `lens=on,G0=0,C12=1,battery-standin=on,sio-sink=9:8:7`, real MCU (`-smp 4,maxcpus=5`), DX 5600×3728 RGGB14 bars, fresh formatted SD copy.
1. **Test `AUTO` mode (`mode=AUTO` ADC) and `P` mode (`mode=P` ADC)** (look up exact ADC values in `qemu/z502-mode-dial.patch` / `tests/mode_dial_z502.py`):
   - Boot to DX HUD (confirm mode icon `AUTO` / `P` via screendump, check whether shutter speed / aperture / ISO appear on HUD!).
   - Capture HMP `xp` snapshots at HUD:
     - `0x0A03CF1134` (`bit 92`) and `0x0A03CE2F10` (`bit 5`)
     - `0x0A03CE8470` (16 words: `+0x00..+0x3c`)
     - `0x0A03CE3AD0` (1 word) and `0x0A03CE3BF0` (6 words: `+0x00..+0x14`)
   - Send `half` (1 s) → `half+full` (0.5 s) → release (3 s), and record `bit 92`, capture-sync, D980, TENC, and SD writes.
2. **If `AUTO` or `P` behaves identically to `M`**, also capture the same HMP `0x0A03CE8470` snapshot once in `M` mode (`mcu-mode-adc=1531`) for direct comparison.

## Deliverables
- `docs/evidence/M4-4c-mode-and-ce8470.md` (≤ 45 lines, crisp table comparing `AUTO` / `P` / `M` HUD exposure display, `bit 92`, `0x0A03CE8470` state words, and shutter results; raw logs & screenshots stay under `.local/m4-4c/`).
- Run `python tools/check_project.py` → PASS, then commit on `m4/mode-auto-p-and-ce8470-check`.
