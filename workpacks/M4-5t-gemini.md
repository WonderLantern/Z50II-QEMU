# Workpack M4-5t (Gemini #1) — Cross-Repo Audit: `is_zf` Guards (`zf_temperature_input`, `lens_profile`, `DEV199`) & Sensor-IF `0x150801f0..0x15080218`

- **Scope**: Pure cross-repo source/patch audit ONLY (read `f:/qwen3.8/nikonea/z502-c103-qemu`, `f:/qwen3.8/nikonea/zf-qemu`, `f:/qwen3.8/nikonea/z63-qemu`).
- **Constraints**:
  - Do NOT read `.local/inputs/*.bi` (80 MB firmware binaries).
  - Do NOT run `git` or `wsl` commands; do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.
  - Write ONLY ONE new file: `f:/qwen3.8/nikonea/z502-c103-qemu/docs/evidence/M4-5t-z502-zf-guards-and-150801f0-audit.md` (≤ 60 lines).

## Audit Questions (Cite Exact `file:line` for Every Claim)
1. **Sensor-IF `0x150801f0..0x15080218` (hit in `M4-5i` during native "Reset all settings", PC `0x40c07cb4`)**:
   - Search `zf-qemu` and `z63-qemu` for `0x1f0`, `0x218`, `0x150801f0`, `0x15080200`, or `ramdump-zeros` / `sensorif` handlers. How do Zf and Z6III handle reads in `0x150801f0..0x15080218`?
2. **Temperature & ADC fixtures (`zf_temperature_input(702)` at `nikon-z63.c:5081-5087`)**:
   - Trace what `zf_temperature_input` writes to which peripheral/ADC channel, and whether Z6III / Zf firmware checks temperature during boot, Live View, or still-capture admission.
3. **Minimal Patch Spec for Accidental `is_zf` Exclusions on `nikon-z502-c103`**:
   - Review the `is_zf` sites identified in `M4-5o` (`nikon-z63.c:5181-5184` lens profile, `5081-5087` temperature, `4874-4906`/`4986-4995` Sensor-IF/DEV199) and specify which ones are safe & beneficial to widen to `is_zf || s->is_z502` vs which must stay `is_zf`-only.

## Deliverable
- `docs/evidence/M4-5t-z502-zf-guards-and-150801f0-audit.md` (≤ 60 lines, exact `file:line` table + minimal patch spec).
