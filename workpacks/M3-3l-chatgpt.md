# Workpack M3-3l (ChatGPT) — 5-Minute Capture: MCU TX Payload for `family=9, route=2, kind=1` & MCU Log Around `0xf1` vs `0x00`

> **Project**: Open-source QEMU 10.2.4 TCG plugin diagnostics (`GPL-2.0-or-later`) for `nikon-z502-c103` — **Zero `qemu/` C changes**
> **Workspace**: `f:\qwen3.8\nikonea\z502-c103-qemu` (create an isolated git worktree on branch `m3/mcu-fam9-tx-trace`, e.g. `../z502-c103-m3-3l`, based on latest `main`)

## 1. Objective (Fast Empirical Capture Using Existing `z63log-c103.c`)

`M3-3k` proved the exact cause of both Err states:
- At `1.857s`, EX→EG sends `family=9, route=2, kind=1` (1 frame) which causes `0x39`.
- At `10.459s`, EG→EX sends `family=9, route=1, kind=2` with `payload[4]=0xf1`, and EX→EG immediately replies `family=9, route=1, kind=3`.
- At `25.181s`, EG→EX sends `family=9, route=1, kind=2` with `payload[4]=0x00`, and EX→EG **never** replies `family=9, route=1, kind=3` → 3000ms timeout → `0x34`.

Run one ~30s capture (same cold boot → `full` → `menu` → `menu` sequence as `M3-3k`) with `tools/z63log-c103.c` (plus a temporary `.local/` TX hook on MCU `0x08032240` or the SPI4 bridge) to record:

1. **Exact payload bytes** (first 32 bytes hex) of the EX→EG **`family=9, route=2, kind=1`** frame at ~1.85s and the EX→EG **`family=9, route=1, kind=3`** reply at ~10.46s.
2. **MCU built-in log lines** (`mcu=0x08021448`, already supported by `tools/z63log-c103.c`!) in three tight windows:
   - Window A (`t = 1.5s .. 2.2s`): around EX→EG `family=9, route=2, kind=1` (`0x39`)
   - Window B (`t = 10.4s .. 10.8s`): around `payload[4]=0xf1` → `kind=3` reply
   - Window C (`t = 25.1s .. 28.5s`): around `payload[4]=0x00` → missing `kind=3` reply (does the MCU print a timeout, shutter/sensor error, or pin-wait message?)

## 2. Deliverables & Constraints

1. `docs/evidence/M3-3l-mcu-fam9-trace.md` (≤ 70 lines): exact hex payloads of `9/2/1` and `9/1/3`, plus the relevant MCU log lines from Windows A, B, and C.
2. `.local/specs/M3-3l-mcu-fam9-spec.md` (clean copy of the same tables).
3. **Strict Boundaries**:
   - Do **NOT** modify `qemu/`, `tools/build.py`, `project/roadmap.json`, or `dashboard/index.html`.
   - Do **NOT** commit `.local/` files.

## 3. Verification Commands

```powershell
python tools/check_project.py
```

Commit `docs/evidence/M3-3l-mcu-fam9-trace.md` on branch `m3/mcu-fam9-tx-trace` and report commit hash and the key MCU log lines from Windows A/B/C.
