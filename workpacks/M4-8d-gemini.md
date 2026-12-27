# Workpack M4-8d (Gemini) — Cross-Repo Audit: Why `Z63_POWER` (`power-hold` Drop) Fires After Shot #1 & How Z6III/Zf Prevent Shutdown During Multi-Shot

- **Scope**: Pure cross-repo source/patch/doc audit ONLY (read `f:/qwen3.8/nikonea/z63-qemu`, `f:/qwen3.8/nikonea/zf-qemu`, `f:/qwen3.8/nikonea/z502-c103-qemu`, and `f:/qwen3.8/nikonea/z502-c103-m4-final/tests/m4_he_still.py`).
- **Constraints**:
  - Do NOT read `.local/inputs/*.bi`; do NOT run `git` or `wsl` commands; do NOT modify any existing file.
  - Write ONLY ONE new file: `f:/qwen3.8/nikonea/z502-c103-qemu/docs/evidence/M4-8d-power-hold-and-multishot-audit.md` (≤ 60 lines).

## Background
Z50II just captured & verified its first complete `DSC_7826.JPG` (518 KB) + `DSC_7826.NEF` (8.3 MB HE TicoRAW) with clean post-shot Live View recovery, but ~16 seconds after Shot #1 (at Shot #2), EXPEED saves NOR, runs RAMDMP, and drops `power-hold` (`GPIO port 3 bit 11`, `Z63_POWER`, `QEMU exit=0`).

## Audit Questions (Cite Exact `file:line` for Every Claim)
1. **How do `z63-qemu` and `zf-qemu` handle `Z63_POWER` / `power-off=` / Standby / Auto-Power-Off during multi-shot (3+ shots) tests?**
   - Search `z63-qemu/patches/` and `zf-qemu/` for `Z63_POWER`, `power-hold`, `power-off`, `standby`, `PC5`, `battery`, and multi-shot test scripts (`3` consecutive shots).
   - Did Z6III or Zf ever hit `Z63_POWER` after Shot #1 or during a 60 s run, and what caused it (e.g., `battery-standin` vs STM32 ADC battery voltage, `PC5` polarity/debounce, `power-off=ignore`, or standby timer)?
2. **STM32 Battery Voltage / ADC Channel Check**:
   - In `zf-qemu/qemu/hw/arm/` and `z502-c103-qemu/qemu/`, check how `zf-qemu` feeds battery voltage to the real STM32F4 MCU (ADC channels / `battery-standin`) vs Z50II (`M5-1c` noted independent voltage `0x0A03CAF3EC = 6050 mV`!). Could `6050 mV` or an unmodeled STM32 ADC channel trigger low-battery power-off after Shot #1?
3. **Actionable Fix**:
   - Give the top 2 concrete, source-backed fixes so 3 consecutive `RAW + JPEG` shots complete without triggering `Z63_POWER`.

## Deliverable
- `docs/evidence/M4-8d-power-hold-and-multishot-audit.md` (≤ 60 lines, exact `file:line` table + concise verdict).
