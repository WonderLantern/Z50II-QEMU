# Workpack M3-3o (ChatGPT) — 5-Minute 2.5s Live MCU Watch: Exact Caller Writing `status=6` into `9/2/1` + `GPIOC/TIM4` Trace

> **Project**: Open-source QEMU 10.2.4 TCG plugin diagnostics (`GPL-2.0-or-later`) for `nikon-z502-c103` — **Zero `qemu/` C changes**
> **Workspace**: `f:\qwen3.8\nikonea\z502-c103-qemu` (create an isolated git worktree on branch `m3/mcu-status6-watch`, e.g. `../z502-c103-m3-3o`, based on latest `main`)

## 1. Objective (Pinpoint Exact MCU Function Producing `9/2/1 status=6` in One 2.5s Run)

`M3-3l` confirmed that at `t ≈ 1.95s` after cold boot, the real Cortex-M4 MCU (`ex2295_010300.bi`) sends EX→EG `family=9, route=2, kind=1` with payload `01 00 00 00 06 00 00 00` (`status=6`), which immediately causes EG to post camera error `0x39`.

Run a single short (~2.5s) cold boot of `nikon-z502-c103` in WSL with a temporary `.local/` TCG plugin (derived from `tools/z63log-c103.c` / `z63watch.c`) to capture two exact runtime facts:

1. **Exact MCU stack trace / writer of `status=6`**:
   - Hook MCU `0x08032240` (and/or `0x080322e6` when `family==9 && kind==1`) and dump:
     - `LR`, `R0..R3`, and the top 16 words of MCU `SP` (specifically listing all Flash return addresses in `0x08000000..0x0807ffff`).
   - Also watch writes of value `6` to the shutter/mechanism state block (`0x2001b230..0x2001b2ff` and `0x2001ba00..0x2001baff`) and record the writing MCU PC + `LR`!
2. **Exact MCU GPIO/Timer activity on shutter pins during `t = 0..2.5s`**:
   - Record the first 20 reads of `GPIOC IDR` (`0x40020810`, specifically bits 6, 7, 9, 11) and any writes to `GPIOB/C ODR/BSRR` (`PB11`, `PC1`) or `TIM2`/`TIM3`/`TIM4` (`0x40000000`, `0x40000400`, `0x40000800`) CR1/DIER/CCER/CCR1..4, so we see immediately whether the MCU actually read `PC9`/`PC11` (and what values it saw) or whether it read completely different pins/timers before setting `status=6`!

## 2. Deliverables & Constraints

1. `docs/evidence/M3-3o-mcu-status6-watch.md` (≤ 70 lines) with both exact tables.
2. `.local/specs/M3-3o-mcu-status6-spec.md` (clean copy of the same tables).
3. **Strict Boundaries**:
   - Do **NOT** modify `qemu/`, `tools/build.py`, `project/roadmap.json`, or `dashboard/index.html`.
   - Do **NOT** commit `.local/` files or raw logs.

## 3. Verification Commands

```powershell
python tools/check_project.py
```

Commit `docs/evidence/M3-3o-mcu-status6-watch.md` on branch `m3/mcu-status6-watch` and report commit hash + the exact MCU PC writing `status=6` and the observed `GPIOC/TIM` accesses.
