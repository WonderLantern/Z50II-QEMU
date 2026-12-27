# Workpack M4-7e (Gemini) — Exact Code Blueprint for Porting `ycx81-z8-qemu` `engine152c-he-still-model` + `nikon-he-runtime.cpp` to `z502-c103-qemu` (QEMU 10.2.4)

- **Scope**: Pure cross-repo source audit ONLY (read `f:/qwen3.8/nikonea/ycx81-z8-qemu/qemu/`, `f:/qwen3.8/nikonea/zf-qemu/qemu/hw/arm/`, and `f:/qwen3.8/nikonea/z502-c103-qemu/tools/build.py`).
- **Constraints**:
  - Do NOT read `.local/inputs/*.bi`; do NOT run `git` or `wsl` commands; do NOT modify any existing file.
  - Write ONLY ONE new file: `f:/qwen3.8/nikonea/z502-c103-qemu/docs/evidence/M4-7e-he-still-port-blueprint.md` (≤ 90 lines).

## Goal
Save 50%+ context for the final QEMU patcher by extracting the EXACT build & code integration blueprint from `ycx81-z8-qemu`:
1. **`meson.build` & C++17 Build Requirements**:
   - Check `ycx81-z8-qemu/qemu/` (and root `meson.build` / `hw/arm/meson.build` in `zf-qemu` & `qemu-10.2.4`) to list EVERY `.cpp` / `.h` / `.inc` file required for `wl_he_encode14()` (does `nikon-he-runtime.cpp` need ALL files in `nikon-he-public/` or only a subset? Does QEMU 10.2.4 `meson.build` already enable `cpp` or need `add_languages('cpp')` / `link_language`?).
2. **Exact Function Signatures & Line Anchors**:
   - Verify every helper function needed from `ycx81-z8-qemu/qemu/nikon-z8-lab.c` (`engine152c_he_ready`, `engine152c_he_ack`, `engine152c_he_source_drained`, `engine152c_he_stop_control`, `engine152c_he_stop_tick`, QOM `get_engine152c_he_still_state`) against `zf-qemu/qemu/hw/arm/nikon-z63-z9lab.c`: list any struct member name differences between `nikon-z8-lab.c` and `nikon-z63-z9lab.c` so the port compiles on the first try with zero warnings!
3. **`tools/build.py` Sync Checklist**:
   - List the exact files `tools/build.py` (`sync_board()` + `PATCHES`) must copy/apply so `python tools/check_project.py` (`tests/test_build.py`) passes on the first try.

## Deliverable
- `docs/evidence/M4-7e-he-still-port-blueprint.md` (≤ 90 lines, crisp, compiler-ready blueprint).
