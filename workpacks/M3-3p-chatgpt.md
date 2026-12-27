# Workpack M3-3p (ChatGPT) — 5-Minute 2-Hop Live Watch: Trace `status=6` Producer Back From `0x080204cc` (`LR=0x080322a1`)

> **Project**: Open-source QEMU 10.2.4 TCG plugin diagnostics (`GPL-2.0-or-later`) for `nikon-z502-c103` — **Zero `qemu/` C changes**
> **Workspace**: `f:\qwen3.8\nikonea\z502-c103-qemu` (create an isolated git worktree on branch `m3/mcu-status6-producer`, e.g. `../z502-c103-m3-3p`, based on latest `main`)

## 1. Objective (Pinpoint Exact MCU Producer of `status=6` in 2 Hops, ≤ 2.5s Boot)

`M3-3o` revealed two decisive facts:
1. At `t = 1.951943s`, MCU `0x080204cc` (`memcpy`, `LR=0x080322a1`) writes `0x00060000` to `0x2001a33c` (making the `9/2/1` TX payload `01 00 00 00 06 00 00 00`).
2. `GPIOC` `moder = 0x44440144` and `odr = 0x0a00` prove that **`PC9` and `PC11` are configured as OUTPUTS (`mode=01`) by the guest MCU**, not shutter sensor inputs!

Use the same fast 2.5s WSL cold-boot TCG watch harness from `M3-3o` to trace **backward 2–3 hops** from `0x2001a33c` until hitting the **non-memcpy MCU function that originates scalar `6`**:

1. **Hop 1**: On the exact store at `PC=0x080204cc` writing `0x00060000` to `0x2001a33c`, log the source pointer (`R1` / `R0..R3` / `LR`) of `memcpy` → call this source address `ADDR1`.
2. **Hop 2 (and Hop 3 if `ADDR1` is also filled by a queue copy)**: Re-run the 2.5s cold boot watching stores to `ADDR1` (and if needed its source `ADDR2`) until you hit the **exact MCU PC (and `LR` + top 8 Flash return addresses on `SP`)** that computes/stores `6` (not a generic `memcpy`!).
3. **Also record all `Z63_STM32: GPIO* inputs read` lines** from `qemu.stderr` during `0..2.5s` (ports A–G `idr`, `moder`, `pupdr`, `pc`, `lr`) AND the last 10 `GPIO* IDR` reads right before the `status=6` producer PC fires!

## 2. Deliverables & Constraints

1. `docs/evidence/M3-3p-status6-producer.md` (≤ 65 lines):
   - Exact hop chain (`0x2001a33c` ← `ADDR1` ← ... ← producer PC & `LR` & `SP` Flash return addresses)
   - Exact GPIO IDR reads immediately preceding the producer PC (port, offset, value, `moder`, `pc`, `lr`)
   - Summary table of all `GPIOA..G` `inputs read` lines during `0..2.5s`.
2. `.local/specs/M3-3p-status6-producer-spec.md` (clean copy of the same tables).
3. **Strict Boundaries**:
   - Do **NOT** modify `qemu/`, `tools/build.py`, `project/roadmap.json`, or `dashboard/index.html`.
   - Do **NOT** commit `.local/` files or raw logs.

## 3. Verification Commands

```powershell
python tools/check_project.py
```

Commit `docs/evidence/M3-3p-status6-producer.md` on branch `m3/mcu-status6-producer` and report commit hash + the exact producer PC and preceding GPIO/TIM reads.
