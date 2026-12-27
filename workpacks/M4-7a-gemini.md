# Workpack M4-7a (Gemini #1) — Cross-Repo Audit: Why TENC `engine152c` Has `1 request / 0 jobs` with `0xe0000000` Input Endpoint

- **Scope**: Pure cross-repo source/patch audit ONLY (read `f:/qwen3.8/nikonea/z502-c103-qemu/qemu/`, `f:/qwen3.8/nikonea/zf-qemu/qemu/`, `f:/qwen3.8/nikonea/z63-qemu/patches/`, `f:/qwen3.8/nikonea/ycx81-z8-qemu/qemu/`).
- **Constraints**:
  - Do NOT read `.local/inputs/*.bi` (80 MB firmware binaries).
  - Do NOT run `git` or `wsl` commands; do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.
  - Write ONLY ONE new file: `f:/qwen3.8/nikonea/z502-c103-qemu/docs/evidence/M4-7a-tenc-152c-he-nef-audit.md` (≤ 65 lines).

## Background (From `M4-unblock-bit92.md`)
On Z50II default RAW capture:
- D980 completed `36,623,872` bytes (`5600×3728` 14-bit RGGB), SD wrote 764 blocks, and `DSC_7826.NEF` (205,824 B) was created, **but**:
- `engine152c-request-state` recorded **1 request, 0 jobs**, with input endpoint **`0xe0000000`**.
- `151` instance 0 did not start, JPEG waited for input, and `DSC_7826.NEF` had `StripByteCounts = 0` and 3 zero-length JPEG previews.

## Audit Questions (Cite Exact `file:line` for Every Claim)
1. **How does `engine152c` (`TENC`) work in `zf-qemu`, `z63-qemu`, and `ycx81-z8-qemu`?**
   - Locate `engine152c-request-state` and the exact condition that converts a `152c` request into an executed `job` (producing HE/TicoRAW output bytes + IRQ `0x10b` completion).
   - Specifically: why did input endpoint `0xe0000000` result in `1 request, 0 jobs`? (Is `0xe0000000` a NoC/internal endpoint, an unmodeled Z50II register offset from `M4-2a`'s 9 extra TENC offsets `W1: 0x400/0x414/0x554/0x558`, `W2: 0x58/0x84/0x100/0x11c/0x120`, or a missing `z63_still` / `tenc` model flag?)
2. **How do `zf-qemu` / `z63-qemu` / `ycx81-z8-qemu` produce valid non-zero NEF files (`RAW` + embedded JPEG previews)?**
   - Check whether Z6III/Zf support HE NEF (`TENC`), lossless compressed NEF, or uncompressed NEF in `nikon-z63-z9lab.c` / `nikon-z63-tenc.h`, and what exact code path writes the NEF strip bytes.
3. **Concrete Minimal C Patch Spec**:
   - Provide the exact `file:line` and minimal change required in `z502-c103-qemu/qemu/` so Z50II produces valid non-zero HE NEF (and embedded previews) on SD.

## Deliverable
- `docs/evidence/M4-7a-tenc-152c-he-nef-audit.md` (≤ 65 lines, exact `file:line` table + actionable C patch spec).
