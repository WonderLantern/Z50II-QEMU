# Workpack M4-5o (Gemini #1) — Cross-Repo Source Audit: Z50II vs Zf/Z6III Default `z9-capture` / DSP 1 Metering / Lens `0x2870` Parity

- **Scope**: Pure cross-repo source/patch audit ONLY (read `f:/qwen3.8/nikonea/z502-c103-qemu`, `f:/qwen3.8/nikonea/zf-qemu`, `f:/qwen3.8/nikonea/z63-qemu`).
- **Constraints**:
  - Do NOT read `.local/inputs/*.bi` (80 MB firmware binaries).
  - Do NOT run `git` or `wsl` commands; do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.
  - Write ONLY ONE new file: `f:/qwen3.8/nikonea/z502-c103-qemu/docs/evidence/M4-5o-z502-vs-zf-dsp-lens-parity.md` (≤ 60 lines).

## Audit Questions (Cite Exact `file:line` for Every Claim)
1. **Default Machine & `z9-capture` / `z9-capture-props` Parity**:
   - Compare `z502-c103-qemu/qemu/hw/arm/nikon-z502-c103.c` + `z502-c103-qemu/qemu/z502*.patch` against `zf-qemu/qemu/hw/arm/nikon-z63-z9lab.h` (`zf_mio_only_init`) and `zf-qemu/zf_qemu/runtime.py` + `z63-qemu/patches/`.
   - List EVERY `z9-capture` / `statistics` / `vd` / `dsp` / `lens` / `sensor` property and default value side-by-side (Z6III vs Zf vs Z50II), highlighting any mismatch or missing default in Z50II!
2. **DSP 1 Metering (`0x1a`/`0x1b`) Path**:
   - In `zf-qemu` / `z63-qemu`, how does QEMU model DSP 1 boot and `0x1a`/`0x1b` metering replies? Is any DSP 1 property or memory-window guard gated on `is_z63` / `is_zf` (meaning `nikon-z502-c103` might be skipped)?
3. **Lens `0x2870` Aperture Byte & Profile**:
   - In `zf-qemu` / `z63-qemu`, where is the `0x2870` response assembled, what are the default aperture/focal bytes (`+0x19` etc.), and is `zf-lens-settings` or `0x2870` behavior gated on `is_zf` vs `nikon-z502-c103`?

## Deliverable
- `docs/evidence/M4-5o-z502-vs-zf-dsp-lens-parity.md` with:
  1. Side-by-side parity table (`Item | Z6III | Zf | Z50II | Exact file:line | Risk`).
  2. Concrete list of any `is_zf` / `is_z63` guards that accidentally exclude `nikon-z502-c103`.
  3. Crisp verdict (max 5 bullets).
