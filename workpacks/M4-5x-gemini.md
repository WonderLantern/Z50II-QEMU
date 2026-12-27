# Workpack M4-5x (Gemini #1) — Cross-Repo Precedent Audit: How Z6III / Zf / Z8 Unblocked `AESV` Metering & Exposure Readiness

- **Scope**: Pure cross-repo source/patch/doc audit ONLY (read `f:/qwen3.8/nikonea/z63-qemu`, `f:/qwen3.8/nikonea/zf-qemu`, `f:/qwen3.8/nikonea/z8-qemu`).
- **Constraints**:
  - Do NOT read `.local/inputs/*.bi` (80 MB firmware binaries).
  - Do NOT run `git` or `wsl` commands; do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.
  - Write ONLY ONE new file: `f:/qwen3.8/nikonea/z502-c103-qemu/docs/evidence/M4-5x-aesv-metering-precedents.md` (≤ 60 lines).

## Audit Questions (Cite Exact `file:line` for Every Claim)
In Z50II (`M4-5q`/`M4-5r`), `AESV` (`0x0A035D2EA0`) only fires `bit 0` (1×) and `bit 3` (54×), never `bit 2`/`bit 5` (`0x041E0001`), leaving HUD exposure blank and `bit 92 = 1`.
1. **Z6III Patch History (`z63-qemu/patches/`)**:
   - Search commit messages & code comments across `z63-qemu/patches/0001..0061` for `AESV`, `AE`, `metering`, `exposure`, `0x1a`, `0x1b`, `0x041E`, `0x0411`, `FrontEnd`, `shutter speed`, `F--`, and `still` admission.
   - Trace the exact milestone sequence in Z6III: WHICH hardware model/patch turned HUD exposure from blank to live numbers (`1.6"` / `ISO-A 100` / `F1`), and WHICH patch cleared the capture admission bit before the first still shot?
2. **Zf & Z8 Comparison (`zf-qemu/`, `z8-qemu/`)**:
   - Check whether Zf or Z8 documents/code mention any `AESV` / metering / exposure-ready prerequisite (e.g., MCU command, lens reply field, DSP 1 reply buffer, `150C`/`150D` register, or `SNOR_USER` item) that Z50II might be missing!

## Deliverable
- `docs/evidence/M4-5x-aesv-metering-precedents.md` (≤ 60 lines, chronological precedent table with exact `file:line` + top 3 Z50II checklist items).
