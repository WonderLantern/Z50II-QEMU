# Workpack M4-7b (Gemini #2) — Cross-Repo Audit: Post-Shot `Err` & Live View Recovery (`0039` / `0059` / `0060` vs Z50II)

- **Scope**: Pure cross-repo source/patch audit ONLY (read `f:/qwen3.8/nikonea/z502-c103-qemu/qemu/`, `f:/qwen3.8/nikonea/z63-qemu/patches/0037*..0060*`, `f:/qwen3.8/nikonea/zf-qemu/qemu/`).
- **Constraints**:
  - Do NOT read `.local/inputs/*.bi` (80 MB firmware binaries).
  - Do NOT run `git` or `wsl` commands; do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.
  - Write ONLY ONE new file: `f:/qwen3.8/nikonea/z502-c103-qemu/docs/evidence/M4-7b-post-shot-err-recovery-audit.md` (≤ 60 lines).

## Background (From `M4-unblock-bit92.md`)
- Z50II successfully captured and wrote valid `DSC_7826.JPG` (518,032 B, `5568×3712` + 2 previews) to SD with `UNMODELLED=0 / Z63_STOP=0 / 0x38 NACK=0`, **but displayed `Err` after the shot**, preventing 3 consecutive shots and Live View recovery.

## Audit Questions (Cite Exact `file:line` for Every Claim)
1. **Mechanical / Auto / EFCS vs Electronic Shutter (`d6`) in Z6III (`0039`, `0059`, `0060`) and Zf**:
   - In `z63-qemu/patches/0039`, `0059`, and `0060`, what happens after a single shot completes when using mechanical/auto shutter vs silent/electronic shutter?
   - Does `nikon-z502-shutter-lens.h` (shutter curtain position sensor PC6/PC7 + motor drive) need to advance during a mechanical shot, OR did Z6III/Zf require Silent Mode / Electronic Shutter (`d6`) for clean post-shot Live View recovery?
2. **Live View Recovery (`0060` in `still-0059-0060.patch`)**:
   - Inspect `z502-c103-qemu/qemu/still-0059-0060.patch` + `z502-c103-qemu/qemu/z502-dx-sensor.patch` (`053928d`) against `z63-qemu/patches/0060`.
   - Did our `053928d` change to `primary_d980_finite_input_owned()` or `event_timing_expire()` interact with `0060`'s post-still Live View restart (`150C` bounded reset / `1508` group 0 re-enable / `D980` idle return)?
3. **Top 3 Concrete Fixes / Checks**:
   - Rank the top 3 most likely causes of post-shot `Err` on Z50II (shutter curtain/MCU timeout vs silent mode vs `0060` reset-to-LV handoff), with exact verification steps.

## Deliverable
- `docs/evidence/M4-7b-post-shot-err-recovery-audit.md` (≤ 60 lines, exact `file:line` table + ranked top 3 fixes).
