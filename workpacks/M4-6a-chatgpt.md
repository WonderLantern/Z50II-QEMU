# Workpack M4-6a (ChatGPT #1) — Live TCG Trace of `0x40FFE550` → `0x4100C9E8` **After Confirmed M-Mode DX HUD (`[0x0A03F548B0]==2`)**

- **Base**: `main` (latest commit)
- **Worktree**: `../z502-c103-m4-6a`
- **Branch**: `m4/trace-4100c9e8-in-hud`
- **Framing**: Pure open-source GPL-2.0 QEMU 10.2.4 TCG instrumentation experiment (read-only on QEMU source).
- **Zero Rebuild Required**: Reuse `../z502-c103-m4-5w/.local/build` (latest QEMU 10.2.4 `c32dd0124739`) and a fresh copy of the M3-4l formatted 4 GiB SD (`NIKON Z50_2`). Compile only a local read-only TCG plugin under `.local/m4-6a/`. Do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Motivation
- `M4-5v` stopped before entering M-mode DX HUD (`1024×682` screen, `[0x0A03F548B0]=0`, 0 SD reads), so all 7 PCs read 0.
- `M4-5u` proved the exact branch tree from `0x40FFE550` (`0x0411000A`) → `0x40FFE594` (list lookup `0x0A03F56D18`) → `0x40FFE5B0` (`0x4100C9E8`) → `0x4100CA24` (bit 5) / `0x4100CABC` (bit 2) / `0x4100CC34` (fallback).

## Single Controlled Live Run (< 5 min)
Boot Z50II using the exact `M4-5m`/`M4-5r` launch recipe that reaches M-mode DX HUD (`720×480` color bars, SD reads `> 0`, `[0x0A03F548B0] == 2`): real MCU (`-smp 4,maxcpus=5`), `lens=on,G0=0,C12=1,mcu-mode-adc=1531,battery-standin=on,sio-sink=9:8:7,z9-capture=on`, DX 5600×3728 RGGB14 bars, fresh SD copy. Run for **8.0 s** (or until HUD is confirmed via `720×480` screendump + HMP `[0x0A03F548B0] == 2`; fail explicitly if `[0x0A03F548B0] != 2`).
1. **TCG PC trace** (log exact hit counts + first 5 hits with virtual ns, CPU, `x0`, `x1`, `x2`, `LR`):
   - `0x40FFE550` (`cmp w0, 0x0411000A`)
   - `0x40FFE594` (`cbz x0` after `0x40C7A9B8(0x0A03F56D18, x19, 0)` — log `x0`!)
   - `0x40FFE5B0` (`bl 0x4100C9E8`)
   - `0x4100C9E8` (entry — log `x0`)
   - `0x4100CA24` (bit 5 arm entry)
   - `0x4100CABC` (bit 2 arm entry)
   - `0x4100CC34` (`S[0x14]==0 && S[0x15]==0` fallback arm)
   - `0x4100CA88` (`bl 0x40D75C0C`, bit 5 setter)
   - `0x4100CBA0` (`bl 0x40D75B44`, bit 2 setter)
2. **At `stop`**: HMP `xp /1wx 0x0A03F548B0` (confirm `== 2`), `xp /1wx 0x0A03CF1134` (`bit 92`), `xp /1wx 0x0A035D2F20`, and `xp /2gx 0x0A03F56E38` (slot 7 `0x0A03F56E00[7]`). If `0x4100C9E8` hit ≥ 1, read `S = [x19+0xa58]` bytes `S[0x14..0x17]` via HMP!

## Deliverables
- `docs/evidence/M4-6a-4100c9e8-in-hud-live.md` (≤ 45 lines, crisp table of all 9 PCs + HMP state; raw logs & plugin stay in `.local/m4-6a/`).
- Run `python tools/check_project.py` → PASS, then commit on `m4/trace-4100c9e8-in-hud`.
