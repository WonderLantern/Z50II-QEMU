# Workpack M5-2b (Gemini #1) — C15/C30 Pre-Capture QMP Runner & Self-Contained Unit Tests

- **Base**: `main` (latest commit)
- **Target Branch / Worktree** (if local shell available): `../z502-c103-m5-2b` (`m5/precapture-runner`). If local shell is blocked by policy, write ONLY the 2 new files directly into `F:\qwen3.8\nikonea\z502-c103-qemu\` (zero edits to existing files) and report sandbox unittest output.
- **Hard Scope Rule**: Create ONLY these 2 new files:
  1. `tools/m5_precapture_runner.py`
  2. `tests/test_m5_precapture_runner.py`
  Do NOT modify any existing files (`qemu/`, `project/roadmap.json`, `dashboard/index.html`, or other tools/tests).

## Goal
Once M4 first capture unblocks, M5 needs a one-command QMP orchestrator to execute the C15/C30 RAW-only pre-capture ladder and edge cases against both stock and V1.1 combo-plugin Z50II QEMU instances, then export from the virtual SD image and audit with `tools/m5_plugin_audit.py`.

## Required Design (`tools/m5_precapture_runner.py`)
1. **Reuse existing modules**:
   - `z502_webui/qmp_client.py` for QMP `query-status`, `screendump`, and `qom-set /machine mcu-keys` (`half`, `half+full`, `""`).
   - `tools/sd_export.py` for exporting `DCIM/` from raw/qcow2 FAT32 SD images.
   - `tools/m5_plugin_audit.py` for scenario-specific RAW-only (`0` JPG), NEF count, `5600×3728` 14-bit container, sequence contiguity, and SHA-256 deduplication auditing.
2. **CLI Arguments**:
   - `--scenario {1+1,3+1,15+3,cancel,early-full,wrap}` (required)
   - `--qmp-socket <path>` (required unless `--dry-run`)
   - `--sd-image <path>` (required unless `--dry-run`)
   - `--out-dir <dir>` (default `.local/runs/m5-precapture/`)
   - `--half-hold-s <float>` (scenario defaults: `1+1`: 0.4, `3+1`: 0.8, `15+3`: 1.5, `cancel`: 0.8, `early-full`: 0.1, `wrap`: 3.0)
   - `--full-hold-s <float>` (default 0.35; `0.0` for `cancel`)
   - `--post-wait-s <float>` (default 2.0)
   - `--dry-run` (runs full orchestration against a mock QMP + synthesized FAT32 SD image with scenario-appropriate 5600×3728 14-bit NEF frames and 0 JPGs, zero external binaries)
   - `--json-out <path>` and `--md-out <path>` (structured JSON + concise Markdown summary)
3. **Orchestration Flow**:
   - `pre_hud`: verify non-black, non-Err HUD frame before shutter.
   - `shutter_sequence`: `half` (hold `half_hold_s`) → if `scenario != "cancel"`: `half+full` (hold `full_hold_s`) → always release `""` inside `finally` → wait `post_wait_s` → verify `post_hud` is not black/Err.
   - `sd_export` → `plugin_audit` (invoking `tools/m5_plugin_audit.py` logic for `--scenario`).
   - Exit `0` iff `pre_hud_ok && shutter_ok && post_hud_ok && export_ok && audit_ok`; else exit `1`.

## Required Tests (`tests/test_m5_precapture_runner.py`)
- Pure `unittest` in `tempfile.TemporaryDirectory()`, zero committed binaries:
  1. `--dry-run` PASS for all 6 scenarios (`1+1`, `3+1`, `15+3`, `cancel`, `early-full`, `wrap`), checking JSON + Markdown output fields.
  2. Negative: `cancel` fails (exit 1) if any NEF/JPG is leaked to SD.
  3. Negative: `15+3` fails (exit 1) if a standalone JPG is present or NEF count < 18.
  4. Negative: `post_hud` hitting known Err hash (`84adbe84e6da...`) or black screen fails (exit 1) and still guarantees shutter release `""` was sent.
  5. Negative: missing `--qmp-socket` / `--sd-image` without `--dry-run` exits non-zero cleanly.
