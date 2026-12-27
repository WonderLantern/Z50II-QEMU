# Workpack M4-2d (ChatGPT #2) — Reference Repo Parity Audit for First Still Capture (`zf-qemu` / `z63-qemu` vs `z502-c103-qemu`)

- **Base**: `main` (latest commit after `M3-4l` merge & M3 closeout)
- **Worktree**: `../z502-c103-m4-2d`
- **Branch**: `m4/ref-still-parity-audit`
- **Framing**: Pure open-source GPL-2.0 QEMU 10.2.4 source-code comparison & parity audit.
- **Zero Rebuild Required**: Read-only comparison against reference repos on disk (`F:\qwen3.8\nikonea\zf-qemu` and `F:\qwen3.8\nikonea\z63-qemu` if present, plus `qemu/*.patch` in this repo). Do NOT modify `qemu/`, `tools/`, `tests/`, `project/roadmap.json`, or `dashboard/index.html`.

## Why This Matters
- `nikon-z502-c103` now passes M0, M1, M2, and M3 (100%): real MCU, DX 5600×3728 Live View, 4×DISP, native 4 GiB FAT32 SD formatting, and 223 valid Z-mount lens frames on `SIO 3`.
- Yet pressing `half → full` in M mode still produces 0 capture-sync edges and 0 D980 single-shot requests because EG `bit 92` (`0x0A03CF1134`) stays `1`.
- Both `zf-qemu` and `z63-qemu` ALREADY achieve full still capture (JPG + HE NEF). We need a systematic hardware-model parity checklist to spot any missing QEMU-side precondition that Z6III/Zf satisfy for still capture that `nikon-z502-c103` currently misses.

## Audit Checklist (Compare `zf-qemu` / `z63-qemu` Still-Capture Path vs `nikon-z502-c103`)
Check every item in code and cite exact file + line numbers:
1. **Lens profile & replies**: In `nikon-z63.c` / `nikon-z63-lens.h`, `nikon-zf` enables `s->lens.zf_profile = { true, 50, 100 }` (whereas `nikon-z502-c103` currently does NOT). What replies differ between Z63 static table vs `zf_profile`, and could lens status/AF/aperture replies gate still-capture admission?
2. **D980 / Sensor-IF / `still-0059-0060.patch`**: Compare how `still-0059-0060.patch` gates `nikon-z63`, `nikon-zf`, and `nikon-z502-c103` (e.g., `START` path, frame-done IRQ, `Sensor-IF` registers, `vblank`/liveview cadence, shutter/capture-sync handshake).
3. **MCU / GPIO / Mode / Release-mode / AF-MF / Card-WP / Battery / Shutter preconditions**: List every CLI flag, default GPIO pin, I2C device, or board property that `zf-qemu` / `z63-qemu` still-capture tests/docs require for the first shutter release to fire (including whether `AF` vs `MF`, lens focus-acquired reply, `battery-standin`, or specific `mcu-pins` are required).
4. **Actionable Top-3 Hypotheses**: Rank the top 3 concrete QEMU-side deltas (if any) between `nikon-zf` still-capture and `nikon-z502-c103` that can be tested in < 5 minutes without guesswork.

## Deliverables
- `docs/evidence/M4-2d-ref-still-parity.md` (≤ 55 lines, structured comparison table + exact file:line citations + ranked hypotheses).
- Run `python tools/check_project.py` → PASS, then commit on `m4/ref-still-parity-audit`.
