# Workpack M4-2p (ChatGPT #2) — Peripheral Reply & Unanswered Command Audit (`SIO / Lens / I2C / MCU` on `M3-4l` Boot)

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-2p`
- **Branch**: `m4/peripheral-unanswered-audit`
- **Framing**: Pure open-source GPL-2.0 QEMU 10.2.4 read-only log & protocol audit.
- **Zero Rebuild Required**: Reuse `../z502-c103-m3-4l/.local/build` (or existing boot logs under `../z502-c103-m3-4l/.local/` / `../z502-c103-m4-2i/.local/`) to run ONE clean 8 s M-mode cold boot (`lens=on,G0=0,C12=1,mcu-mode-adc=1531`, formatted SD copy) with lens/SIO/I2C/MCU diagnostics enabled. Do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Goal
While `M4-2n`/`M4-2o` trace `0x40F4052C` (`bit 5`) inside EG, cross-check from the **hardware peripheral side** whether any peripheral handshake during Z50II cold boot is silently unanswered, NACKed, returning default zeros, or missing compared to `zf-qemu`:
1. **Lens (`SIO 3`) command histogram**: list every distinct lens command opcode received during cold boot → HUD, how many times each was answered by a declared reply vs fell through to default/unmatched zero reply.
2. **All other `SIO` instances (`0..15`)**: check for any `Z63_SIO: ... has TX words and no peer` warnings (e.g., `SIO 5` or others) during cold boot with `lens=on`.
3. **All `I2C` banks / addresses**: check for any NACKs, unhandled reads, or repeated retries (beyond the already-resolved `0x38`).
4. **MCU `Z502_FRAME` / `SPI` summary**: run `tools/parse_z63log.py` on the boot log and check for any bad checksums, dropped frames, or unanswered EG→EX request families.

## Deliverables
- `docs/evidence/M4-2p-peripheral-audit.md` (≤ 45 lines, structured tables for Lens opcodes / SIO / I2C / MCU families + explicit "clean" vs "unanswered" list; raw logs stay under `.local/m4-2p/`).
- Run `python tools/check_project.py` → PASS, then commit on `m4/peripheral-unanswered-audit`.
