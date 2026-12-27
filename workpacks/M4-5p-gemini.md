# Workpack M4-5p (Gemini #2) — Cross-Repo Source Audit: `150C` & `Statistics` DMA Payload Generation in `nikon-z63-z9lab.c`

- **Scope**: Pure cross-repo source/patch audit ONLY (read `f:/qwen3.8/nikonea/zf-qemu/qemu/hw/arm/nikon-z63-z9lab.c`, `f:/qwen3.8/nikonea/z63-qemu/patches/0024*..0038*`, and `f:/qwen3.8/nikonea/z502-c103-qemu/qemu/`).
- **Constraints**:
  - Do NOT read `.local/inputs/*.bi` (80 MB firmware binaries).
  - Do NOT run `git` or `wsl` commands; do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.
  - Write ONLY ONE new file: `f:/qwen3.8/nikonea/z502-c103-qemu/docs/evidence/M4-5p-150c-stats-dma-payload-audit.md` (≤ 60 lines).

## Audit Questions (Cite Exact `file:line` for Every Claim)
1. **What does `Z9_STATISTICS_DMA` actually write into guest DRAM?**
   - Inspect the exact `statistics` DMA write function in `nikon-z63-z9lab.c` (and Z6III patches `0024`/`0025`/`0028`).
   - Does it write real non-zero synthetic metering/AE statistics, zeros, or computed values from the Bayer frame? Which guest address registers configure the destination buffer, stride, and byte count?
2. **Why could firmware exit `150C` state3 (`0x422b0003`) after 3–4 Statistics ACKs?**
   - Check in `nikon-z63-z9lab.c` every register in `0x150c0000..0x150c0fff` (including `0x20c`, `0x210`, status/done/overflow/error bits, bounded reset trigger, and `z63_vd_statistics` vs `statistics_timer`).
   - Check whether any `150C` or `Statistics` register/DMA behavior is gated on `is_zf` / `is_z63` or on `6048x4032` FX geometry (instead of `5600x3728` DX geometry)!
3. **Actionable Hypotheses**:
   - List at most 3 concrete, source-backed reasons why Z50II receives 3–4 `0x150c0210 bit 5` ACKs and then stops re-enabling bit 5 after `150C` bounded reset.

## Deliverable
- `docs/evidence/M4-5p-150c-stats-dma-payload-audit.md` (≤ 60 lines, exact `file:line` table + concise verdict).
