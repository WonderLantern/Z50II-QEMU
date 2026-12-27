# Workpack M4-2j (ChatGPT #2) — Live Test of MF (Manual Focus) & Lens-Off M-Mode First Still Capture

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-2j`
- **Branch**: `m4/mf-and-lensoff-still-test`
- **Framing**: Pure open-source GPL-2.0 QEMU 10.2.4 integration experiment (read-only on QEMU source).
- **Zero Rebuild Required**: Reuse the already-built QEMU 10.2.4 binary from `../z502-c103-m3-4l/.local/build` and a fresh copy of the M3-4l native-formatted 4 GiB SD card (`NIKON Z50_2`). Do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Motivation (`M4-2d` + Nikon Focus-Priority Behavior)
- Our synthetic Z-mount lens (`lens=on`) has NO autofocus motor / focus-locked reply (`M4-2d`). On real Nikon Z bodies, default **AF-S / AF-A with Focus Priority (`a2`)** blocks shutter full-press indefinitely until focus locks!
- Furthermore, `M4-2d` explicitly noted that **`z63-qemu`'s working first-still recipe ran WITHOUT a lens peer (`lens=off`)** in M mode!

## Two Controlled Live Runs (< 5 min total)
Common baseline: `mcu-mode-adc=1531` (M mode), real MCU (`-smp 4,maxcpus=5`), DX 5600×3728 RGGB14 bars, `battery-standin=on`, fresh copy of native-formatted 4 GiB SD card.
1. **Run 1 (`lens=off`, `G0=1`, M mode — matching Z6III README first-still recipe)**:
   - Boot to M-mode DX HUD (confirm HUD icons via screendump: focus mode, release mode, shutter speed, shots remaining).
   - Read HMP `0x0A03CF1134` (`bit 92`) before press.
   - Send `half` (1.0 s) → `half+full` (0.5 s) → `""` (release, observe 5.0 s).
   - Record `bit 92` after, capture-sync (`a3:12`/`a3:7`), D980 single-shot requests, TENC writes, JPEG jobs, SD write blocks, and `tools/sd_export.py` DCIM file count.
2. **Run 2 (`lens=on,G0=0,C12=1`, switch Focus Mode to `MF` via `i` menu or Photo Shooting Menu)**:
   - Boot to M-mode DX HUD, inspect current HUD focus mode (AF-A / AF-S / AF-C / MF) from screendump.
   - Switch Focus Mode to **`MF`** via `i` menu (or native menu), exit cleanly back to DX HUD and confirm **`MF`** icon on HUD via screendump.
   - Read HMP `0x0A03CF1134` (`bit 92`), then send `half` (1.0 s) → `half+full` (0.5 s) → `""` (release, observe 5.0 s).
   - Record `bit 92`, capture-sync, D980, TENC, JPEG, SD write blocks, and exported `DCIM/` files (if any JPG/NEF is written, run `tools/audit_media_c103.py` on it!).

## Deliverables
- `docs/evidence/M4-2j-mf-and-lensoff-still.md` (≤ 45 lines, crisp table for Run 1 & Run 2 + exact HUD mode/focus/release-mode readings + capture/SD counts; raw logs & screenshots stay under `.local/m4-2j/`).
- Run `python tools/check_project.py` → PASS, then commit on `m4/mf-and-lensoff-still-test`.
