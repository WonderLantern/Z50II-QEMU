# Workpack M4-2h (DeepSeek) — Static Lookup of `0x0400270A` Readers/Writers & `0x041E0001` vs `0x041E0002`

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-2h`
- **Branch**: `m4/0400270a-and-release-gate-static`
- **Hard Speed Rule**: Single Python script, narrow byte/address window or fast 4-byte immediate search only, **runtime MUST be < 5 seconds**. NEVER linearly disassemble the full 80 MB `eg2295_0103d0.bi`.
- **Hard Scope Rule**: Pure static read-only analysis. Do NOT start QEMU. Do NOT edit `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Context (`M4-2f` + `M4-2g`)
- `M4-2f` (0.41s) proved **`bit 92` (`0x5c`)** is `FrontEndService`'s NG bit for state item **`0x0400270A`** (`setA(92)` sets `0x0400270A=0`; `0x041E0001` sets `0x0400270A=1` and `clrA(92)`).
- `M4-2g` proved `0x40FFC7FC` received **`0x041E0002` 32 times** and `0x041E0001` 0 times during cold boot.

## Three Concrete Questions (Static, < 5s)
1. **Who reads/writes state item `0x0400270A`?**
   - Fast 4-byte immediate search for `0x270a` (`mov w?, #0x270a` / `movk #0x400, lsl #16`) across `eg2295_0103d0.bi`. List every caller/function reading or writing `0x0400270A` and explain what subsystem checks it (is it a Live-View-ready gate, Still-ready gate, or AF/Shutter/Silent gate?).
2. **What is the functional difference between `0x041E0002` (sent 32× via `0x40D73BF8` bit 3) and `0x041E0001` (sent via bit 2 / bit 5)?**
   - Inspect only the ~1 KB around `0x40D73BF8`'s bit 3 branch (`0x40D73C90..0x40D74200`) vs bit 2/5 branches to confirm what `0x041E0002` means vs `0x041E0001`.
3. **Who reads `A ∩ B` (`0x0A03CF112C` & `0x0A03CF1150`) on shutter full-press?**
   - Confirm whether `bit 92` is in fact the ONLY bit blocking shutter full-press (i.e., `B` has bit 92 set in the full-press check), OR if another check (e.g. AF focus-priority, release mode, lens status) rejects full-press BEFORE `A ∩ B` is even consulted!

## Deliverables
- `docs/evidence/M4-2h-0400270a-and-gate.md` (≤ 45 lines, crisp table + exact addresses).
- `workpacks/M4-2h-deepseek-deliverable.md` (≤ 18 lines receipt).
- Script stays under `.local/m4-2h/` (untracked).
- Run `python tools/check_project.py` → PASS, then commit on `m4/0400270a-and-release-gate-static`.
