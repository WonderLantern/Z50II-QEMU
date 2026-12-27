# Workpack M4-2m (ChatGPT #2) — Cold-Boot `z63log-c103` Full Timeline Distill Around `#812`/`#992` (`0x40F55CAC`)

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-2m`
- **Branch**: `m4/coldboot-z63log-timeline`
- **Framing**: Pure open-source GPL-2.0 QEMU 10.2.4 read-only diagnostics using `tools/parse_z63log.py`.
- **Zero Rebuild Required**: Reuse the already-built QEMU 10.2.4 binary from `../z502-c103-m3-4l/.local/build` (or directly analyze `../z502-c103-m4-2i/.local/m4-2i/capture/eg.log` if present; otherwise run one 6 s cold boot to M-mode DX HUD with `z63log-c103.so`). Do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Goal
In `M4-2i`, `0x40F55CAC` executed twice during cold boot (`#812` and `#992`) and then stopped, leaving `bit 92 = 1` and HUD shutter speed blank (`M4-2j`). Use `z63log-c103.so` + our new `tools/parse_z63log.py` to inspect the cold-boot firmware log timeline around `#812` and `#992` (and any `FrontEndService` / `0x3A4B` / `0x3F6A` / `0x3FB3` / `0x4C17` NG logs from `M4-2h`!) to spot what failed or never arrived during boot.

## Read-Only Analysis Goals
1. Capture (or reuse) a full cold-boot `z63log-c103` log (`0 s → HUD`, `lens=on,G0=0,C12=1,mcu-mode-adc=1531`, formatted SD copy) with `call=0x40F55CAC` enabled.
2. Run `python3 tools/parse_z63log.py` on the log (`--fold-heartbeats --json-out .local/m4-2m/timeline.json --md-out .local/m4-2m/timeline.md`) to verify real-world parsing and fold repetitive heartbeats.
3. Extract and report:
   - Exact EG log lines ±15 lines around the two `0x40F55CAC` hits (`#812` and `#992`).
   - All hits of the `M4-2h` NG log codes (`0x3A4B`, `0x3F6A`, `0x3FB3`, `0x4C17`) or any error/timeout/NG lines in `mod=0x2` / `FrontEndService` during boot.
   - Any missing or failed peripheral init sequence visible between `0x40F55CAC` hit #2 and HUD steady-state.

## Deliverables
- `docs/evidence/M4-2m-coldboot-timeline.md` (≤ 45 lines, verbatim key log lines around `#812`/`#992` + `parse_z63log.py` summary counts; raw logs stay under `.local/m4-2m/`).
- Run `python tools/check_project.py` → PASS, then commit on `m4/coldboot-z63log-timeline`.
