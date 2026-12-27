# Workpack M4-3h (DeepSeek) — Static Lookup of `0x040D002B` Sender & `0x040D0001..0x040D002B` Table

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-3h`
- **Branch**: `m4/msg-040d002b-sender-static`
- **Hard Speed Rule**: Single Python script, fast 4-byte immediate pattern match + narrow window disassembly only, **runtime MUST be < 5 seconds**. NEVER linearly disassemble the full 80 MB `eg2295_0103d0.bi`.
- **Hard Scope Rule**: Pure static read-only analysis. Do NOT start QEMU. Do NOT edit `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Context (`M4-3d` + `M4-3e`)
- `M4-3e` (0.227s) traced `0x40F4052C` (`bit 5 = 0x20` → `0x40F58EA8` → `bit 92` clear) up to **`0x40F7672C`** inside `0x40F75054`, corresponding to message **`0x040D002B`** (`index = w0 - 0x040D0001 = 0x2a`, 43rd slot).
- `M4-3d` proved `0x40F75054` received 201 messages during cold boot, including `0x040D0001` (1×) and `0x040D0017` (1×), and **0× `0x040D002B`**.

## Three Concrete Questions (Static, < 5s)
1. **Who constructs / sends `0x040D002B`?**
   - Vectorized 4-byte scan for `0x040D002B` (`mov w?, #0x2b` + `movk #0x40d, lsl #16` within ±8 ins, AND little-endian 4-byte literal `2b 00 0d 04` in `.rodata`/code) across `eg2295_0103d0.bi`.
   - Disassemble the narrow ~512 B around every sender of `0x040D002B` to identify the exact subsystem, condition, or hardware/IRQ/peripheral trigger that sends it!
2. **Verify `0x0A02AEFA8` (or `0x40F750A8` jump table) & `0x040D0017` vs `0x040D002B`**:
   - Briefly check what `0x040D0017` (which DID arrive once during cold boot) triggers in `0x40F75054`, and confirm whether `0x40F7672C` is indeed dispatched by `0x040D002B` (or another `0x040Dxxxx` ID if the jump table maps differently).
3. **Also check `0x40F9B3EC` (the second caller of `0x40F9739C` from `M4-2n`)**:
   - Inspect ~512 B around `0x40F9B3EC` so we don't miss an alternate path to `0x40F9739C → state 0x20 → 0x40F4052C`!

## Deliverables
- `docs/evidence/M4-3h-040d002b-sender.md` (≤ 45 lines, crisp table + exact sender addresses & trigger conditions).
- `workpacks/M4-3h-deepseek-deliverable.md` (≤ 18 lines receipt).
- Script stays under `.local/m4-3h/` (untracked).
- Run `python tools/check_project.py` → PASS, then commit on `m4/msg-040d002b-sender-static`.
