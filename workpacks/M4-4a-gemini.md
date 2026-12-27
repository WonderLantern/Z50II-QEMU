# Workpack M4-4a (Gemini #1) — Unified M4 End-to-End Still-Capture Acceptance Pipeline & Full Test Suite

- **Base**: `main` (latest commit)
- **Target Branch / Worktree** (if local shell available): `../z502-c103-m4-4a` (`m4/e2e-verify-pipeline`). If local shell is blocked by policy, write ONLY the 2 new files directly into `F:\qwen3.8\nikonea\z502-c103-qemu\` (zero edits to existing files) and report sandbox unittest + `--dry-run` output.
- **Hard Scope Rule**: Create ONLY these 2 new files:
  1. `tools/m4_e2e_verify.py`
  2. `tests/test_m4_e2e_verify.py`
  Do NOT modify any existing files (`qemu/`, `project/roadmap.json`, `dashboard/index.html`, or other tools/tests).

## Goal
Build the unified, one-command **M4 DoD acceptance pipeline** that chains all existing M4 components (`tools/m4_capture_runner.py`, `tools/sd_export.py`, `tools/audit_media_c103.py`, `tools/nef_decode_bridge.py`) so that the moment `bit 92` clears, a single command verifies **3 consecutive JPG + 3 consecutive ordinary HE NEF (`5600×3728`, 14-bit)**, post-shot Live View recovery, SD export, container audit, and independent pixel decoding, and emits a ready-to-archive Markdown + JSON acceptance report.

## Required Design (`tools/m4_e2e_verify.py`)
1. **Staged Pipeline Architecture**:
   - Stage 1 (`preflight`): verify QMP socket reachability / SD image path (or `--dry-run` synthetic environment) and probe available independent decoders via `tools/nef_decode_bridge.py`.
   - Stage 2 (`capture_jpg3` & `capture_nef3` or `combo3x3`): orchestrate 3×JPG and 3×HE NEF capture sequences (or single `combo3x3` mode via `--mode {split,combo}`), verifying pre-shot HUD, shutter `half -> half+full -> ""` (`finally` safe), and post-shot Live View recovery (reject black screen & known Err hashes `84adbe84e6da`, `1a5a1a84d29c`).
   - Stage 3 (`sd_export`): export all `DCIM/` JPG/NEF files from the raw/qcow2 FAT32 SD image via `tools/sd_export.py`, computing SHA-256 manifest and checking zero duplicate frames.
   - Stage 4 (`container_and_pixel_audit`): run `tools/audit_media_c103.py` (`--min-jpg 3 --min-nef 3`) AND `tools/nef_decode_bridge.py` (`--dir`, optional `--decoder-cmd`, optional `--require-pixel-decode`) to verify `5600×3728` 14-bit geometry, non-black/non-flat pixels, and sequence contiguity.
   - Stage 5 (`report`): emit structured JSON (`--json-out`) + concise evidence-grade Markdown (`--md-out`, formatted for direct inclusion in `docs/evidence/`) with per-stage timing, file table (name/type/size/SHA-256/container/pixel status), and overall `M4_DOD_PASS` verdict.
2. **CLI Arguments**:
   - `--mode {combo,split}` (default `combo`), `--qmp-socket`, `--sd-image`, `--out-dir` (default `.local/runs/m4-e2e/`), `--decoder-cmd`, `--require-pixel-decode`, `--dry-run`, `--json-out`, `--md-out`.
   - Exit `0` iff all enabled stages pass; exit `1` otherwise.

## Required Comprehensive Tests (`tests/test_m4_e2e_verify.py`)
Pure `unittest` in `tempfile.TemporaryDirectory()`, zero committed binaries, at least **10 distinct test cases**:
1. `--dry-run --mode combo` full pipeline PASS with JSON + Markdown report verification.
2. `--dry-run --mode split` (separate 3×JPG + 3×HE NEF stages) full pipeline PASS.
3. `--dry-run` with mock `--decoder-cmd` + `--require-pixel-decode` PASS (`pixel_decode_status == "passed"`).
4. Negative: missing 1 JPG (2 JPG + 3 NEF) fails `container_and_pixel_audit` (exit `1`).
5. Negative: missing 1 NEF (3 JPG + 2 NEF) fails `container_and_pixel_audit` (exit `1`).
6. Negative: duplicate SHA-256 across 2 captured frames fails deduplication gate (exit `1`).
7. Negative: post-shot HUD hitting Err hash (`84adbe84e6da...`) fails `liveview_recovered` (exit `1`).
8. Negative: post-shot black frame fails `liveview_recovered` (exit `1`).
9. Negative: mock pixel decoder returning an all-black image fails pixel audit (exit `1`).
10. Negative: `--require-pixel-decode` with no decoder available fails cleanly (exit `1`).
11. Negative: missing `--qmp-socket`/`--sd-image` without `--dry-run` exits non-zero cleanly.
