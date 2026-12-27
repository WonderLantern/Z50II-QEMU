# Workpack M5-2d (Gemini #2) — Offline `SNOR_USER` Capture-Resource Structural Auditor (`tools/check_snor_capture_resources.py`)

- **Scope**: Pure Python standard-library engineering tool + self-contained unit tests in `f:/qwen3.8/nikonea/z502-c103-qemu`.
- **Constraints**:
  - Do NOT run `git` or `wsl` commands; do NOT touch `qemu/`, `project/roadmap.json`, `dashboard/index.html`, or any existing file.
  - Do NOT embed any firmware bytes, keys, or private host paths.
  - Create ONLY TWO new files:
    1. `f:/qwen3.8/nikonea/z502-c103-qemu/tools/check_snor_capture_resources.py`
    2. `f:/qwen3.8/nikonea/z502-c103-qemu/tests/test_check_snor_capture_resources.py`
  - Zero binary fixtures committed to Git (all synthetic `SNOR_USER` test images generated dynamically in `tempfile.TemporaryDirectory()`).

## Functional Requirements
1. **Generic `SNOR_USER` Record Scanner**:
   - Inspect existing SNOR helpers in `z502-c103-qemu/tools/` (or `z63-qemu` / `zf-qemu` tools) to match Nikon EXPEED 7 `SNOR_USER` record header layout (`id`, `version`/`flags`, `length`, payload span).
   - For a given `--snor <path>`, scan all valid records and report per-record: `record_id` (hex), `offset`, `length`, `nonzero_bytes`, `nonzero_ratio`, `sha256_prefix`.
   - Highlight key capture/error records (e.g., `0x4d` saved error, `0x5f` upper-unit still table, `0x63` capture/timing resources) and flag missing or all-zero required records under `--require-ids 0x5f,0x63` (exit `1` if missing or all-zero).
2. **CLI**:
   - `python tools/check_snor_capture_resources.py --snor <path> [--require-ids 0x5f,0x63] [--json-out <out.json>] [--md-out <out.md>]`
3. **Unit Tests (`tests/test_check_snor_capture_resources.py`)**:
   - ≥ 8 self-contained `unittest` cases covering: valid multi-record synthetic SNOR scan, `0x4d`/`0x5f`/`0x63` detection, all-zero payload rejection under `--require-ids`, missing required record ID failure, truncated/corrupt file rejection, `--json-out` and `--md-out` generation, and empty image handling.
   - Verify in sandbox with `python3 -m unittest discover -s tests -p test_check_snor_capture_resources.py -v`.
