# Workpack M4-5d (Gemini #1 — Mainline) — Source Analysis of `Z9_150C` (`0` Processed) & `Statistics` (5 Frames / 3 Acks) Baseline in `zf-qemu` / `z63-qemu`

- **Base**: `main` (latest commit)
- **Hard Scope Rule**: Create ONLY 1 new file: `docs/evidence/M4-5d-150c-stats-baseline.md` (≤ 65 lines). Pure source-code reading across `F:\qwen3.8\nikonea\zf-qemu` and `F:\qwen3.8\nikonea\z63-qemu` (NO 80 MB binary reading, NO WSL/git commands). Do NOT modify any existing files.

## Mainline Goal (`M4-4h` Anomaly Check)
In `M4-4h`, Z50II cold boot to M-mode HUD showed:
- `RAW 1514` (`MIPU_LV`) continuously advancing (`43 → 95 → 148`),
- `Z9_150C`: `18 CONTROL`, `877 STOP`, `7 start`, **`0 processed job`, `0 completion event`**,
- `Statistics`: **`5 frames`, `5 completions`, `3 acks`** (frozen at 5 across all 3 samples!),
- `D980`: `12 INPUT`, `0 submit`, `0 frames`.

Read `zf-qemu/qemu/hw/arm/nikon-z63-z9lab.c` around `statistics_tick`, `engine150c`, and `z63_z9lab_lv_frame_done` to answer with exact `file:line` citations:
1. **Why would `Statistics` stop at 5 frames / 3 acks while `RAW 1514` keeps advancing?** Trace every condition in `statistics_tick()` / `statistics_complete()` / `z63_vd_statistics` that stops further statistics frames (e.g., un-acked interrupt, `statistics_rejects`, guest stopping `150d`, or `3 acks < 5 completions` deadlock!).
2. **Is `Z9_150C: 7 start / 0 processed / 0 completion` normal during Live View, or does it mean a broken LV/exposure lane?** Check exactly what increments `engine150c` `processed` and `completion` counters in `nikon-z63-z9lab.c` (are they still-only or LV-required?).
3. **Actionable Verdict**: state whether either `Statistics` (5 frames / 3 acks) or `Z9_150C` (`0 processed`) is a real stall that could leave M-mode shutter speed / AE blank!

## Deliverable
- Write `docs/evidence/M4-5d-150c-stats-baseline.md` (≤ 65 lines, crisp code-trace + verdict with exact `file:line`). No firmware bytes or private host paths.
