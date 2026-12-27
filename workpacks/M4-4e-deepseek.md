# Workpack M4-4e (DeepSeek) — Static Trace of `0x0A03CE8470+0x10` State `0→1→2→3` Transitions & `0x40F7672C` Dispatch

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-4e`
- **Branch**: `m4/ce8470-state-machine-static`
- **Hard Speed Rule**: Single Python script, fast narrow window / address reference search only, **runtime MUST be < 5 seconds**. NEVER linearly disassemble the full 80 MB `eg2295_0103d0.bi`.
- **Hard Scope Rule**: Pure static read-only analysis. Do NOT start QEMU. Do NOT edit `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Context (`M4-3h`)
- `M4-3h` (0.842s) showed the ONLY two paths into `0x40F9739C` (which drives `state 0x20 → 0x40F4052C (bit 5) → 0x40F58EA8 → bit 92` clear) are:
  1. `BL 0x40F76768` inside `0x40F7672C` (`0x44C8EDC0[43]`), and
  2. `B 0x40F9B3EC` inside `0x40F9B334`, operating on state object **`0x0A03CE8470`** (`+0x10` state == 3; called by `0x40F93D88` and `0x40F82BBC` when `+0x10 == 2`).

## Three Concrete Questions (Static, < 5s)
1. **What module/service owns `0x0A03CE8470`, and what transitions `[0x0A03CE8470 + 0x10]` through `0 → 1 → 2 → 3`?**
   - Find all references to `0x0A03CE8470` (`movz/movk` or `adrp+add` in `0x40F70000..0x40FB0000`, 256 KB window — takes < 0.5s!).
   - List every writer to `[0x0A03CE8470 + 0x10]` and what event/message/condition advances it from `0` to `1`, `2`, and `3`.
2. **Who calls `0x40F93D80` (`BL 0x40F93D88`) and `0x40F82B7C` (`B 0x40F82BBC`)?**
   - Trace 1–2 levels upstream of both callers of `0x40F9B334`.
3. **Which `0x40F75054` switch window (or message ID) actually dispatches to `0x40F7672C` (`0x44C8EDC0[43]`)?**
   - Inspect ONLY the dispatch header `0x40F75054..0x40F75700` (~1.7 KB) to find the exact `cmp`/`add`/`sub` window that indexes `0x40F7672C`!

## Deliverables
- `docs/evidence/M4-4e-ce8470-state-machine.md` (≤ 45 lines, crisp table + exact addresses & transition triggers).
- `workpacks/M4-4e-deepseek-deliverable.md` (≤ 18 lines receipt).
- Script stays under `.local/m4-4e/` (untracked).
- Run `python tools/check_project.py` → PASS, then commit on `m4/ce8470-state-machine-static`.
