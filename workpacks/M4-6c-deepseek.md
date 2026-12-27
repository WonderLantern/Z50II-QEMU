# Workpack M4-6c (DeepSeek) — Static Senders of `0x0411000A`, Writers of `0x0A03F56D18` List & `S[0x14]/S[0x15]/S[0x17]`

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-6c`
- **Branch**: `m4/0411000a-and-s14-static`
- **Scope**: Pure static read-only analysis on `.local/inputs/eg2295_0103d0.bi` (base `0x40160000`). Do NOT start QEMU; do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.
- **Speed Guard (MANDATORY)**: Write ONE self-contained Python script `.local/m4-6c/batch_m4_6c.py` that finishes in **< 5 seconds** (vectorized 4-byte pattern/address scan + bounded Capstone windows `<= 0x600 B` each; NO full 80 MB linear disassembly).

## Target Questions (3 Exact Points)
`M4-5u` proved reaching `0x4100C9E8` → `AESV bit 2/5` depends on: (1) message `0x0411000A` arriving at `0x40FFE3A8`, (2) `x19` being present in list `0x0A03F56D18`, and (3) `S = [x19+0xa58]` flags `S[0x14]`, `S[0x15]`, `S[0x17]`.
1. **All senders of message `0x0411000A`**:
   - Vector-search all `movz`/`movk` constructions of `0x0411000A` (and 4-byte literals if any) across the image.
   - List every sender function and what triggers it (e.g., FrontEnd/LiveView/Statistics/Exposure callback).
2. **Who inserts into list `0x0A03F56D18`?**
   - Vector-search all code sites constructing `0x0A03F56D18`. List the insert/remove functions and their callers.
3. **Who writes `S[0x14]`, `S[0x15]`, `S[0x17]` (`S = [obj+0xa58]`)?**
   - Search inside the `FrontEnd` module (`0x40FF8000..0x41010000`, bounded vector scan of `ldr x*, [x*, #0xa58]` followed within 16 insns by `strb` to `#0x14`/`#0x15`/`#0x17`). List every writer function and exact condition!

## Deliverables
- `docs/evidence/M4-6c-0411000a-and-s14-static.md` (≤ 45 lines, dense evidence tables + script runtime & assertion count).
- `workpacks/M4-6c-deepseek-deliverable.md` (≤ 15 lines).
- Run `python tools/check_project.py` → PASS, then commit on `m4/0411000a-and-s14-static`.
