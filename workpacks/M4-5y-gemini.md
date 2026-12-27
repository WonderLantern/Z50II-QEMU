# Workpack M4-5y (Gemini #4) — EXPEED 7 Still-Capture & Pre-Capture Pitfalls Audit from `ycx81-z8-qemu`

- **Scope**: Pure cross-repo doc/source audit ONLY (read `f:/qwen3.8/nikonea/ycx81-z8-qemu/docs/` and relevant `ycx81-z8-qemu` source files, comparing against `f:/qwen3.8/nikonea/z502-c103-qemu/qemu/`).
- **Constraints**:
  - Do NOT read `.local/inputs/*.bi` (80 MB firmware binaries).
  - Do NOT run `git` or `wsl` commands; do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.
  - Write ONLY ONE new file: `f:/qwen3.8/nikonea/z502-c103-qemu/docs/evidence/M4-5y-ycx81-z8-capture-lessons.md` (≤ 60 lines).

## Audit Questions (Cite Exact `file:line` for Every Claim)
Read `ycx81-z8-qemu/docs/z8-primary-f04f-stop.md`, `z8-raw-precapture-chain.md`, `z8-d980-internal.md`, `z8-capture-resources.md`, `z8-precapture-audit.md`, and `z8-1543-c0-stop.md`:
1. **`150C` `0x4f04f` Bounded Reset & Statistics/Capture Handoff**:
   - How did `ycx81-z8-qemu` solve `0x4f04f` stops or `150C`/`150D`/`1508` capture-handoff stalls, and does any finding apply directly to Z50II's `150C` reset + `Statistics` behavior?
2. **EXPEED 7 Ordinary Still Capture (`D980` → `TENC`/`JPEG` → Storage) Pitfalls**:
   - What concrete hardware traps (e.g., `D980` internal descriptors, `1543` C0 stop, `SNOR_USER` capture resources, DMA stride/alignment, or frame-marker timing) did `ycx81-z8-qemu` hit once capture admission was unblocked?
3. **Pre-Capture Ring (`C15`/`C30` RAW-only) Verification Lessons**:
   - What exact traps or invariants from `z8-raw-precapture-chain.md` & `z8-precapture-audit.md` should we watch out for when we run Z50II M5 V1.1 pre-capture (`1+1`/`3+1`/`15+3`)?

## Deliverable
- `docs/evidence/M4-5y-ycx81-z8-capture-lessons.md` (≤ 60 lines, structured table with exact `file:line` + top 5 actionable checklist items for Z50II M4/M5).
