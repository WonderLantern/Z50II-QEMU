# Workpack M4-2l (DeepSeek) — Static Map of `0x40F55CAC`'s 21 Callers & `bit 6 (0x40)` Trigger

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-2l`
- **Branch**: `m4/40f55cac-21-callers-static`
- **Hard Speed Rule**: Single Python script, narrow byte/address window only, **runtime MUST be < 5 seconds**. NEVER linearly disassemble the full 80 MB `eg2295_0103d0.bi`.
- **Hard Scope Rule**: Pure static read-only analysis. Do NOT start QEMU. Do NOT edit `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Context (`M4-1z` + `M4-2i`)
- `M4-2i` proved `bit 92` is the ONLY remaining bit in `A ∩ B` at full-press (`A[3]=0`, `A[1]&B[1]=0`, `A[2]&B[2]=0x10000000`).
- `M4-1z` proved `0x40F58EA8` (the sole writer of `S[0x14..15]` → `0x041E0001` → `clrA(92)`) is called ONLY at `0x40F58A48` inside `0x40F55CAC`, which has **21 BL/B callers** passing event bitmap `w0`, and reaches `0x40F58A48` via `w28 = [0x0A03CE2F10] | w27` → `0x40F58990 bl 0x40F3F158(0x40)` → `[0x0A0292F4CC] != 1`.

## Three Concrete Questions (Static, < 5s)
1. **Enumerate all 21 callers of `0x40F55CAC` and the exact `w0` bitmask each passes.**
   - Identify specifically which caller(s) pass **`bit 6 (0x40)`** (or any bit in `0x800240`) and what function/message/hardware event invokes those callers!
2. **What does `0x40F3F158(0x40)` check, and what is `[0x0A0292F4CC]`?**
   - Disassemble `0x40F3F158` (~512 B) and `0x40F58940..0x40F58A60` (~288 B) to state the exact pass condition to reach `0x40F58A48 (bl 0x40F58EA8)`.
3. **Why did `M4-2j` HUD show blank shutter speed & aperture in M mode?**
   - Briefly check whether the missing `0x40F55CAC` bit (`0x40` / `0x800240`) is the **AE/Exposure/Sensor-Sync/Mode-Ready** notification that both populates HUD shutter speed AND enables `0x40F58EA8 → clrA(92)`.

## Deliverables
- `docs/evidence/M4-2l-40f55cac-callers.md` (≤ 45 lines, crisp table of all callers passing `0x40`/relevant bits + exact `0x40F3F158` condition).
- `workpacks/M4-2l-deepseek-deliverable.md` (≤ 18 lines receipt).
- Script stays under `.local/m4-2l/` (untracked).
- Run `python tools/check_project.py` → PASS, then commit on `m4/40f55cac-21-callers-static`.
