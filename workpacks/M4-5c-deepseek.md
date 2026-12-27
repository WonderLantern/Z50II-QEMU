# Workpack M4-5c (DeepSeek) — Static Enumeration of All `setA(92)` (`w0=0x5c`) Sites & `0x40FFC464` Callers

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-5c`
- **Branch**: `m4/set-bit92-callers-static`
- **Hard Speed Rule**: Single Python script, fast 4-byte pattern match + narrow window disassembly only, **runtime MUST be < 5 seconds**. NEVER linearly disassemble the full 80 MB `eg2295_0103d0.bi`.
- **Hard Scope Rule**: Pure static read-only analysis. Do NOT start QEMU. Do NOT edit `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Goal (Complement to `M4-5a` Write-Watchpoint)
Find EVERY site in `eg2295_0103d0.bi` that sets **`bit 92 (0x5c)`** (`A = 0x0A03CF112C`, `word2 = 0x0A03CF1134`, `mask = 0x10000000`) and identify the exact upstream trigger of `0x40FFC464`:
1. **Enumerate all `setA(92)` / `clrA(92)` sites**: vectorized 4-byte scan for `mov w0, #0x5c` (`0x52800b80`) within ±6 insns of `bl 0x40EA17DC` or `blr x8` (or direct `0x0A03CF1134` writes). List every site, whether it sets or clears `bit 92`, and its enclosing function.
2. **Trace `0x40FFC464` (`w0 == 2` branch sets `bit 92`) 1–2 levels upstream**: who calls `0x40FFC464` with `w0 == 2`, and why? (Is `bit 92` set at boot init as "FrontEndService not ready yet", OR set on a specific error/timeout?)
3. **Briefly check the 3 sibling `setA(92)` sites from `M4-2h`** (`0x41002784`, `0x41002AD4`, `0x41006D70`): what condition triggers each one?

## Deliverables
- `docs/evidence/M4-5c-set-bit92-callers.md` (≤ 45 lines, crisp table of all `setA(92)`/`clrA(92)` sites + upstream callers).
- `workpacks/M4-5c-deepseek-deliverable.md` (≤ 18 lines receipt).
- Script stays under `.local/m4-5c/` (untracked).
- Run `python tools/check_project.py` → PASS, then commit on `m4/set-bit92-callers-static`.
