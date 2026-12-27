# Workpack M4-5s (ChatGPT #2) — Zero-Rebuild Live A/B Test: `zf-lens-settings=50:180` & `z63-vd-statistics=off`

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-5s`
- **Branch**: `m4/ab-lens-profile-and-vd-stats`
- **Framing**: Pure open-source GPL-2.0 QEMU 10.2.4 integration experiment (read-only on QEMU source).
- **Zero Rebuild Required**: Reuse `../z502-c103-m3-4l/.local/build` (QEMU 10.2.4) and fresh copies of the M3-4l formatted 4 GiB SD (`NIKON Z50_2`). Do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Motivation
- `M4-5o` discovered that `nikon-z63.c:5181-5184` skips default `zf_profile` (`50:100`) on `nikon-z502-c103`, while `zf-lens-settings=` setter is **ungated**!
- `M4-5l` & `M4-5p` showed Zf uses `z63-vd-statistics=off;statistics-model=on` (33.3 ms independent timer) instead of `z63-vd-statistics=on` (coupled to `1508` VD, which `still-0059-0060` clears on bounded reset).

## Two Controlled 6.0 s Live Runs (< 5 min total)
Common baseline: real MCU (`-smp 4,maxcpus=5`), `lens=on,G0=0,C12=1,mcu-mode-adc=1531,battery-standin=on,sio-sink=9:8:7,z9-capture=on`, DX 5600×3728 RGGB14 bars, fresh SD copy.
1. **Run A (`zf-lens-settings=50:180`)**:
   - Add `zf-lens-settings=50:180` to `-machine`. Boot 6.0 s to M-mode DX HUD, capture `720×480` PPM screendump, read HMP `0x0A03CF1134` (`bit 92`), record `0x2870` lens log & `Z9_STATISTICS_DMA` lines.
   - If `bit 92 == 0` OR aperture `F1.8` lights up on HUD, try `half` (1 s) → `half+full` (0.5 s) → release (3 s) and record D980/TENC/SD writes.
2. **Run B (`zf-lens-settings=50:180` + `z9-capture-props=z63-vd-statistics=off;statistics-model=on`)**:
   - Boot 6.0 s to M-mode DX HUD, capture `720×480` PPM screendump, read HMP `0x0A03CF1134` (`bit 92`), record `Z9_STATISTICS_DMA` & `150C` log lines.
   - If `bit 92 == 0` OR HUD exposure lights up, try `half` → `half+full` → release and record D980/TENC/SD writes.
3. **Automated HUD Diff**: Run `python3 tools/compare_hud_diff.py --baseline <runA.ppm> --candidate <runB.ppm>` (and single-frame inspection on each) to quantitatively check `bottom_shutter_aperture` `non_black_pixels`!

## Deliverables
- `docs/evidence/M4-5s-ab-lens-and-vd-stats.md` (≤ 45 lines, crisp table comparing Baseline vs Run A vs Run B, `compare_hud_diff.py` ROI stats, `bit 92`, and any capture output; raw artifacts stay in `.local/m4-5s/`).
- Run `python tools/check_project.py` → PASS, then commit on `m4/ab-lens-profile-and-vd-stats`.
