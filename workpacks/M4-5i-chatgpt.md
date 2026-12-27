# Workpack M4-5i (ChatGPT #1) — Live Test of Single-Shot (`S`) + JPEG & Native "Reset All Settings" on Z50II

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-5i`
- **Branch**: `m4/reset-settings-and-single-shot`
- **Framing**: Pure open-source GPL-2.0 QEMU 10.2.4 integration experiment (read-only on QEMU source).
- **Zero Rebuild Required**: Reuse `../z502-c103-m3-4l/.local/build` (QEMU 10.2.4) and fresh copies of the M3-4l native-formatted 4 GiB SD card (`NIKON Z50_2`) + fresh copies of NAND / SNOR_USER. Do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Motivation
- Our `SNOR_USER` came from a real camera previously configured for `H+` / `PRE` (pre-release capture) + `RAW L` + silent mode (`M4-2e`, `M4-2j`), and we have NEVER tested switching release mode to **`S` (Single frame)** + **`JPEG FINE`** or executing native **Setup Menu → Reset all settings**!

## Two Controlled Live Runs (< 6 min total)
Common baseline: `lens=on,G0=0,C12=1,mcu-mode-adc=1531,battery-standin=on,sio-sink=9:8:7,z9-capture=on`, real MCU (`-smp 4,maxcpus=5`), DX 5600×3728 RGGB14 bars, fresh formatted SD copy.
1. **Run 1 (Switch Release Mode → `S` + Image Quality → `FINE` JPEG)**:
   - Boot to M-mode DX HUD, open Photo Shooting Menu (or `i` menu), change Release Mode to **`S` (Single frame)** and Image Quality to **`JPEG FINE`** (verify via screendump), exit cleanly back to DX HUD.
   - Check HUD for shutter speed / aperture / ISO, read HMP `0x0A03CF1134` (`bit 92`) and `0x0A03CE2F10` (`bit 5`), then send `half` (1 s) → `half+full` (0.5 s) → release (3 s), recording D980 / TENC / SD writes and `DCIM/` export.
2. **Run 2 (Native Setup Menu → "Reset all settings")**:
   - Boot to M-mode DX HUD, navigate Setup Menu → **重设所有设定 (Reset all settings)** → confirm reset (verify via screendump), wait to return to DX HUD.
   - Check HUD for shutter speed / aperture / ISO, read HMP `0x0A03CF1134` (`bit 92`) and `0x0A03CE2F10` (`bit 5`), and try `half` (1 s) → `half+full` (0.5 s) → release (3 s), recording D980 / TENC / SD writes!

## Deliverables
- `docs/evidence/M4-5i-reset-and-single-shot.md` (≤ 45 lines, crisp table for Run 1 & Run 2 + exact HUD state, `bit 92`, and capture/SD counts; raw logs & screenshots stay under `.local/m4-5i/`).
- Run `python tools/check_project.py` → PASS, then commit on `m4/reset-settings-and-single-shot`.
