# Workpack M4-5u (DeepSeek) — Static Last-Centimeter Trace: `0x40FFE548..0x40FFE5E0` → `0x4100C9E8` → `[0x0A035D2F20]`

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-5u`
- **Branch**: `m4/aesv-4100c9e8-gate-static`
- **Scope**: Pure static read-only analysis on `.local/inputs/eg2295_0103d0.bi` (base `0x40160000`). Do NOT start QEMU; do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.
- **Speed Guard (MANDATORY)**: Write ONE self-contained Python script `.local/m4-5u/batch_m4_5u.py` that finishes in **< 5 seconds** (vectorized address/BL scan + bounded Capstone windows `<= 0x600 B` each; NO full 80 MB linear disassembly).

## Target Questions (3 Exact Points)
`M4-5q` + `M4-5r` proved `0x0A035D2EA0` (`"AESV"`) `bit 2`/`bit 5` are ONLY set by `0x40D75B44` (`0x4100CBA0`) and `0x40D75C0C` (`0x4100CA88`) inside `0x4100C9E8`, which is called at `0x40FFE5B0` (message `0x0411000A`, fired 85× in cold boot!).
1. **Gate before `0x40FFE5B0` (`0x40FFE548..0x40FFE5E0`)**:
   - Disassemble `0x40FFE548..0x40FFE5E0` in `0x40FFE3A8`. After matching `w0 == 0x0411000A`, what exact condition(s) guard reaching `0x40FFE5B0 bl 0x4100C9E8`?
2. **All gates inside `0x4100C9E8` (`0x4100C9E8..0x4100CC00`)**:
   - Disassemble the full body of `0x4100C9E8`. What exact conditions/fields/calls decide whether it reaches `0x4100CA88 bl 0x40D75C0C` (`bit 5`) or `0x4100CBA0 bl 0x40D75B44` (`bit 2`), versus returning early?
3. **All writers of `[0x0A035D2F20]`** (checked by `0x40D75B78`/`0x40D75C40`: `cmp w8, #1; b.eq` skips setting bit 2/5):
   - Vector-search all code sites constructing `0x0A035D2F20` (or `0x0A035D2EA0` + `0x80` offset) and list every instruction that writes `1` or `0` to `0x0A035D2F20`.

## Deliverables
- `docs/evidence/M4-5u-aesv-4100c9e8-gate.md` (≤ 45 lines, dense evidence tables + script runtime & assertion count).
- `workpacks/M4-5u-deepseek-deliverable.md` (≤ 15 lines).
- Run `python tools/check_project.py` → PASS, then commit on `m4/aesv-4100c9e8-gate-static`.
