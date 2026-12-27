# Workpack M4-5l (Gemini #1 — Mainline) — Cross-Repo Audit of Z6III/Zf HUD Exposure Display & Normal `0x150c020c` Bit-5 Lifecycle

- **Base**: `main` (latest commit)
- **Hard Scope Rule**: Create ONLY 1 new file: `docs/evidence/M4-5l-hud-exposure-and-stats.md` (≤ 65 lines). Pure source/patch/doc reading across `F:\qwen3.8\nikonea\z63-qemu` and `F:\qwen3.8\nikonea\zf-qemu` (NO 80 MB binary reading, NO WSL/git commands). Do NOT modify any existing files.

## Mainline Goal
In `M4-5e`, Z50II C1.03 enabled `0x150c020c` bit 5 (`Statistics`), ACKed 4 frames, then explicitly masked bit 5 OFF right before a `150C` bounded reset and NEVER re-enabled it during Live View — while `RAW 1514` kept running continuously and M-mode HUD showed colorbars + `M` + `[322]` but **blank shutter speed / aperture / ISO**.
Check `z63-qemu/patches/*.patch`, `zf-qemu/docs/*.md`, `zf-qemu/qemu/hw/arm/nikon-z63-z9lab.c`, and `zf-qemu/tests/` (citing exact `file:line`):
1. **On Z6III and Zf during Live View HUD, does `Statistics` (`0x150c0210` bit 5) keep running continuously (dozens/hundreds of ACKs), OR does it only run for a few frames and then mask off?** Cite any exact test assertions, patch commit messages, or QOM counts from `z63-qemu` / `zf-qemu`!
2. **In `z63-qemu` / `zf-qemu` screenshots & tests, what makes M-mode HUD display shutter speed (e.g. `1/125`) and aperture (`F1.0`) vs staying blank?** Check `patches/0024`, `0038`, `0039`, `0042`, `0054`, `0057`, and `zf-qemu` tests/docs for any mention of blank shutter speed / aperture or `r051` / `PRE` / `H+` / `SNOR_USER` settings!
3. **Is `0x150c020c` bit 5 = 0 normal on Zf (`zf_mio_only_init` sets `z63-vd-statistics=off`), or is Z50II missing a specific trigger to re-enable `0x150c020c` bit 5 after `150C` reset?**

## Deliverable
- Write `docs/evidence/M4-5l-hud-exposure-and-stats.md` (≤ 65 lines, crisp evidence table + exact `file:line` citations + verdict). No firmware bytes or private host paths.
