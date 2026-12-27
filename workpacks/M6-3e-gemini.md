# Workpack M6-3e (Gemini #3) — Workpack & Evidence Coverage Auditor (`tools/workpack_status.py`)

- **Scope**: Pure Python standard-library engineering tool + self-contained unit tests in `f:/qwen3.8/nikonea/z502-c103-qemu`.
- **Constraints**:
  - Do NOT run `git` or `wsl` commands; do NOT touch `qemu/`, `project/roadmap.json`, `dashboard/index.html`, or any existing file.
  - Create ONLY TWO new files:
    1. `f:/qwen3.8/nikonea/z502-c103-qemu/tools/workpack_status.py`
    2. `f:/qwen3.8/nikonea/z502-c103-qemu/tests/test_workpack_status.py`
  - Zero binary fixtures committed to Git.

## Functional Requirements
1. **Repository Workpack & Evidence Scanner (`--repo <path>`)**:
   - Scan `workpacks/*.md`, `docs/evidence/*.md`, and `project/roadmap.json`.
   - Extract task IDs (e.g., `M4-5q`, `M6-3b`) from filenames, match each workpack to its corresponding evidence file(s) and deliverable receipt(s), and group counts by milestone (`M0`..`M6`).
   - Report: total workpacks, matched vs unmatched workpacks, total evidence docs, line counts, roadmap completion breakdown (Core M0–M5 vs All M0–M6), and a privacy check scanning `docs/evidence/*.md` for absolute Windows/WSL user paths (`C:\Users\`, `/home/`).
   - CLI: `python tools/workpack_status.py [--repo .] [--json-out <out.json>] [--md-out <out.md>] [--strict-privacy]` (exits `1` under `--strict-privacy` if privacy leaks are found).
2. **Unit Tests (`tests/test_workpack_status.py`)**:
   - ≥ 8 self-contained `unittest` cases covering: synthetic repo scan, workpack-to-evidence matching, unmatched workpack detection, milestone grouping, roadmap progress calculation, privacy leak detection & `--strict-privacy` exit code `1` vs `0`, missing directory error handling, and JSON/Markdown output generation.
   - Verify in sandbox with `python3 -m unittest discover -s tests -p test_workpack_status.py -v`.
