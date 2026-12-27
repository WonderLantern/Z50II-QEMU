# Workpack M5-2c (Gemini #2) — M4/M5 DoD Regression Matrix & Gate Aggregator (`tools/m5_regression_matrix.py`)

- **Scope**: Pure Python standard-library engineering tool + self-contained unit tests in `f:/qwen3.8/nikonea/z502-c103-qemu`.
- **Constraints**:
  - Do NOT run `git` or `wsl` commands; do NOT touch `qemu/`, `project/roadmap.json`, `dashboard/index.html`, or any existing file.
  - Create ONLY TWO new files:
    1. `f:/qwen3.8/nikonea/z502-c103-qemu/tools/m5_regression_matrix.py`
    2. `f:/qwen3.8/nikonea/z502-c103-qemu/tests/test_m5_regression_matrix.py`
  - Zero binary fixtures committed to Git (all test JSON fixtures must be generated dynamically inside `tempfile.TemporaryDirectory()`).

## Functional Requirements
1. **Inputs & Schema Compatibility**:
   - Inspect existing JSON output schemas of `tools/m4_e2e_verify.py`, `tools/m5_hud_audit.py`, `tools/m5_plugin_audit.py`, `tools/m5_v11_full_verify.py`, and `tools/compare_hud_diff.py` so the aggregator reads their real JSON keys cleanly.
   - CLI: `python tools/m5_regression_matrix.py --m4-json <p> --hud-json <p> --v11-json <p> [--hud-diff-json <p>] [--json-out <out.json>] [--md-out <out.md>] [--allow-partial]`
2. **Automated DoD Gate Checks**:
   - **M4 Gate**: `jpg_count >= 3`, `nef_count >= 3`, geometry `5600x3728`, liveview recovered, independent decode pass, zero errors.
   - **M5-v18 HUD Gate**: 4 modes (`view15..view18`) pass, stock vs patched ROI diff > 0, zero Err screens.
   - **M5-C15/C30 Pre-Capture Gate**: all 6 scenarios (`1+1`, `3+1`, `15+3`, `cancel`, `early-full`, `wrap`) pass, `0` standalone JPGs, `0` duplicate SHA-256 frames, `18` NEFs on `15+3`.
   - **Privacy Leak Gate**: Recursively scan all loaded JSON payloads for private host paths (`C:\Users\`, `F:\qwen3.8\`, `/home/`, `/mnt/f/`) and flag `privacy_clean: false` if any appear.
   - Exit code `0` iff all required gates pass (or all supplied gates pass under `--allow-partial`), else `1`.
3. **Unit Tests (`tests/test_m5_regression_matrix.py`)**:
   - ≥ 8 self-contained `unittest` cases covering: full green M4+M5 matrix pass, missing/failed M4 JPG count fail, failed v18 HUD mode fail, C15/C30 JPG leak fail, private host path leak detection fail, `--allow-partial` pass/fail behavior, and JSON + Markdown table output verification.
   - Verify in sandbox with `python3 -m unittest discover -s tests -p test_m5_regression_matrix.py -v`.
