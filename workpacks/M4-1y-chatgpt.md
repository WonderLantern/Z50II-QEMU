# Workpack M4-1y (ChatGPT #2) — Live Dump of S Struct (`[obj+0xA58]`) & `0x0411000A` Producer Trace

- **Base**: `main` (latest commit after `M3-4j`/`M3-4k`/`M4-1w` merge)
- **Worktree**: `../z502-c103-m4-1y`
- **Branch**: `m4/s-struct-and-0411000a-live`
- **Framing**: Pure open-source GPL-2.0 QEMU 10.2.4 read-only TCG instrumentation & diagnostics.
- **Zero Rebuild Required**: Reuse existing QEMU 10.2.4 binary (e.g. from `../z502-c103-m3-4k/.local/build` or `../z502-c103-qemu/.local/build`) and native-formatted SD copy. Do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Context (`M4-1w`)
- `0x4100C9E8` is called 85 times from `0x40FFE5B0` (message `0x0411000A`), always with `S[0x14] = 0`, `S[0x15] = 0`, `S[0x17] = 0`, where `S = [obj + 0xA58]` (e.g. `obj = 0x0A1712F2C0`, `S = 0x0E27AA6808`).
- Because `S[0x14] == 0 && S[0x15] == 0`, `0x4100C9E8` always takes fallback `0x4100CC34` and never calls `0x4100CA88` (`bit5`) or `0x4100CBA0` (`bit2`), leaving `bit 92` set.

## Read-Only Live Trace Goals
1. **Dump `S[0x00..0x3F]` (64 bytes) and `obj` key fields** at `0x4100C9E8` entry across distinct `(obj, S)` pairs (first hit + HUD steady-state + during half/full shutter press). Record which bytes of `S` are non-zero and whether any byte changes on half/full press.
2. **Trace the `0x0411000A` message & `S` population**:
   - At `0x40FFE3A8` when `w0 == 0x0411000A`, record `x0..x5` and dump the first 32 bytes of any message payload pointer (`x1` / `x2`).
   - Observe whether any other message seen at `0x40FFE3A8` (e.g., `04150001..08`, `04190001/03`, `04220001`, `04390044`) carries the same `obj` or `S` pointer, and record the branch target taken inside `0x4100C9E8` + its return value (`x0`).
3. **Compare shutter-press delta**:
   - Boot to M-mode (`mcu-mode-adc=1531`) HUD, press `half` (1s) → `half+full` (0.5s) → release (2s), and report whether any new message ID appears at `0x40FFE3A8` or if any byte of `S[0x00..0x3F]` changes during shutter press.

## Deliverables
- `docs/evidence/M4-1y-s-struct-live.md` (≤ 45 lines, concrete hex dumps & tables; raw logs stay under `.local/m4-1y/`).
- Run `python tools/check_project.py` → PASS, then commit on `m4/s-struct-and-0411000a-live`.
