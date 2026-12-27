# Workpack M4-5g (DeepSeek) — Static Lookup of C1.03 `0x150C020C`/`0x150C0210` Bit 5 (`0x20`) ISR & Handler

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-5g`
- **Branch**: `m4/150c-bit5-isr-static`
- **Hard Speed Rule**: Single Python script, fast 4-byte pattern match + narrow window disassembly only, **runtime MUST be < 5 seconds**. NEVER linearly disassemble the full 80 MB `eg2295_0103d0.bi`.
- **Hard Scope Rule**: Pure static read-only analysis. Do NOT start QEMU. Do NOT edit `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Context (`M4-5b` + `M4-5d`)
- `Statistics` (metering/AE) deadlocks at frame 5 with `0x150c0210` bit 5 (`0x20`) stuck pending (`5 frames / 5 completions / 3 acks`), leaving M-mode HUD exposure blank and `bit 92 = 1`.

## Three Concrete Questions (Static, < 5s)
1. **Locate C1.03's `0x150C0000` (`+0x20c` / `+0x210`) ISR and bit 5 (`0x20`) handler**:
   - Fast vectorized scan for `0x150c0000` (`movk x?, #0x150c, lsl #16`) + nearby `#0x20c` / `#0x210` accesses in `eg2295_0103d0.bi`.
   - Identify the exact ISR entry address and the **GIC INTID** C1.03 registers for `0x150c` (verify whether it matches Z6III/Zf's `engine150c_irq` INTID!).
2. **Trace how C1.03 handles `0x150c0210 bit 5 (0x20)`**:
   - Disassemble ~1 KB around the bit 5 (`0x20`) handler: what callback/event/flag does it trigger, and **under what exact condition does C1.03 mask `0x150c020c bit 5` or stop writing W1C `0x20` to `0x150c0210`**?
3. **Check whether C1.03 has a different `0x150c` IRQ status/clear offset** (e.g., `+0x210` vs `+0x204`) for Statistics completion vs Z6III/Zf.

## Deliverables
- `docs/evidence/M4-5g-150c-bit5-isr.md` (≤ 45 lines, crisp table + exact ISR address, GIC INTID, and bit 5 handling).
- `workpacks/M4-5g-deepseek-deliverable.md` (≤ 18 lines receipt).
- Script stays under `.local/m4-5g/` (untracked).
- Run `python tools/check_project.py` → PASS, then commit on `m4/150c-bit5-isr-static`.
