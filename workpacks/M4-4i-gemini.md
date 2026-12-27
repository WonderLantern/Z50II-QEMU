# Workpack M4-4i (Gemini #1 — Mainline) — Audit of LV 4-Lane Frame Completion, Metering & DSP Bus Windows (`z63-qemu` / `zf-qemu` vs `z502-c103-qemu`)

- **Base**: `main` (latest commit)
- **Hard Scope Rule**: Create ONLY 1 new file: `docs/evidence/M4-4i-lv-metering-dsp-parity.md` (≤ 65 lines). Pure source-code reading across `F:\qwen3.8\nikonea\z63-qemu`, `F:\qwen3.8\nikonea\zf-qemu`, and `F:\qwen3.8\nikonea\z502-c103-qemu` (NO 80 MB binary reading, NO WSL/git commands). Do NOT modify any existing files.

## Mainline Goal (`M4-4b` §1)
`M4-4b` highlighted that on Z6III/Zf, **HUD exposure readouts (shutter speed / aperture / ISO) stay blank / photometry reads black if any of the 4 Live View frame job lanes (`engine150c-bit2-model`, `+0x210 bit 31`, `FRECT_LV`, `MIPU_LV` bit 3, `z63-vd-statistics`) or DSP bus windows fail to complete** (`z63-qemu/patches/0024-...:7-68`; `0042-docs-plan.md:501-505`).
Audit whether `nikon-z502-c103` has any geometry (`5600×3728` DX vs `6048×4032` FX), DRAM window, `FRECT_LV` / `MIPU_LV` / `statistics` / `0x150c` / `DSP` parity gap compared to `zf-qemu` and `z63-qemu`:
1. **LV 4-lane completion & `z63-vd-statistics`**: inspect `nikon-z63-z9lab.c` (`z63_vd_statistics`, `statistics_model`, `engine150c_bit2_model`, `FRECT_LV`, `MIPU_LV`) and `qemu/z502-dx-sensor.patch` to check if any hardcoded `6048×4032` stride/size or Z63-only check prevents C1.03 statistics/photometry from completing.
2. **DSP bus windows & NoC/IOMMU mappings**: inspect `nikon-z63.c` / `nikon-z63-noc.h` / `qemu/z502*.patch` to check if Z50II inherits full DRAM DSP bus windows or misses any window needed for photometry / LV completion.
3. **Actionable Verdict**: clearly state whether LV 4-lane metering & DSP windows are 100% clean on Z50II or list exact `file:line` deltas if any exist.

## Deliverable
- Write `docs/evidence/M4-4i-lv-metering-dsp-parity.md` (≤ 65 lines, crisp table + exact `file:line` citations + verdict). No firmware bytes or private host paths.
