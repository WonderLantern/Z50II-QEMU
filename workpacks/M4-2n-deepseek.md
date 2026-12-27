# Workpack M4-2n (DeepSeek) — Static Root-Cause of `0x40F4052C` (`bit 5 = 0x20` Sole Caller)

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-2n`
- **Branch**: `m4/40f4052c-bit5-root-static`
- **Hard Speed Rule**: Single Python script, narrow byte/address window only, **runtime MUST be < 5 seconds**. NEVER linearly disassemble the full 80 MB `eg2295_0103d0.bi`.
- **Hard Scope Rule**: Pure static read-only analysis. Do NOT start QEMU. Do NOT edit `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Context (`M4-2k` + `M4-2l`)
- `M4-2k` + `M4-2l` narrowed the ENTIRE `bit 92` unlock chain to ONE missing bit in `[0x0A03CE2F10]`:
  - At HUD steady-state, `[0x0A03CE2F10] = 0x000BFE00` (bits `9..17, 19` are ALL set) and `[0x0A0292F4CC] = 3 (!= 1)`.
  - `0x40F58EA8` requires `0x80240 (bits 6,9,19)` → needs `bit 6 (0x40)` → produced ONLY by self-recursion at `0x40F5882C` inside `0x40F55CAC`'s `0x14020 (bits 5,14,16)` branch → `bits 14,16` are ALREADY set → **ONLY `bit 5 (0x20)` is missing!**
  - Across the entire 80 MB firmware, **`0x40F4052C` (`b 0x40F55CAC` with `w0=0x20`) is the SOLE caller supplying `bit 5 (0x20)`!**

## Three Concrete Questions (Static, < 5s)
1. **Disassemble the function containing `0x40F4052C`** (window `0x40F40300..0x40F40600`, ~768 B):
   - State its exact function entry address, every condition gating `0x40F4052C`, and any log code (`mod=`/`a=`) or string reference inside/near it.
2. **Trace 2–3 levels upstream of `0x40F4052C`'s enclosing function**:
   - Find its callers / message-handler table / callback registration (fast pointer/BL search) until identifying the exact **message ID, service/subsystem name, or hardware/peripheral trigger** (e.g., Sensor-IF, Lens, MCU frame, D980, I2C, SD, AE/AF, etc.) that invokes it!
3. **Compare sibling low-bit callers (`0x40F40C8C=1`, `0x40F40CA8=2`, `0x40F40CCC=4`, `0x40F55764=8`, `0x40F55830=0x10`)**:
   - Briefly identify what `bit 0..bit 4` represent alongside `bit 5 (0x40F4052C)` so we understand the exact boot/init state machine of `[0x0A03CE2F10]`.

## Deliverables
- `docs/evidence/M4-2n-40f4052c-root.md` (≤ 45 lines, crisp table + exact upstream trigger chain).
- `workpacks/M4-2n-deepseek-deliverable.md` (≤ 18 lines receipt).
- Script stays under `.local/m4-2n/` (untracked).
- Run `python tools/check_project.py` → PASS, then commit on `m4/40f4052c-bit5-root-static`.
