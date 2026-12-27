# Workpack M5-3c (ChatGPT #2) — Generic Binary Patch-Map Applier & Verifier (`tools/apply_patch_map.py`)

> **Project**: Open-source Python binary diff/patch utility (`GPL-2.0-or-later`) for `z502-c103-qemu` — **Zero `qemu/` C changes**
> **Workspace**: `f:\qwen3.8\nikonea\z502-c103-qemu` (create an isolated git worktree on branch `m5/patch-map-applier`, e.g. `../z502-c103-m5-3c`, based on latest `main`)

## 1. Objective (Pure Open-Source Python Utility — Zero Conflict with Other Branches)

Build a clean, deterministic, read-only-source binary patch-map applier (`tools/apply_patch_map.py`) that creates an isolated modified copy of an input binary image from a JSON patch-map specification (offset + expected original bytes + replacement bytes), verifying pre-image bytes and post-image SHA-256 without ever mutating the original base file.

## 2. Requirements

1. **`tools/apply_patch_map.py`**:
   - Accepts a JSON patch-map file supporting clean hunk records:
     `{"base_sha256": "...", "base_size": N, "hunks": [{"name": "...", "offset": "0x...", "expect_hex": "...", "write_hex": "..."}], "expected_out_sha256": "..."}`
     (accepts integer or hex-string offsets; `base_sha256` and `expected_out_sha256` optional when omitted).
   - CLI:
     - `--base <path>` (read-only input file)
     - `--patch-map <json_path>`
     - `--output <path>` (refuses to overwrite `--base` in-place; writes atomically via temp file)
     - `--verify-only` (validates every hunk's `expect_hex` and bounds against `--base` without writing output)
     - `--json-out <path>` (structured summary: `base_sha256`, `output_sha256`, `hunk_count`, `bytes_changed`, `status`)
   - Safety checks:
     - Refuses overlapping hunks, out-of-bounds offsets, mismatched `base_size` / `base_sha256`, or any `expect_hex` mismatch (never partially writes corrupted output).
     - Integrates cleanly with `tools/eg_patch_check.py` (optional `--check-eg-config <config/firmware-c103.json>` flag to verify size/diff metadata).
2. **Host Unit Tests (`tests/test_apply_patch_map.py`)**:
   - Runs cleanly under `python tools/check_project.py` on Windows using `tempfile.TemporaryDirectory()` (zero binary fixtures committed):
     - Positive apply + SHA-256 verification + original base file untouched.
     - `--verify-only` mode passes without creating output.
     - Rejects `expect_hex` mismatch, out-of-bounds offset, overlapping hunks, and `--output == --base` in-place overwrite.
     - Validates JSON report output.
3. **Strict Boundaries**:
   - Do **NOT** modify `qemu/`, `tools/build.py`, `tools/run_smoke_suite.py`, `project/roadmap.json`, or `dashboard/index.html`.
   - Do **NOT** commit `.local/` files or any binary images.

## 4. Verification Commands

```powershell
python -m unittest discover -s tests -p test_apply_patch_map.py -v
python tools/check_project.py
```

Commit on branch `m5/patch-map-applier` and report commit hash, file list, and real test outputs.
