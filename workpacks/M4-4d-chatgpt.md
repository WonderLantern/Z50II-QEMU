# Workpack M4-4d (ChatGPT #2) — Cold-Boot I2C (Banks 0–3, `0x3e`/`0x48`) & SIO 8 (`0x82`) Transaction Audit

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-4d`
- **Branch**: `m4/i2c-and-sio8-coldboot-audit`
- **Framing**: Pure open-source GPL-2.0 QEMU 10.2.4 read-only TCG/MMIO diagnostics.
- **Zero Rebuild Required**: Reuse `../z502-c103-m3-4l/.local/build` (QEMU 10.2.4) and a fresh copy of the M3-4l native-formatted 4 GiB SD card (`NIKON Z50_2`). Do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Motivation (`M4-2q` + `M4-2p`)
- `M4-2q` noted two still-unverified peripheral differences vs `zf-qemu`:
  1. `I2C bank0@0x3e` (`zf_display3e`) and `bank3@0x48` (`zf_temperature`) are gated OFF on `nikon-z502-c103` (`z502-touch-eye.patch:53-59`), and `M4-2p` could not tell whether C1.03 ever probed them because native I2C had no per-transaction trace.
  2. `SIO 8` (`sio-sink=9:8:7`) returns `0` for sensor read command `0x82`, and `M4-2p` saw `SIO 8` & `SIO 9` truncated after 64 words.

## Read-Only Live Trace Goals (Single 7 s Cold Boot to M-Mode HUD)
Using a lightweight read-only TCG memory-access plugin (or QEMU `-d` trace if supported) on `M3-4l` QEMU (`lens=on,G0=0,C12=1,mcu-mode-adc=1531,sio-sink=9:8:7`):
1. **I2C Banks 0–3 (`0x0e005000`, `0x0e005100`, `0x0e005200`, `0x0e005300` — verify exact I2C bank MMIO bases in `nikon-z63.c`)**: record every unique `(bank, 7-bit target addr)` written by EG during cold boot → HUD, plus transaction count and whether `0x3e` or `0x48` is EVER addressed!
2. **SIO 8 & SIO 9 (`0x0e700800`, `0x0e700900`)**: capture total TX word count and first/distinct command words sent to SIO 8 and SIO 9 during cold boot → HUD (especially any `0x82xx` sensor register reads on SIO 8).

## Deliverables
- `docs/evidence/M4-4d-i2c-sio8-audit.md` (≤ 45 lines, exact I2C `(bank, addr, count)` table + SIO 8/9 command summary; raw logs stay under `.local/m4-4d/`).
- Run `python tools/check_project.py` → PASS, then commit on `m4/i2c-and-sio8-coldboot-audit`.
