# Workpack M4-4g (DeepSeek) — Static Disassembly of `0x40F82538` (`0→1` Gate) & `0x40F82870` Callers

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-4g`
- **Branch**: `m4/40f82538-gate-static`
- **Hard Speed Rule**: Single Python script, narrow window only, **runtime MUST be < 5 seconds**. NEVER linearly disassemble the full 80 MB `eg2295_0103d0.bi`.
- **Hard Scope Rule**: Pure static read-only analysis. Do NOT start QEMU. Do NOT edit `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Context (`M4-4c` + `M4-4e`)
- `M4-4c` proved `[0x0A03CE8470 + 0x10]` stays stuck at **`0`** in `AUTO`, `P`, and `M` modes.
- `M4-4e` proved the ONLY `0 → 1` writer is `0x40F828CC` (registered by `0x40F82870`), which requires **`0x40F82538() == 1`**.

## Three Concrete Questions (Static, < 5s)
1. **Disassemble `0x40F82538..0x40F82960` (~1 KB)**:
   - List EVERY condition inside `0x40F82538` required to return `1` (exact addresses, fields, or helper calls) — this tells us why `0x0A03CE8470` never advances `0 → 1`!
2. **Who calls `0x40F82870` (the registrar of `0x40F828CC`)?**
   - Trace 1–2 levels upstream of `0x40F82870` to see what event/message/service triggers `0x40F82870`.
3. **What is `0x4046EDFC` (2nd-level caller of `0x40F82B24` in `M4-4e`) and what is `[0x0A03CE8470 + 0x20]` (`0x0000001F` observed in `M4-4c`)?**
   - Briefly inspect ~512 B around `0x4046F290` (any string/module hint) and check where `[0x0A03CE8470 + 0x20]` (bitmask `0x1f`!) is checked or modified.

## Deliverables
- `docs/evidence/M4-4g-40f82538-gate.md` (≤ 45 lines, crisp table + exact conditions & upstream callers).
- `workpacks/M4-4g-deepseek-deliverable.md` (≤ 18 lines receipt).
- Script stays under `.local/m4-4g/` (untracked).
- Run `python tools/check_project.py` → PASS, then commit on `m4/40f82538-gate-static`.
