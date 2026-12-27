# Workpack M3-3k (ChatGPT) — 5-Minute Live TCG Call-Trace on `0x411458f8` & `Z63_MCU_FRAME` Summary

> **Project**: Open-source QEMU 10.2.4 TCG plugin diagnostics (`GPL-2.0-or-later`) for `nikon-z502-c103` — **Zero `qemu/` C changes**
> **Workspace**: `f:\qwen3.8\nikonea\z502-c103-qemu` (create an isolated git worktree on branch `m3/trace-0x411458f8`, e.g. `../z502-c103-m3-3k`, based on latest `main`)

## 1. Objective (Fast Empirical Root-Cause Capture via Existing TCG Plugin)

Static analysis traced both the startup `0x39` state and menu-exit `0x34` timeout to an indirect function-pointer dispatcher at **`0x411458f8`** (entry `0x411458b4`). Because it is invoked via an indirect call (`blr`), a 15-second live QEMU run with our existing TCG plugin `tools/z63log-c103.c` will immediately reveal the exact caller PC (`LR`) and full `Z63_MCU_FRAME` sequence.

1. **Run a single live cold-boot capture (~20s) on `nikon-z502-c103`** using the existing QEMU 10.2.4 build and `tools/z63log-c103.c` (with `call=0x411458f8:0x40e9c9f8` or a tiny temporary `.local/` copy of `z63log-c103.c` that also dumps `*(uint32_t*)(x0)` and `*(uint32_t*)(x0+8)` plus `LR` and `x29` frame-pointer caller on entry to `0x411458f8`):
   - Sequence: cold boot (capture startup `0x39`) → QMP `mcu-keys=full` (release, enter HUD) → QMP `mcu-keys=menu` → `menu` (capture menu-exit `0x34`).
2. **Collect two exact empirical tables** into `docs/evidence/M3-3k-live-trace.md` (≤ 60 lines):
   - **Table 1 (`0x411458f8` call trace)**: every call during boot / full / menu-exit with `(time, LR caller PC, backtrace LR2 if available, x0 byte0, *(u32*)(x0+8) payload)`.
   - **Table 2 (`Z63_MCU_FRAME` summary from QEMU stderr)**: every distinct `(direction, family, route, kind, len, count)` exchanged between EG and EX during the run — specifically highlighting whether `family=9` or `family=10 (0xa)` appears and what status bytes it carries!
3. Also copy the clean table into `.local/specs/M3-3k-live-trace-spec.md`.

## 2. Reference Files

- `tools/z63log-c103.c`
- `tests/inputs_z502.py`
- `docs/evidence/M3-3h-msg-03030011-root.md`

## 3. Strict Boundaries

- Do **NOT** modify `qemu/`, `tools/build.py`, `project/roadmap.json`, or `dashboard/index.html`.
- Do **NOT** commit `.local/` files or raw logs.

## 4. Verification Commands

```powershell
python tools/check_project.py
```

Commit `docs/evidence/M3-3k-live-trace.md` on branch `m3/trace-0x411458f8` and report commit hash, Table 1 (`0x411458f8` caller PC + payload), and Table 2 (`Z63_MCU_FRAME` summary).
