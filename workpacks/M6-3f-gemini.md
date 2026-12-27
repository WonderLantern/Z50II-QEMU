# Workpack M6-3f (Gemini #3) — V2 Virtual-Clock Pre-Capture Timing & Buffer-Lifetime Auditor (`tools/m5_precapture_timing_audit.py`)

- **Scope**: Pure Python standard-library engineering tool + self-contained unit tests in `f:/qwen3.8/nikonea/z502-c103-qemu`.
- **Constraints**:
  - Do NOT run `git` or `wsl` commands; do NOT touch `qemu/`, `project/roadmap.json`, `dashboard/index.html`, or any existing file.
  - Create ONLY TWO new files:
    1. `f:/qwen3.8/nikonea/z502-c103-qemu/tools/m5_precapture_timing_audit.py`
    2. `f:/qwen3.8/nikonea/z502-c103-qemu/tests/test_m5_precapture_timing_audit.py`
  - Zero binary fixtures committed to Git.

## Functional Requirements (Implements `M4-5y` v2 Pre-Capture Invariants)
1. **Input Trace JSON Schema** (`--trace <trace.json>`):
   - Accepts a single-clock (QEMU `virtual_ns`) JSON trace containing:
     - `full_triggers`: list of `{route: "gpio"|"mcu_frame", request_ns: int, consumer_ns: int}`
     - `frames`: list of `{frame_id: str, role: "history"|"current", buffer_id: str, dma_complete_ns: int, enqueue_ns: int, writer_complete_ns: int | null, evicted_ns: int | null, sha256: str}`
2. **Strict Invariant Checks**:
   - Compute `pre_cutoff_ns = min(t.request_ns)` and `post_cutoff_ns = max(t.consumer_ns)` across all `full_triggers` (fail if empty or `consumer_ns < request_ns`).
   - **Temporal Bracketing**: Every `history` frame must have `dma_complete_ns < pre_cutoff_ns` and `enqueue_ns < pre_cutoff_ns`; every `current` frame must have `dma_complete_ns > post_cutoff_ns`; any frame with `pre_cutoff_ns <= dma_complete_ns <= post_cutoff_ns` is flagged `ambiguous_trigger_interval` (fail).
   - **FIFO Ordering**: History frames must be enqueued in strictly increasing `dma_complete_ns` order and before all current frames.
   - **Non-Overlapping Buffer Lifetime**: A `buffer_id` is reserved from `dma_complete_ns` until `min(writer_complete_ns, evicted_ns)` (or `inf` if neither); flag any overlapping reuse of the same `buffer_id` (fail).
   - **Distinct Frame Content**: Flag duplicate `sha256` across saved frames (fail).
   - **Scenario Count Gate** (`--scenario 1+1|3+1|15+3|cancel|early-full|wrap`, optional): verify exact `history` and `current` counts.
   - CLI: `python tools/m5_precapture_timing_audit.py --trace <trace.json> [--scenario <name>] [--json-out <out.json>] [--md-out <out.md>]` (exit `0` on PASS, `1` on any violation).
3. **Unit Tests (`tests/test_m5_precapture_timing_audit.py`)**:
   - ≥ 9 self-contained `unittest` cases covering: valid `1+1`/`3+1`/`15+3` pass, ambiguous-interval frame rejection, late history frame rejection, out-of-order FIFO rejection, overlapping buffer reuse rejection, duplicate SHA-256 rejection, `cancel` scenario (0 frames) pass vs leaked frame fail, invalid/empty triggers rejection, and JSON/Markdown report export.
   - Verify in sandbox with `python3 -m unittest discover -s tests -p test_m5_precapture_timing_audit.py -v`.
