# Workpack M4-4b (Gemini #1 — Mainline) — Archaeology of First-Still Gate Unlock in `zf-qemu` & `z63-qemu`

- **Base**: `main` (latest commit)
- **Hard Scope Rule**: Create ONLY 1 new file: `docs/evidence/M4-4b-ref-still-unlock-history.md` (≤ 65 lines). Pure source/docs/patch reading across `F:\qwen3.8\nikonea\zf-qemu` and `F:\qwen3.8\nikonea\z63-qemu` (NO 80 MB binary reading, NO WSL/git commands needed — read `patches/*.patch`, `docs/*.md`, `README.md`, and `qemu/hw/arm/nikon-*.h` directly!). Do NOT modify any existing files.

## Mainline Goal
We just eliminated `sio-sink=9:8:7` and `z9-capture-props` (`event1508-programmed-clock-model`, `primary-d980-live-single-model`, `raw-pipeline-input-pair-model`) as the cause of Z50II's `bit 92=1` and blank M-mode shutter speed (`M4-3g`).
Both `z63-qemu` and `zf-qemu` ALREADY solved this exact class of problem when bringing up their first still capture! Search the patch files (`z63-qemu/patches/*.patch`, `zf-qemu/docs/*.md`, `zf-qemu/README.md`, `z63-qemu/README.md`, and comments inside `nikon-z63-*.h` / `nikon-zf-*.h`) to extract the **exact historical root causes & fixes** that:
1. Made the **HUD show shutter speed / aperture** instead of blank in M/P/A/S mode (e.g., which peripheral, MCU frame, lens reply, Sensor-IF, or SNOR_USER field was required!).
2. Cleared the **shutter-release prohibition bitset (`A ∩ B`, `FrontEndService`, `0x0400270A`, or equivalent)** so full-press actually fired capture-sync and D980!
3. Required any specific **SNOR_USER / capture-index / MCU / battery / shutter / temperature / lens** state on Z6III or Zf before the very first still shot worked.

## Deliverable
- Write `docs/evidence/M4-4b-ref-still-unlock-history.md` (≤ 65 lines, structured list of every relevant patch/doc finding with exact `file:line` citations + ranked top actionable leads for Z50II). No firmware bytes or private host paths.
