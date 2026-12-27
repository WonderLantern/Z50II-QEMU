# Workpack M4-5k (DeepSeek) — Static Disassembly of `0x40cafe20` / `0x40cb0afc` (Bit-5 Disable) & `0x0a302cb60` `0x200000` Consumer

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-5k`
- **Branch**: `m4/40cafe20-and-200000-static`
- **Hard Speed Rule**: Single Python script, narrow window only, **runtime MUST be < 5 seconds**. NEVER linearly disassemble the full 80 MB `eg2295_0103d0.bi`.
- **Hard Scope Rule**: Pure static read-only analysis. Do NOT start QEMU. Do NOT edit `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Context (`M4-5e` + `M4-5g`)
- `M4-5e` showed C1.03 enables `0x150c020c` bit 5 (`Statistics`), ACKs 4 frames, and then immediately disables bit 5 at `3.691 s` via `0x40caf908(w1=0)` (`0x40cafe20` or `0x40cb0afc`), never re-enabling it.
- `M4-5g` showed each ACKed bit 5 triggers `0x40caef14` → `bl 0x40cb0eac` / `bl 0x40d309b4(0x0a302cb60, 0x200000)`.

## Three Concrete Questions (Static, < 5s)
1. **Disassemble `0x40cafc50..0x40caff00` (~688 B) and `0x40cb0a00..0x40cb0c00` (~512 B)**:
   - Explain what `0x40cafe20` and `0x40cb0afc` are doing when they call `0x40caf908(w1=0)` (is disabling bit 5 after 4 frames normal boot-phase teardown, or an error/abort path?) and who calls them!
2. **Who waits on `0x0a302cb60` bit `0x200000` (and what does `0x40cb0eac` do)?**
   - Inspect ~512 B around `0x40cb0eac` and find who consumes `0x0a302cb60` event `0x200000` (to see whether `Statistics` feeds AE/Exposure/FrontEndService or only a specific calibration phase).
3. **Who calls the 3 enable sites (`0x40caf8e0`, `0x40cafd40`, `0x40cb0878`)** — specifically, what normally re-enables `0x150c020c` bit 5 for Live View metering after the `150C` reset at `3.80 s`?

## Deliverables
- `docs/evidence/M4-5k-40cafe20-and-200000.md` (≤ 45 lines, crisp table + exact addresses & answers).
- `workpacks/M4-5k-deepseek-deliverable.md` (≤ 18 lines receipt).
- Script stays under `.local/m4-5k/` (untracked).
- Run `python tools/check_project.py` → PASS, then commit on `m4/40cafe20-and-200000-static`.
