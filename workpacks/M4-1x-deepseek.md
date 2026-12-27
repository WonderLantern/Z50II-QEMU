# Workpack M4-1x (DeepSeek) — Static Lookup of S[0x14]/S[0x15] Writers & 0x40FFC078 Trigger

- **Base**: `main` (latest commit after `M3-4j`/`M3-4k`/`M4-1w` merge)
- **Worktree**: `../z502-c103-m4-1x`
- **Branch**: `m4/s14-s15-writer-static`
- **Hard Speed Rule**: Single Python script, narrow byte/address window only, **runtime MUST be < 5 seconds**. NEVER linearly disassemble the full 80 MB `eg2295_0103d0.bi`.
- **Hard Scope Rule**: Pure static read-only analysis. Do NOT start QEMU. Do NOT edit `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Context (`M4-1v` + `M4-1w`)
- EG shutter-release gate has only ONE remaining blocking bit: **`bit 92 (0x5c)`** (`[0x0A03CF1134] = 0x10000000`).
- `clrA(92)` waits for message `0x041E0001`, emitted by `0x40D73BF8` only when `bit2 (0x4)` or `bit5 (0x20)` is set via `0x4100CBA0` / `0x4100CA88` inside `0x4100C9E8`.
- Live trace `M4-1w` proved `0x4100C9E8` IS called 85 times (all from `0x40FFE5B0` on message `0x0411000A`), with `S = [obj + 0xA58]`, and **every single call had `S[0x14] = 0` and `S[0x15] = 0`**, forcing fallback `0x4100CC34` (0 hits on `bit2`/`bit5`). Meanwhile `0x40FFC078` / `0x40FFC198` had 0 hits.

## Three Concrete Questions to Answer (Static, < 5s)
1. **Who writes `S[0x14]` and `S[0x15]` (non-zero)?**
   - Scan ONLY the local module around `0x40FFC000..0x41015000` (100 KB) — plus fast 4-byte pattern search for `strb` with imm `0x14`/`0x15` if needed — to locate every function that writes `+0x14` or `+0x15` of the `S` struct (stored at `[obj + 0xA58]`), or constructs/populates `S` before posting `0x0411000A`.
   - State the exact condition / flag / subsystem (e.g., lens ready, aperture, AF, liveview/still state, mode, etc.) that sets `S[0x14] != 0` or `S[0x15] != 0`.
2. **What is `S` (`[obj + 0xA58]`)?**
   - Identify key fields of `S` read by `0x4100C9E8` (especially `0x14`, `0x15`, `0x17`, and any nearby bytes) and where `[obj + 0xA58]` is assigned.
3. **Why did `0x40FFC078` / `0x40FFC198` have 0 hits?**
   - Check the immediate caller / vtable / message ID that dispatches to `0x40FFC078` (only ~4 KB window around `0x40FFC000`).

## Deliverables
- `docs/evidence/M4-1x-s14-s15-writer.md` (≤ 45 lines, crisp table + exact addresses & conditions).
- `workpacks/M4-1x-deepseek-deliverable.md` (≤ 18 lines receipt).
- Script stays under `.local/m4-1x/` (untracked).
- Run `python tools/check_project.py` → PASS, then commit on `m4/s14-s15-writer-static`.
