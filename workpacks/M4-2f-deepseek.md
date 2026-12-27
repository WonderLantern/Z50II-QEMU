# Workpack M4-2f (DeepSeek) — Static Identification of `bit 92` Name/Meaning & Why `0x40D750A8` Didn't Emit `0x041E0001`

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-2f`
- **Branch**: `m4/bit92-meaning-and-40d750a8`
- **Hard Speed Rule**: Single Python script, narrow byte/address window only, **runtime MUST be < 5 seconds**. NEVER linearly disassemble the full 80 MB `eg2295_0103d0.bi`.
- **Hard Scope Rule**: Pure static read-only analysis. Do NOT start QEMU. Do NOT edit `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Two Concrete Questions (Static, < 5s)
1. **What is the real firmware meaning / name of `bit 92 (0x5c)` in the 136-bit gate (`A = 0x0A03CF112C`, `B = 0x0A03CF1150`)?**
   - Inspect the narrow functions around `0x40FFD048` (`clrA(92)`), `0x40FFC7FC` (its caller), `0x40D73BF8` (`0x041E0001` emitter), and any nearby string tables / debug log strings / assertion names (e.g., searching `.rodata` / strings referenced within ±16 KB of `0x40D73BF8` and `0x40FFC7FC`) to identify the exact subsystem/reason name for `bit 92` (e.g., Lens/AF/Shutter/Card/Media/LV/Battery/Silent/Flash/etc.).
2. **Why did `0x40D750A8` & `0x40D75A9C` hit 3 times during boot (`M4-2c`) without emitting `0x041E0001`?**
   - Disassemble ONLY `0x40D75000..0x40D75C60` (~3 KB) and `0x40D73B80..0x40D73E20` (~700 B).
   - Trace the exact condition inside `0x40D750A8` → `0x40D75A9C` → `0x40D73BF8` that gates sending `0x041E0001`, and state what input/field was false during those 3 boot hits.

## Deliverables
- `docs/evidence/M4-2f-bit92-meaning.md` (≤ 45 lines, crisp table + exact addresses & strings).
- `workpacks/M4-2f-deepseek-deliverable.md` (≤ 18 lines receipt).
- Script stays under `.local/m4-2f/` (untracked).
- Run `python tools/check_project.py` → PASS, then commit on `m4/bit92-meaning-and-40d750a8`.
