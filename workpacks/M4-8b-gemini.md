# Workpack M4-8b (Gemini) — Audit `z502-c103-m4-final` Patch & `tmp_l5thklp` Log: Why `HE=0` and `0x902c41200` Unmapped

- **Scope**: Pure read-only source & log audit ONLY (read `f:/qwen3.8/nikonea/z502-c103-m4-final/qemu/z502-he-still.patch`, `f:/qwen3.8/nikonea/z502-c103-m4-final/qemu/z502-dx-sensor.patch`, `f:/qwen3.8/nikonea/z502-c103-m4-final/.local/runs/m4-final/tmp_l5thklp/cam/qemu.log`, `f:/qwen3.8/nikonea/zf-qemu/qemu/hw/arm/nikon-z63.c`, and `f:/qwen3.8/nikonea/ycx81-z8-qemu/qemu/nikon-z8-lab.c`).
- **Constraints**:
  - Do NOT read `.local/inputs/*.bi`; do NOT run `git` or `wsl` commands; do NOT modify any existing file.
  - Write ONLY ONE new file: `f:/qwen3.8/nikonea/z502-c103-qemu/docs/evidence/M4-8b-m4-final-failure-audit.md` (≤ 65 lines).

## Audit Questions (Cite Exact `file:line` & Log Line Numbers)
1. **Why did `0x902c41200..0x902c595fc` trigger `Z63_UNMAPPED`?**
   - Check the DRAM memory map in `zf-qemu/qemu/hw/arm/nikon-z63.c` (and `z502-c103-qemu/qemu/`) vs `ycx81-z8-qemu`: what are the exact mapped DRAM ranges (`0x800000000..`, `0xa00000000..`, size)? Why is `0x902c41200` unmapped (e.g., is Z50II 2 GiB/4 GiB DRAM mapped at `0x800000000..0x900000000` or is `0x902c41200` an alias/overflow)?
2. **Why did `paired.log` show `D980=1, HE=0` in `tmp_l5thklp`?**
   - Inspect `tmp_l5thklp/cam/qemu.log` around lines `33400..39950` for all `Z9_152C_*`, `Z9_151_*`, `Z9_D980_*`, and `ZF_JPEG_*` events.
   - Check every single condition in `z502-c103-m4-final/qemu/z502-he-still.patch`'s `engine152c_he_ready()` and `engine151_capture_pixels()` against the actual register values logged in `tmp_l5thklp/cam/qemu.log` — pinpoint the EXACT condition that returned `false` (preventing `wl_he_encode14` from running)!
3. **Exact Minimal Fix Spec**:
   - Provide the exact lines to fix in `z502-c103-m4-final/qemu/z502-he-still.patch` (and/or `nikon-z502-c103.c` / `z502.patch`) so both `0x902c41200` and `HE=0` are resolved in ONE incremental Ninja rebuild!

## Deliverable
- `docs/evidence/M4-8b-m4-final-failure-audit.md` (≤ 65 lines, exact log + source evidence & minimal diff spec).
