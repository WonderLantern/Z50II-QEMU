# Workpack M4-3e (DeepSeek) — Static Identification of `0x40C14C6C` (SIO 7) & `0x40F7672C` (`[43]`) / `state=0x20` Trigger

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-3e`
- **Branch**: `m4/sio7-and-state20-static`
- **Hard Speed Rule**: Single Python script, narrow byte/address window only, **runtime MUST be < 5 seconds**. NEVER linearly disassemble the full 80 MB `eg2295_0103d0.bi`.
- **Hard Scope Rule**: Pure static read-only analysis. Do NOT start QEMU. Do NOT edit `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Context (`M4-2n` + `M4-2p`)
- `M4-2p` observed **`SIO 7`** unclocked with first word **`0x10f1`** from **`PC = 0x40C14C6C`** plus 8 DMA configs.
- `M4-2n` traced `0x40F4052C` (`bit 5`) up to `state-code 0x20` (`0x40F978F8` / `0x40F9EDA0`) ← `0x40F9739C` ← `0x40F7672C` (`0x44C8EDC0[43]` in `0x40F75054`).

## Three Concrete Questions (Static, < 5s)
1. **What peripheral/subsystem is `0x40C14C6C` (`SIO 7`, `0x10f1`)?**
   - Inspect ~1 KB around `0x40C14C6C` + its caller(s) to identify what device EG talks to on `SIO 7` (e.g., BVRPRO / Sensor / Flash / Front-End IC) and whether it expects a specific reply byte or just clocking (`sio-sink=9:8:7`).
2. **Who passes `state-code 0x20` to `0x40F978F8` / `0x40F9EDA0`?**
   - Inspect the narrow ~1 KB around `0x40F978F8` and `0x40F9EDA0` to see where `w8` comes from (register/struct field/table) and what event transitions it to `0x20`.
3. **What index-43 message ID maps to `0x44C8EDC0[43]` (`0x40F7672C`) in `0x40F75054`?**
   - Inspect the dispatch header at `0x40F75054..0x40F75200` (~430 B) to see how index `43` is computed from `w0` (e.g., base message ID + 43, or parallel ID lookup table).

## Deliverables
- `docs/evidence/M4-3e-sio7-and-state20.md` (≤ 45 lines, crisp table + exact addresses & answers).
- `workpacks/M4-3e-deepseek-deliverable.md` (≤ 18 lines receipt).
- Script stays under `.local/m4-3e/` (untracked).
- Run `python tools/check_project.py` → PASS, then commit on `m4/sio7-and-state20-static`.
