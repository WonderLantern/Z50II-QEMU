# Workpack M4-3j (Gemini #1 — Mainline) — Complete `z63_z9lab_default_props` vs `zf_mio_only_init` Compatibility Matrix

- **Base**: `main` (latest commit)
- **Hard Scope Rule**: Create ONLY 1 new file: `docs/evidence/M4-3j-z9lab-props-matrix.md` (≤ 65 lines). Pure source-code reading across `F:\qwen3.8\nikonea\zf-qemu` and `F:\qwen3.8\nikonea\z502-c103-qemu` (NO 80 MB binary reading, NO WSL/git commands). Do NOT modify any existing files.

## Mainline Goal
`M4-3f` showed `nikon-z502-c103` inherits `z63_z9lab_default_props` (`nikon-z63-z9lab.h:148-243`) rather than `zf_mio_only_init` (`:651-708`). Produce a clean, authoritative compatibility matrix of every `z9lab` property so we can safely add only the exact non-conflicting properties needed for Z50II still capture without breaking Z63/Zf or tripping unknown-MMIO halts.

## Source Audit Tasks (Cite Exact `file:line`)
1. **Diff every property** between `z63_z9lab_default_props` (`nikon-z63-z9lab.h:148-243`) and `zf_mio_only_init` (`nikon-z63-z9lab.h:651-708`): classify each delta as (a) safe to append to `z9-capture-props`, (b) mutually exclusive with `z9-capture=on` (cite the exact `exit(1)` / conflict check), or (c) gated by `object_dynamic_cast(..., "nikon-zf")`.
2. **Exact ready-to-paste `z9-capture-props` test string**: verify in `nikon-z63-z9lab.h:620-635` how `z9-capture-props` is parsed (delimiter, whitespace handling, max length) and confirm whether `event1508-programmed-clock-model=on`, `primary-d980-live-single-model=on`, `raw-pipeline-input-pair-model=on`, and `statistics-model=on` are all accepted by `z9lab`'s QOM property parser when `z9-capture=on`.
3. **Check `still-0059-0060.patch` interaction**: verify whether `primary-d980-live-single-model=on` + `z63-still-capture=on` work together cleanly or have any subtle conflict in `qemu/still-0059-0060.patch` and `qemu/z502-dx-sensor.patch`.

## Deliverable
- Write `docs/evidence/M4-3j-z9lab-props-matrix.md` (≤ 65 lines, crisp property diff table + parser rules + conflict check). No firmware bytes or private host paths.
