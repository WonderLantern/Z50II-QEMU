# Workpack M4-3b (Gemini #2) — Independent JPG & HE NEF Pixel Decode Bridge & Unit Tests

- **Base**: `main` (latest commit)
- **Target Branch / Worktree** (if local shell available): `../z502-c103-m4-3b` (`m4/nef-decode-bridge`). If local shell is blocked by policy, write ONLY the 2 new files directly into `F:\qwen3.8\nikonea\z502-c103-qemu\` (zero edits to existing files) and report sandbox unittest output.
- **Hard Scope Rule**: Create ONLY these 2 new files:
  1. `tools/nef_decode_bridge.py`
  2. `tests/test_nef_decode_bridge.py`
  Do NOT modify any existing files (`qemu/`, `project/roadmap.json`, `dashboard/index.html`, or other tools/tests).

## Goal
M4 and M5 DoD require independent pixel-level decoding of `5600×3728` 14-bit HE NEF and `5600×3728` JPG captures exported from virtual SD cards, verifying non-degenerate pixels (no all-black/flat/corrupt output) and exact geometry. Provide a clean, cross-platform bridge tool that plugs into `tools/audit_media_c103.py` and `tools/m4_capture_runner.py`.

## Required Design (`tools/nef_decode_bridge.py`)
1. **Decoder Auto-Discovery & Plugin Interface**:
   - `--probe-decoders`: detect installed independent decoders without failing (e.g. `rawpy`, `dcraw_emu`, `darktable-cli`, `exiftool`, optional `--decoder-cmd <template>` where `{input}` and `{output}` are substituted). Print JSON availability report.
   - Single-file mode (`--file <path>`) AND batch directory mode (`--dir <export_dir>`).
2. **JPG Verification** (pure stdlib + optional Pillow):
   - Parse SOF0/SOF2 dimensions (`5600×3728`), verify JPEG SOI/EOI markers, and when Pillow is available decode RGB pixels to compute `min/max/mean`, non-black pixel ratio, and distinct-color/variance check (reject all-black or single-color flat images).
3. **HE NEF Verification**:
   - Reuse `tools/audit_media_c103.py` TIFF/IFD/SubIFD container check (`5600×3728`, 14-bit, compression tag).
   - If an independent decoder is available (`rawpy` / `dcraw_emu` / `--decoder-cmd`), decode to 16-bit PPM/TIFF or raw array, verify decoded dimensions (`5600×3728` or half-size if noted), 14-bit dynamic range (`0..16383`), non-black/non-flat variance, and optional `--require-pixel-decode` strict flag (if set and no decoder is available, exit `1`; otherwise clearly report `pixel_decode_status: "unavailable"` vs `"passed"` vs `"failed"`).
4. **Outputs**:
   - `--json-out <path>` and `--md-out <path>` summarizing per-file container status, pixel decode status, geometry, pixel stats, SHA-256, and overall pass/fail.
   - Exit `0` iff all checked files pass enabled gates; else exit `1`.

## Required Tests (`tests/test_nef_decode_bridge.py`)
- Pure `unittest` in `tempfile.TemporaryDirectory()`, zero committed binaries:
  1. `--probe-decoders` returns valid JSON schema and exit `0`.
  2. Positive batch test with synthesized `5600×3728` JPG + synthesized `5600×3728` 14-bit NEF + a tiny Python mock `--decoder-cmd` writing a non-flat `P6` PPM → `pixel_decode_status == "passed"`, JSON + Markdown reports generated, exit `0`.
  3. Negative: mock decoder outputting an all-black image is rejected (exit `1`).
  4. Negative: mock decoder outputting wrong dimensions (e.g. `6048×4032`) is rejected (exit `1`).
  5. Negative: `--require-pixel-decode` with no decoder available fails cleanly (exit `1`) with actionable message.
  6. Negative: truncated/corrupt JPG or NEF is rejected (exit `1`).
