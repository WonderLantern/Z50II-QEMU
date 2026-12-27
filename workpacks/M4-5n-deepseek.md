# Workpack M4-5n (DeepSeek) — Static Analysis of `0x041E0001` Senders & `clrA(92)` Preconditions in `0x40FFC7FC`

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-5n`
- **Branch**: `m4/041e0001-and-clra92-static`
- **Scope**: Pure static read-only analysis on `.local/inputs/eg2295_0103d0.bi` (base `0x40160000`). Do NOT start QEMU; do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.
- **Speed Guard (MANDATORY)**: Write ONE self-contained Python script `.local/m4-5n/batch_m4_5n.py` that finishes in **< 5 seconds** (use vectorized 4-byte pattern/literal scan + bounded Capstone windows `<= 0x600 B` each; NO full 80 MB linear disassembly).

## Target Questions (3 Exact Points)
1. **Control-flow preconditions for both `clrA(92)` sites inside `0x40FFC7FC`**:
   - Disassemble bounded windows around `0x40FFC7FC` dispatch, `0x40FFD018..0x40FFD080`, and `0x40FFE000..0x40FFE080`.
   - What exact message ID (`0x041E0001` or sub-code in payload `[x0+...]`), state checks (`[0x0A03F548B0] == 2` vs `0x40D73888(0x3e7) == 1`), and branch conditions lead to `0x40FFD06C` and `0x40FFE064`?
2. **Who sends message `0x041E0001`?**
   - Vector-search the image for `0x041E0001` (4-byte literal in rodata/literal pools AND `movz`/`movk` pairs constructing `0x041E0001`).
   - List all sender functions (addresses + 1-line trigger context) and identify which service/subsystem produces `0x041E0001`.
3. **Who writes `[0x0A03F548B0] = 2` and what does `0x40D73888(0x3e7)` query?**
   - Disassemble `0x40D73888` (small window) and check what `0x3e7` (999) means; locate writers of `0x0A03F548B0` if referenced nearby or via ADRP+ADD.

## Deliverables
- `docs/evidence/M4-5n-041e0001-and-clra92-static.md` (≤ 45 lines, dense evidence tables + exact script runtime & assertion count).
- `workpacks/M4-5n-deepseek-deliverable.md` (≤ 15 lines).
- Run `python tools/check_project.py` → PASS, then commit on `m4/041e0001-and-clra92-static`.
