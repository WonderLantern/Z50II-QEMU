# Workpack M6-3j (Gemini #1) — Declarative QMP Camera Macro Engine & Frame-Assertion Runner

- **Base**: `main` (latest commit)
- **Target Branch / Worktree** (if local shell available): `../z502-c103-m6-3j` (`m6/camera-macro-engine`). If local shell is blocked by policy, write ONLY the 2 new files directly into `F:\qwen3.8\nikonea\z502-c103-qemu\` (zero edits to existing files) and report sandbox unittest output.
- **Hard Scope Rule**: Create ONLY these 2 new files:
  1. `tools/camera_macro.py`
  2. `tests/test_camera_macro.py`
  Do NOT modify any existing files (`qemu/`, `project/roadmap.json`, `dashboard/index.html`, or other tools/tests).

## Goal
Complex camera UI flows (e.g., enter MENU → switch Focus Mode to MF → exit to HUD → verify non-Err → run half/full shutter sequence) currently require ad-hoc Python glue scripts. Build a reusable, declarative JSON macro runner over `z502_webui/qmp_client.py` with built-in frame-change waits, Err-screen guardrails, guaranteed shutter release in `finally`, and step-by-step screenshot & JSON/Markdown trace export.

## Required Design (`tools/camera_macro.py`)
1. **Declarative Macro Schema (JSON)**:
   - Supports step actions: `key` (`mcu-keys` press + hold + release), `keys_set` (raw `mcu-keys` string), `touch` (`x, y, hold_s`), `mode` (`P|S|A|M|U1|U2|U3|SCN|AUTO` via `mcu-mode-adc`), `eye` (`near|far`), `sleep` (`seconds`), `screendump` (`label`), `wait_frame_change` (`timeout_s, poll_s`), `assert_not_err` (reject black frames & known Err hashes `84adbe84e6da`, `1a5a1a84d29c`), `assert_hash_prefix` (`prefix`).
   - Built-in presets (`--preset`): `enter-hud-m`, `menu-roundtrip`, `shutter-single`, `precapture-15-3`, `disp-cycle-4`.
2. **Safety & Diagnostics**:
   - Always releases `mcu-keys=""` in `finally` if any step fails or raises.
   - Records per-step duration, frame SHA-256, and saved PPM/PNG path under `--out-dir` (default `.local/runs/macro/`).
   - Supports `--dry-run` (mock QMP client producing distinct synthetic 720×480 PPM frames) and `--validate-only` (schema validation without running).
   - Emits `--json-out` and `--md-out` step-by-step execution reports; exits `0` iff all steps pass, `1` otherwise.

## Required Comprehensive Tests (`tests/test_camera_macro.py`)
Pure `unittest` in `tempfile.TemporaryDirectory()`, zero committed binaries, at least **10 distinct test cases**:
1. All 5 built-in `--preset` macros validate cleanly (`--validate-only`) and pass under `--dry-run`.
2. Custom JSON macro exercising `mode`, `key`, `touch`, `eye`, `wait_frame_change`, `assert_not_err`, `screendump` passes with JSON + Markdown reports.
3. Negative: `assert_not_err` fails (exit `1`) on known Err hash `84adbe84e6da...` AND still sends `mcu-keys=""` cleanup.
4. Negative: `assert_not_err` fails (exit `1`) on all-black frame.
5. Negative: `wait_frame_change` times out cleanly (exit `1`) when frame stays static.
6. Negative: `assert_hash_prefix` mismatch fails (exit `1`).
7. Negative: unknown action or invalid `mode` name fails `--validate-only` (exit `1`).
8. Negative: missing `--qmp-socket` without `--dry-run` / `--validate-only` exits `1`.
9. `keys_set` followed by exception in next step still guarantees `mcu-keys=""` release in `finally`.
10. Invalid JSON macro file exits `1` cleanly.
