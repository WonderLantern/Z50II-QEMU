# M5-2d · C1.03 Stock C30 Continuous HSFC Ping-Pong & M5-2 Closure

- Branch: `main` (built clean from `qemu/z502-he-still.patch`, cache `5cfbb2a6d74060d0`).
- Zero `guest_writes`, zero forged image/JPEG/HE bytes, zero debug markers, zero private absolute paths.

## 1. C15 vs C30 TENC (`0x152c`) Hardware Contract

- Static disassembly of C1.03 EG (`0x40e650b0..0x40e65134`, `0x40e57acc..0x40e57b48`, `0x40e60e28..0x40e60ea4`, `0x40e53290`, `0x40c31254..0x40c312f0`) shows both C15 and C30 enable `0x152c0018 = 0x79f` (including bits `0`, `1`, `4`):
  - **C15 (`[x8+68] == 0`)**: single-frame stop/restart; `0x40e65134` drops `START=0` (`0x152c0008=0`) after every frame and re-arms bank 0 on the next frame.
  - **C30 (`[x8+68] != 0`)**: continuous stream; `0x40e65104` skips `START=0` until burst teardown (`[x8+72] != 0`). Instead, `0x152c001c` bit `4` (`0x10`) triggers `0x40e57af0` (`0x0a03c91a8c = 1`), causing `0x40e60e44 -> 0x40e534d4 -> 0x40c31254/0x40c31264` to toggle `0x152c0108` (`bank 0/1`) and write the next output buffer into `0x152c0120..0x13c` or `0x152c0140..0x15c` while `START` stays `1`.
- Minimal hardware fix in `qemu/z502-he-still.patch`:
  1. Emit `engine152c_stream_pending = 0x11` (bit `0` input consumed | bit `4` bank-switch request) after each DX internal TENC frame in `hw/arm/nikon-z9-d980.h`.
  2. Rearm `engine152c_stream_outputs[0]` / `engine152c_stream_requested` in `engine152c_config_write` when `START == 1` and the guest finishes writing the 4-slot block of the active `0x152c0108` bank (`0x13c` or `0x15c`), with `START=0` drain emitting `pending |= 6` cleanly.

## 2. Verification Summary (`M5-2` Done)

| Check | Result | Key Metrics |
| --- | --- | --- |
| Clean WSL build (`tools/build.py --subprojects ... --jobs $(nproc)`) | PASS | QEMU `10.2.4`, `1997/1997` targets, `-Werror` clean, cache `5cfbb2a6d74060d0` |
| `tests/m5_stock_c15_live.py --mode C30` | PASS (`3m13s`) | `45` JPEGs (`DSC_7826..DSC_7870`, `518,032` B, `5568×3712`, `MPF=3`, `45/45` Pillow decode & unique SHA-256), `152c=79`, `JPEG=333`, `SD writes=46,420`, `150c=0x3f5f`, `DX HUD=True`, `PRE=True`, `0 UNMODELLED/Z63_STOP/Z63_POWER/NACK` |
| `tests/m5_stock_c15_live.py --mode C15` | PASS (`1m20s`) | `23` JPEGs (`DSC_7826..DSC_7848`, `518,032` B, `5568×3712`, `MPF=3`, `23/23` unique SHA-256), `152c=84`, `JPEG=179`, `SD writes=23,881`, `150c=0x3f5f`, `DX HUD=True`, `PRE=True`, `0 UNMODELLED/Z63_STOP/Z63_POWER/NACK` |
| `tests/m4_he_still.py` | PASS (`1m03s`) | `3` paired JPG+HE NEF (`DSC_7826..DSC_7828`), `0 UNMODELLED/Z63_STOP/Z63_POWER/NACK` |
| `tools/audit_m4_final_patches.py --repo . --strict` | PASS (`7/7`) | All strict patch hygiene gates green |
