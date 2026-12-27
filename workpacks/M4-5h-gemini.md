# Workpack M4-5h (Gemini #1 — Mainline) — Audit of `engine150c_stop_irq_update()` GIC INTID & Historical `0x20` Statistics Stall in `z63-qemu` / `zf-qemu`

- **Base**: `main` (latest commit)
- **Hard Scope Rule**: Create ONLY 1 new file: `docs/evidence/M4-5h-150c-irq-and-history.md` (≤ 65 lines). Pure source/patch reading across `F:\qwen3.8\nikonea\zf-qemu` and `F:\qwen3.8\nikonea\z63-qemu` (NO 80 MB binary reading, NO WSL/git commands). Do NOT modify any existing files.

## Mainline Goal (`M4-5b` + `M4-5d`)
`M4-5b` + `M4-5d` proved `Statistics` freezes at frame 5 with **`statistics_pending = 0x20`** (`5 frames / 5 completions / 3 acks`, `descriptor_rejects = 0`).
Audit `zf-qemu/qemu/hw/arm/nikon-z63-z9lab.c`, `nikon-z63.c`, and `z63-qemu/patches/*.patch` (citing exact `file:line`):
1. **Exact GIC INTID wired to `engine150c_irq`** (`engine150c_stop_irq_update()`): trace from `qemu_set_irq(s->engine150c_irq, ...)` up to `nikon-z63.c` GIC SPI number and ARM GIC INTID (`SPI + 32`), and list ALL bits in `0x150c020c` / `0x150c0210` that share `engine150c_irq`.
2. **Every path that masks, clears, or drops `0x20` in `nikon-z63-z9lab.c`**: check whether `0x150c020c` is written directly, edge vs level-triggered IRQ interaction, or if another `0x150c0210` bit (like bit 31 `z63-150c-path2-end`) can interfere with `0x20` delivery or W1C!
3. **Historical `z63-qemu` / `zf-qemu` patches for `statistics` / `0x150c0210` / `0x20`**: check `z63-qemu/patches/` for any bug/race/deadlock ever fixed on `statistics_pending = 0x20`, `statistics_owed`, or `z63-vd-statistics`!

## Deliverable
- Write `docs/evidence/M4-5h-150c-irq-and-history.md` (≤ 65 lines, crisp table + exact `file:line` citations + root-cause hypotheses). No firmware bytes or private host paths.
