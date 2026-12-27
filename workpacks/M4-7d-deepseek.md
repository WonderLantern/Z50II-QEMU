# Workpack M4-7d (DeepSeek) — Static Analysis: Z50II TENC (`0x152c`) `0xe0000000` Input Endpoint & Post-Shot `Err` Shutter Path

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-7d`
- **Branch**: `m4/tenc-endpoint-and-postshot-static`
- **Scope**: Pure static read-only analysis on `.local/inputs/eg2295_0103d0.bi` (base `0x40160000`). Do NOT start QEMU; do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.
- **Speed Guard (MANDATORY)**: Write ONE self-contained Python script `.local/m4-7d/batch_m4_7d.py` that finishes in **< 5 seconds** (vectorized address/BL scan + bounded Capstone windows `<= 0x600 B` each; NO full 80 MB linear disassembly).

## Target Questions (2 Exact Points)
1. **Z50II TENC (`0x152c0000` / `0x15ac0000`, `M4-2a` init `0x40c30e50` / handler `0x40c30ee0`) input-address & job-kick registers**:
   - Disassemble bounded windows around `0x40c30e50..0x40c31500` (and the callers that program `0x152c0000` / `0x15ac0000` W1/W2 registers, especially the 9 Z50II-extra offsets found in `M4-2a`: W1 `0x400/0x414/0x554/0x558`, W2 `0x58/0x84/0x100/0x11c/0x120`).
   - Identify: (a) which W1/W2 register writes the TENC input address (why QEMU saw `0xe0000000`!), (b) which register writes output DRAM address & size/width/height/bit-depth, and (c) which register bit kicks a TENC encode job and which status bits `0x40c30ee0` expects!
2. **Post-shot `camera-error` (`0x40E9C9F8`) / `0x40F1B088` callers in CaptureSequenceService**:
   - In `M3-3d`, `0x40E9C9F8` is the camera-error logger and `0x40F1B088` is the dispatcher. List the distinct error codes (`0x34`, `0x39`, `0x3a`, `0xbe`, etc.) in table `0xA02AF2420` (from `M3-3f`) and check which shutter/mechanical-curtain/MCU timeout paths can fire after a completed single JPEG shot.

## Deliverables
- `docs/evidence/M4-7d-tenc-and-postshot-static.md` (≤ 45 lines, dense register map + error table + script runtime & assertion count).
- `workpacks/M4-7d-deepseek-deliverable.md` (≤ 15 lines).
- Run `python tools/check_project.py` → PASS, then commit on `m4/tenc-endpoint-and-postshot-static`.
