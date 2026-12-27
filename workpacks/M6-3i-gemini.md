# Workpack M6-3i (Gemini #2) — Privacy-Safe Acceptance Bundle & Release Report Generator + Full Test Suite

- **Base**: `main` (latest commit)
- **Target Branch / Worktree** (if local shell available): `../z502-c103-m6-3i` (`m6/release-bundle-tool`). If local shell is blocked by policy, write ONLY the 2 new files directly into `F:\qwen3.8\nikonea\z502-c103-qemu\` (zero edits to existing files) and report sandbox unittest output.
- **Hard Scope Rule**: Create ONLY these 2 new files:
  1. `tools/release_bundle.py`
  2. `tests/test_release_bundle.py`
  Do NOT modify any existing files (`qemu/`, `project/roadmap.json`, `dashboard/index.html`, or other tools/tests).

## Goal
Provide a one-command **privacy-safe acceptance & release bundle generator** that aggregates milestone progress (`project/roadmap.json`), patch-stack integrity (`qemu/*.patch` + `qemu/hw/arm/nikon-z502-*.h` SHA-256), and optional acceptance JSON reports (`smoke`, `m4_e2e`, `m5_v11_full`, `m5_hud_audit`) into a self-contained HTML + Markdown + JSON summary (and optional `.zip` under `.local/releases/`), while strictly blocking/redacting any firmware binaries or private local host paths.

## Required Design (`tools/release_bundle.py`)
1. **Inputs**:
   - `--repo-root <dir>` (default auto-detected repo root)
   - `--roadmap <path>` (default `project/roadmap.json`)
   - `--report <kind>=<json_path>` (repeatable, e.g. `smoke=...`, `m4=...`, `m5=...`, `hud=...`)
   - `--out-dir <dir>` (default `.local/releases/bundle/`)
   - `--zip` (optional flag to also emit `<out-dir>/z502-c103-acceptance-bundle.zip`)
   - `--strict-privacy` (default on: reject any attempt to bundle forbidden binary extensions `.bi/.bin/.rom/.raw/.img/.qcow2/.zplugin`, and redact Windows/WSL user absolute paths like `C:\Users\...`, `F:\...`, `/mnt/f/...` to repo-relative placeholders).
2. **Generated Artifacts**:
   - `summary.json`: milestone completion math (core M0–M5 vs all M0–M6), patch-stack SHA-256 inventory, ingested report verdicts, privacy-scan audit status.
   - `summary.md`: concise Markdown release/acceptance table with progress percentages, patch checksums, and report pass/fail badges.
   - `index.html`: clean, zero-dependency, offline-viewable HTML dashboard summarizing milestones, patch stack, and acceptance reports.
   - Optional `.zip` containing only the sanitized `summary.json`, `summary.md`, `index.html`, and redacted copies of ingested JSON reports.
3. **CLI Exit Codes**:
   - Exit `0` when bundle builds cleanly and passes privacy checks; exit `1` on invalid inputs, missing required roadmap, or strict privacy violation (e.g. forbidden binary file passed as `--report`).

## Required Comprehensive Tests (`tests/test_release_bundle.py`)
Pure `unittest` in `tempfile.TemporaryDirectory()`, zero committed binaries, at least **10 distinct test cases**:
1. End-to-end bundle generation against the real `project/roadmap.json` + `qemu/` patch stack (outputs `summary.json`, `summary.md`, `index.html`, valid HTML/JSON, exit `0`).
2. `--zip` flag produces valid zip containing expected sanitized files and zero forbidden extensions.
3. Ingesting multiple `--report` JSONs (`smoke`, `m4`, `m5`, `hud`) accurately reflects pass/fail verdicts in JSON, Markdown, and HTML.
4. Privacy redaction strips `C:\Users\secret\...`, `F:\qwen3.8\...`, and `/mnt/f/...` paths from ingested report JSONs before writing/zipping.
5. Strict privacy rejects forbidden binary files (`.bi`, `.bin`, `.zplugin`, `.raw`) passed via `--report` with exit `1`.
6. Milestone progress calculation matches `roadmap.json` (core vs optional split, 0/N and N/N edge cases).
7. Patch-stack SHA-256 inventory accurately hashes `.patch` and `nikon-z502-*.h` files and detects content changes.
8. Missing/corrupt `--roadmap` exits `1` cleanly.
9. Malformed `--report` syntax (missing `=`) or invalid JSON exits `1` cleanly.
10. Idempotent rerun into the same `--out-dir` overwrites cleanly and exits `0`.
