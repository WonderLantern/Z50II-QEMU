# Workpack M4-7c (Gemini #3) — Add Native Nikon MPF Multi-Picture JPEG Support to `tools/audit_media_c103.py`

- **Scope**: Pure Python standard-library (+ optional Pillow) update to existing media auditor + unit tests in `f:/qwen3.8/nikonea/z502-c103-qemu`.
- **Constraints**:
  - Do NOT run `git` or `wsl` commands; do NOT touch `qemu/`, `project/roadmap.json`, `dashboard/index.html`, or any file other than the two target files below.
  - Modify ONLY TWO files:
    1. `f:/qwen3.8/nikonea/z502-c103-qemu/tools/audit_media_c103.py`
    2. `f:/qwen3.8/nikonea/z502-c103-qemu/tests/test_audit_media.py`
  - Zero binary fixtures committed to Git (all synthetic MPF/single JPEG test fixtures generated dynamically inside `tempfile.TemporaryDirectory()`).

## Motivation (From `M4-unblock-bit92.md`)
Real Z50II C1.03 native JPEG (`DSC_7826.JPG`, 518,032 B) is a **valid Nikon MPF (Multi-Picture Format, APP2 `MPF\0`) JPEG** containing:
- Member 0 (primary image): `5568×3712` (offset 0, length 333,995 B),
- Zero padding between segments,
- Member 1 (preview 1): `640×424` (offset 334,336, length 75,077 B),
- Member 2 (preview 2): `1620×1080` (offset 409,600, length 108,432 B, ending at EOF).
Currently `tools/audit_media_c103.py` fails whole-file audit because trailing bytes exist after Member 0's `EOI` (`0xFFD9`) and expects `5600×3728` instead of accepting Nikon Z50II's native effective JPEG output `5568×3712` (while RAW remains `5600×3728`).

## Requirements
1. **MPF APP2 Parser & Multi-Image Validation (`tools/audit_media_c103.py`)**:
   - Keep full backward compatibility with all existing 11 unit tests in `tests/test_audit_media.py`!
   - When a JPEG has trailing bytes after Member 0 `EOI`:
     - Parse APP2 `MPF\0` (TIFF IFD MP Index `0xB002` entries: offset relative to MPF TIFF header start, size).
     - Validate that every MPF member slice is in-bounds, non-overlapping, starts with `SOI` (`0xFFD8`), ends with `EOI` (`0xFFD9`), passes JPEG structure/baseline check (and pixel decode when Pillow is present), and any inter-member gap consists ONLY of zero padding (`0x00`), with the final member reaching EOF (or zero-padded to EOF).
     - If trailing bytes are NOT valid MPF (e.g., random garbage/corrupt trailing data), **MUST still fail**!
   - Record `mpf_member_count` and per-member `{index, offset, size, width, height}` in the JSON report.
   - Support `--expected-jpg-geometry` (optional, defaulting to accepting `5568x3712` or `5600x3728` for Z50II DX JPEG unless explicitly overridden by `--expected-geometry` / `--expected-jpg-geometry`, while keeping NEF geometry strict at `5600x3728`).
2. **Unit Tests (`tests/test_audit_media.py`)**:
   - Keep all existing tests passing and add ≥ 4 new tests covering: valid 3-member Nikon MPF JPEG (`5568×3712` + 2 previews with zero padding) PASS, corrupt/non-MPF trailing garbage after EOI FAIL, out-of-bounds/non-zero-gap MPF FAIL, and `--expected-jpg-geometry` override.
   - Verify in sandbox with `python3 -m unittest discover -s tests -p test_audit_media.py -v`.
