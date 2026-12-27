# Workpack M4-2e (ChatGPT #1) — Live Test of Silent/Electronic Shutter + 3s Half-Press + `zf-lens-settings=50:100`

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-2e`
- **Branch**: `m4/silent-3s-half-and-lens-profile`
- **Framing**: Pure open-source GPL-2.0 QEMU 10.2.4 integration experiment (read-only on QEMU source).
- **Zero Rebuild Required**: Reuse the already-built QEMU 10.2.4 binary from `../z502-c103-m3-4l/.local/build` (with `PG0 + PB11/PA9` lens wired) and a fresh copy of the M3-4l native-formatted 4 GiB SD card (`NIKON Z50_2`). Do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Motivation (`M4-2d`)
- `M4-2d` highlighted that Z6III first-still capture explicitly requires **silent / electronic shutter (`d6`)** followed by **~3 s continuous half-press → add full-press** without an extra half-press, and that Z50II's earlier silent-mode attempt (`M4-1g`) predated our `G8=a3:12+D5=a3:7` MENU-exit fix and `PG0+PB11` lens fix.
- `M4-2d` also noted `zf-lens-settings=50:100` modifies `0x2870` lens metadata (`24/183 → 80/80`).

## Three Short Controlled Runs (< 5 min total)
Common baseline: `lens=on,G0=0,C12=1,mcu-mode-adc=1531`, real MCU (`-smp 4,maxcpus=5`), fresh copy of native-formatted 4 GiB SD card. Before and after each shutter attempt, capture HMP `xp /1wx 0x0A03CF1134` (`bit 92`) and check capture-sync (`a3:12`/`a3:7`), D980 single-shot requests, TENC writes, JPEG jobs, and SD write blocks / exported `DCIM/` files.
1. **Run A (3 s half-press control)**: Boot to M-mode DX HUD → continuous `half` **3.0 s** → `half+full` **0.5 s** → release `""` and observe 3 s.
2. **Run B (`zf-lens-settings=50:100` control)**: Same as Run A, adding `zf-lens-settings=50:100` (confirm `0x2870` lens frame change in log).
3. **Run C (Native Silent / Electronic Shutter ON → clean MENU exit → 3 s half-press)**:
   - Boot to M-mode DX HUD, open native MENU, enable **Silent mode** (or `d5/d6` Electronic shutter — verify via screendump), exit MENU cleanly back to DX HUD (confirm silent/electronic icon on HUD, no Err), read HMP `0x0A03CF1134` (`bit 92`) right after returning to HUD, then run continuous `half` **3.0 s** → `half+full` **0.5 s** → release `""` and observe 5 s (plus export `DCIM/` if any SD writes occur!).

## Deliverables
- `docs/evidence/M4-2e-silent-3s-and-profile.md` (≤ 45 lines, crisp comparison table for Runs A/B/C + exact `bit 92` and SD/D980 counts; raw logs/screenshots stay under `.local/m4-2e/`).
- Run `python tools/check_project.py` → PASS, then commit on `m4/silent-3s-half-and-lens-profile`.
