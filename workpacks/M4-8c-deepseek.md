# Workpack M4-8c (DeepSeek) — Static Root Cause of Clean Power-Off (`pc=0x40c161e0`, `GPIO port 3 bit 11`) After Shot #1

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-8c`
- **Branch**: `m4/power-off-40c161e0-static`
- **Scope**: Pure static read-only analysis on `.local/inputs/eg2295_0103d0.bi` (base `0x40160000`). Do NOT start QEMU; do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.
- **Speed Guard (MANDATORY)**: Write ONE self-contained Python script `.local/m4-8c/batch_m4_8c.py` that finishes in **< 5 seconds** (bounded Capstone windows `<= 0x600 B` + vectorized BL scan; NO full 80 MB linear disassembly).

## Motivation
In `m4-final`, Z50II now captures and writes a complete valid `DSC_7826.JPG` (518 KB) + `DSC_7826.NEF` (8.3 MB, 14-bit HE TicoRAW) and recovers Live View cleanly with zero `Err`, **but ~16 seconds after Shot #1**, EXPEED cleanly saves NOR (`+0x5980000` / `+0x5a00000`), runs RAMDMP (`0x40c07cb4`), and drops `power-hold` (`GPIO port 3 bit 11`) at **`pc=0x40c161e0`** (`QEMU exit=0`), preventing Shot #2 and #3!

## Target Questions
1. **Call chain leading to `pc=0x40c161e0` (`GPIO port 3 bit 11` power-hold drop)**:
   - Disassemble bounded window around `0x40c161e0` and trace 2–3 levels of callers up to the service/function that decides to initiate a clean power-off (`Z63_NOR` save → `0x40c07cb4` RAMDMP → `0x40c161e0`).
2. **What exact condition(s) trigger that clean power-off?**
   - Distinguish between: (a) MCU power-switch (`PC5`) or MCU `family=4`/power-off command, (b) standby / auto-power-off timer (`c3` power-off delay), (c) low-battery shutdown (e.g., reading `0x0A03CAF3EC` = `6050 mV` independent voltage sample), or (d) an internal error/fatal watchdog that triggers NOR+RAMDMP+shutdown.

## Deliverables
- `docs/evidence/M4-8c-power-off-40c161e0.md` (≤ 45 lines, dense call-chain & trigger-condition table + script runtime & assertion count).
- `workpacks/M4-8c-deepseek-deliverable.md` (≤ 15 lines).
- Run `python tools/check_project.py` → PASS, then commit on `m4/power-off-40c161e0-static`.
