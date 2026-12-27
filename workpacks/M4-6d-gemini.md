# Workpack M4-6d (Gemini #1) — Cross-Repo Audit: Z50II Compiled `DSP 1` (`+0x050/+0x054`) / `NoC group 3-5` / `150C 0x4f04f` Parity

- **Scope**: Pure cross-repo source/patch audit ONLY (read `f:/qwen3.8/nikonea/z502-c103-qemu/qemu/`, `f:/qwen3.8/nikonea/zf-qemu/qemu/`, `f:/qwen3.8/nikonea/z63-qemu/patches/0022*`, `0024*`, `0028*`, and `f:/qwen3.8/nikonea/ycx81-z8-qemu/qemu/`).
- **Constraints**:
  - Do NOT read `.local/inputs/*.bi` (80 MB firmware binaries).
  - Do NOT run `git` or `wsl` commands; do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.
  - Write ONLY ONE new file: `f:/qwen3.8/nikonea/z502-c103-qemu/docs/evidence/M4-6d-dsp1-noc-150c-parity.md` (≤ 60 lines).

## Audit Questions (Cite Exact `file:line` for Every Claim)
1. **DSP 1 (`XM6_CV`, `0x1d800000` / `0x1d802000`) & NoC Group 3/4/5**:
   - Compare the exact code compiled into `nikon-z502-c103` (via `zf-qemu` base + `z502-c103-qemu/qemu/*.patch`) against Z6III patches `0022` and `0028`.
   - Verify whether `+0x050`/`+0x054` run/stop bits, `0x1a`/`0x1b` mailbox replies, and NoC group 3/4/5 `k * 128 MiB` targets are 100% present and active on `nikon-z502-c103`, or if any subtle divergence exists.
2. **`150C` `0x4f04f` Reset Transaction**:
   - Compare `zf-qemu/qemu/hw/arm/nikon-z63-z9lab.c` + `z502-c103-qemu/qemu/still-0059-0060.patch` against `ycx81-z8-qemu/qemu/nikon-z8-lab.c` (`150C 0x4f04f` hold/kick/reset & `statistics_pending` handling).
   - Identify any exact gap in `z502-c103-qemu` that could affect Z50II post-reset `150C`/`Statistics` or still-capture teardown.

## Deliverable
- `docs/evidence/M4-6d-dsp1-noc-150c-parity.md` (≤ 60 lines, parity table with exact `file:line` + concise verdict).
