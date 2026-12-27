# Workpack M4-2r (Gemini #2 — Mainline) — Static State-Machine Map of `[0x0A03CE2F10]` (`bit 0..4` & `0x40F39050` Cold-Boot Caller)

- **Base**: `main` (latest commit)
- **Hard Scope Rule**: Create ONLY 1 new file: `docs/evidence/M4-2r-bitmap-statemachine.md` (≤ 65 lines). Do NOT modify any existing files (`qemu/`, `tools/`, `tests/`, `project/roadmap.json`, `dashboard/index.html`).
- **Input Firmware**: `F:\qwen3.8\nikonea\z502-c103-qemu\.local\inputs\eg2295_0103d0.bi` (base VA `0x40160000`, so `file_offset = VA - 0x40160000`). Use a fast narrow-window Python script in sandbox (< 5s, never disassemble all 80 MB).

## Mainline Goal (Parallel Static Assist to DeepSeek `M4-2n`)
- While DeepSeek `M4-2n` traces `0x40F4052C` (`bit 5 = 0x20`), map the **rest of the `[0x0A03CE2F10]` boot/init state machine** around `0x40F55CAC` so we understand what the entire bitmap represents and why cold boot only fired `0x40F39050` (`w0=0x10000`, twice) and stopped!
- Disassemble ONLY narrow windows (~1–2 KB each) around:
  1. **`0x40F39050`** (the caller of the ONLY 2 cold-boot hits to `0x40F55CAC` in `M4-2k`, passing `w0=0x10000` / `bit 16`): what function is `0x40F39050` in, what triggers it twice (280 ms apart), and what state does it wait for next?
  2. **Sibling low-bit callers (`bit 0..4`)** from `M4-2l`: `0x40F3CC10` (`bit 0`), `0x40F40C8C` (`bit 0`), `0x40F40CA8` (`bit 1`), `0x40F40CCC` (`bit 2`), `0x40F55764` (`bit 3`), `0x40F55830` (`bit 4`). For each, identify its enclosing function, any `mod=`/`a=` log code or string nearby, and what event/message sets that bit!
  3. **Initial value writer `0x40F398D4`** (`[0x0A03CE2F10] = 0x000BFE00`): check the ~512 B around `0x40F398D4` to see what service/module owns `0x0A03CE29D0..0x0A03CE2F80` (check any nearby string/source filename pointers!).

## Deliverable
- Write `docs/evidence/M4-2r-bitmap-statemachine.md` (≤ 65 lines, crisp table mapping `bit 0..4, 16`, owning module/service name, and what the `[0x0A03CE2F10]` state machine waits for during boot). No raw firmware dumps or private host paths.
