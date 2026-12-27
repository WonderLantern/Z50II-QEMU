# Workpack M6-2 (ChatGPT #2) — Automated Smoke & Contract Test Suite Runner (`tools/run_smoke_suite.py`)

> **Project**: Open-source Python test orchestrator (`GPL-2.0-or-later`) for `z502-c103-qemu` — **Zero `qemu/` C changes**
> **Workspace**: `f:\qwen3.8\nikonea\z502-c103-qemu` (create an isolated git worktree on branch `m6/smoke-suite`, e.g. `../z502-c103-m6-2`, based on latest `main`)

## 1. Objective (Pure Python — Zero Conflict with `qemu/` or `tools/build.py`)

Create a single unified regression & smoke test runner `tools/run_smoke_suite.py` (modeled after `../zf-qemu/tests/run_contracts.py` and `../z63-qemu/z63-tools/smoke.sh`) that runs both host-side contracts and WSL QEMU integration suites cleanly and emits structured JSON + Markdown reports under `.local/reports/` (never in Git).

## 2. Requirements

1. **`tools/run_smoke_suite.py`**:
   - Modes:
     - `--host-only`: runs `tools/check_project.py` and all host `tests/test_*.py` suites cleanly on Windows/Linux (zero WSL dependency).
     - `--wsl-quick`: runs fast WSL QEMU checks (`smoke_z502.py --count`, `sd_z502.py`, `sensor_z502.py`, `tenc_z502.py`, `reset_z502.py`, `still_z502.py`) via `wsl.exe --exec python3 ...` (or direct `python3` when already inside WSL).
     - `--wsl-full`: adds full interactive/end-to-end checks (`inputs_z502.py`, `touch_eye_z502.py`, `battery_z502.py`, `m2_menu_regression.py`, `m3_lens_sd_lv.py`).
     - `--list`: prints all registered suites and tags without running them.
     - `--json-out <path>` and `--md-out <path>`: writes a timestamped pass/fail summary table (suite name, exit code, duration_s, status).
     - `--dry-run`: prints planned commands and writes a dry-run report without executing subprocesses.
   - Clean non-zero exit code when any executed suite fails; exit `0` when all pass.
2. **Host Unit Tests (`tests/test_smoke_suite.py`)**:
   - Runs cleanly under `python tools/check_project.py` on Windows with zero external binaries:
     - Verifies `--list` enumerates all registered host & WSL suites and confirms every referenced test file exists in `tests/`.
     - Verifies `--dry-run` emits valid JSON and Markdown reports into a `tempfile.TemporaryDirectory()`.
     - Verifies pass/fail aggregation and non-zero exit code using mocked runner commands.
3. **Strict Boundaries**:
   - Do **NOT** modify `qemu/`, `tools/build.py`, `project/roadmap.json`, or `dashboard/index.html`.
   - Do **NOT** commit `.local/` files.

## 3. Verification Commands

```powershell
python tools/run_smoke_suite.py --list
python tools/run_smoke_suite.py --host-only
python -m unittest discover -s tests -p test_smoke_suite.py -v
python tools/check_project.py
```

Commit on branch `m6/smoke-suite` and report commit hash, file list, and real test outputs.
