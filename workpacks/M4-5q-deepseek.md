# Workpack M4-5q (DeepSeek) — Static Root Cause: `0x0A035D2EA0` Event `bit 2`/`bit 5` Setters & `0x40D73BF8` Gates

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-5q`
- **Branch**: `m4/0a035d2ea0-bit2-bit5-static`
- **Scope**: Pure static read-only analysis on `.local/inputs/eg2295_0103d0.bi` (base `0x40160000`). Do NOT start QEMU; do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.
- **Speed Guard (MANDATORY)**: Write ONE self-contained Python script `.local/m4-5q/batch_m4_5q.py` that finishes in **< 5 seconds** (vectorized address/BL scan + bounded Capstone windows `<= 0x600 B` each; NO full 80 MB linear disassembly).

## Target Questions (3 Exact Points)
`M4-5m` + `M4-5n` proved the ONLY live `clrA(92)` path is `0x40FFC7FC` receiving `w0=0x041E0001` (`[0x0A03F548B0]==2` is ALREADY satisfied!), and the ONLY sender of `0x041E0001` is `0x40D73BF8` (event handler on object `0x0A035D2EA0`, mask `0x3f`) when **`bit 2` (`0x4`)** or **`bit 5` (`0x20`)** is set.
1. **Who sets `bit 2` (`0x4`) and `bit 5` (`0x20`) on `0x0A035D2EA0` (or its event group)?**
   - Inspect `0x40D73B74` (where `0x40D73BF8` is registered via `0x40C0020C(0x0A035D2EA0, 0x40D73BF8, 0x3f, handle)`) to find the exact event-group/signal address used by `0x0A035D2EA0`.
   - Find ALL code sites in the image that construct `0x0A035D2EA0` (or call the set-event helper on it) with `bit 2` (`0x4`) or `bit 5` (`0x20`) — and list what hardware/ISR/MCU/service triggers each one!
2. **Inside `0x40D73BF8`, are there any gates between `bit 2` (`0x40D73CF4`) / `bit 5` (`0x40D746C4`) and the `0x041E0001` sends (`0x40D74688` / `0x40D74AEC`)?**
   - Summarize the exact branch conditions inside `0x40D73CF4..0x40D74690` and `0x40D746C4..0x40D74AF0`.
3. **Which bit(s) in `0x40D73BF8` send `0x041E0002`** (which fired 42 times in `M4-5m`)? Contrast with `0x041E0001` (0 times).

## Deliverables
- `docs/evidence/M4-5q-0a035d2ea0-event-setters.md` (≤ 45 lines, dense evidence table + script runtime & assertion count).
- `workpacks/M4-5q-deepseek-deliverable.md` (≤ 15 lines).
- Run `python tools/check_project.py` → PASS, then commit on `m4/0a035d2ea0-bit2-bit5-static`.
