# Workpack M4-8a (DeepSeek) — Static Analysis of `pc=0x40c196d4` Reading `0x902c41200` During Still Capture

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-8a`
- **Branch**: `m4/pc-40c196d4-unmapped-static`
- **Scope**: Pure static read-only analysis on `.local/inputs/eg2295_0103d0.bi` (base `0x40160000`). Do NOT start QEMU; do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.
- **Speed Guard (MANDATORY)**: Write ONE self-contained Python script `.local/m4-8a/batch_m4_8a.py` that finishes in **< 5 seconds** (bounded Capstone windows `<= 0x600 B`; NO full 80 MB linear disassembly).

## Target Questions
During `m4-final` paired `RAW + JPEG` capture (`tmp_l5thklp`), right as SD writes began (`CMD24`), CPU hit `Z63_UNMAPPED read addr=0x902c41200..0x902c595fc size=4 pc=0x040c196d4`.
1. **What is the function containing `0x40c196d4`?**
   - Disassemble bounded window around `0x40c196d4` (`0x40c19500..0x40c19800`) and identify the function, its purpose (e.g., memcpy / checksum / DMA buffer copy / RAMDMP / cache flush / SD readback), and where the base address `0x902c41200` comes from.
2. **Who calls this function & why is the address in `0x900000000+`?**
   - List its direct BL callers (via vectorized BL scan) and explain whether `0x902c41200` is: (a) a real 4 GiB DRAM address (`0x800000000..0x9ffffffff`), (b) an uncached/alias DRAM mapping (`+0x100000000` / `-0x100000000`), or (c) an uninitialized/overflowed buffer pointer from TENC/NEF.

## Deliverables
- `docs/evidence/M4-8a-40c196d4-unmapped.md` (≤ 40 lines, dense evidence table + script runtime & assertion count).
- `workpacks/M4-8a-deepseek-deliverable.md` (≤ 15 lines).
- Run `python tools/check_project.py` → PASS, then commit on `m4/pc-40c196d4-unmapped-static`.
