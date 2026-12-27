# Workpack M4-1z (DeepSeek) — Static Lookup of `[base+0x590]+0x24E0` Writer, `0x40F58EC0` Callers & `bit14` Message IDs

- **Base**: `main` (latest commit after `M3-4l` merge & M3 closeout)
- **Worktree**: `../z502-c103-m4-1z`
- **Branch**: `m4/offset-24e0-and-bit14-static`
- **Hard Speed Rule**: Single Python script, narrow byte/address window or vectorized 4-byte immediate search only, **runtime MUST be < 5 seconds**. NEVER linearly disassemble the full 80 MB `eg2295_0103d0.bi`.
- **Hard Scope Rule**: Pure static read-only analysis. Do NOT start QEMU. Do NOT edit `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Context (`M4-1x`)
- `M4-1x` proved `S[0x14..0x15]` (the gate preventing `0x4100C9E8` from registering `bit2`/`bit5` → `0x041E0001` → `clrA(92)`) is written by **`0x40F59A18`** inside **`0x40F58EC0`**: `strh w10, [x8, #0x14]`, where `w10 = [[x19 + 0x590] + 0x24E0]`, plus `S[0x17] = 1`.
- Meanwhile `0x40FFC078` / `0x40FFC198` (the alternate caller of `0x4100C9E8`) sits behind event `[0x0A03F546B0]` **`bit14 (0x4000)`**, set at exactly 3 sites inside `0x40FFE3A8`: `0x40FFF88C`, `0x40FFF980`, `0x40FFFAC8`, plus `[0x0A03F55AA0 + 0x10] != 0`.

## Three Concrete Questions to Answer (Static, < 5s)
1. **Who writes `[base + 0x590] + 0x24E0` (non-zero)?**
   - Search `eg2295_0103d0.bi` via fast 4-byte instruction pattern (`mov w?, #0x24e0` = `0x52849c00` masked) to find ALL readers/writers of offset `0x24E0` in seconds!
   - Identify every function that writes non-zero to `+0x24E0`, what subsystem/service it belongs to, and what hardware/software condition triggers it.
2. **Who calls `0x40F58EC0`?**
   - Find direct `bl 0x40F58EC0` callers or descriptor/vtable entries pointing to `0x40F58EC0` (fast `bytes.find` for little-endian `0x40F58EC0` / `bl` encoding), and state what event/message triggers `0x40F58EC0`.
3. **Which message IDs in `0x40FFE3A8` reach `0x40FFF88C`, `0x40FFF980`, and `0x40FFFAC8` (`bit14 = 0x4000`)?**
   - Inspect only the ~8 KB around `0x40FFE3A8..0x41000200` to map those 3 `bit14` sites back to their exact `w0` message IDs, and check who sets `[0x0A03F55AA0 + 0x10] != 0`.

## Deliverables
- `docs/evidence/M4-1z-24e0-and-bit14.md` (≤ 45 lines, crisp table + exact addresses & conditions).
- `workpacks/M4-1z-deepseek-deliverable.md` (≤ 18 lines receipt).
- Script stays under `.local/m4-1z/` (untracked).
- Run `python tools/check_project.py` → PASS, then commit on `m4/offset-24e0-and-bit14-static`.
