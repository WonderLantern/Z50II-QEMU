# M5-2c · C1.03 Stock C15 HSFC Internal-Port Pipeline Closure

- Branch: `m5/hsfc-internal-port-pipeline` (base `4630e0a`); untouched: `project/roadmap.json`, `dashboard/index.html`.
- Inputs: stock C1.03 EG & EX, independent NAND and empty FAT32 SD seeds, synthetic DX `5600×3728` RGGB14 bars.
- Zero `guest_writes`, zero forged image/JPEG/HE bytes, zero debug markers, zero private absolute paths.

## 1. Root Causes & Minimal Hardware Modeling

1. **`1510` decoded-RAW crop admission (`p14` `JPEG=0`)**: In `p14`, `1510` (`848743c00` → `Y=8549f2c00/UV=855da8c00`, `5568×3712`, `0x220=2`, `0x21c=1`) started and `15e2` waited, but `1510` previously rejected `0x220==2`. Allowing the decoded path (`0x220==2 && 0x21c==1`) unblocked `15e2`.
2. **Per-bank JPEG state (`qemu/z502-he-still.patch`)**: Moved `requested` and `deferred_failed` into per-bank `Ex7JPEGPort` with `engine15e2_sync_active(s)`, and looped both banks in `engine15e2_deferred_input_notify(s)` when `engine15e2_alternate_bank_model` is enabled.
3. **DX capture frame pool (`nikon-expeed-capture-pool.h`)**: `capture-stream-rearm-model` and `capture-frame-pool-model` were previously enabled only on the `video_codec` property path (`nikon-z63-z9lab.h`), leaving DX with single-slot `capture_nv16`/`capture_thumbnail` ownership that dropped earlier frames during bursts. Enabling both in `z63_z9lab_new` when `s->z502_dx_sensor && s->capture_nv16_model` reuses the existing upstream 64-slot surface pool.
4. **Concurrent `1510` output ring & `15e2` pre-reset DMA disable**: Added a 16-slot `z502_151_out` ring (with per-slot `nv16_consumed`) checked by `engine15e2_jpeg_source_ready` and `capture_nv16_try` (`hw/arm/nikon-z9-capture-nv16.h`) so ping-pong `1510` outputs do not overwrite each other before `1542/1543` or `15e2` consume them. Allowed clearing DMA bit 14 on `15e2+0x400/+0x404` while keeping scale (`0x30`) or no-limit (`0x2`) bits before bank reset.
5. **DX internal D980/TENC/TDEC handshake (`qemu/z502-dx-sensor.patch`)**: Preserves the verified `150c0008=0xff00` → `150d9a00` → `152c` (TENC, INTID `0x10b`) → `1530` (TDEC, INTID `0x10c`) → `1538/1534` → `1510` chain with sensor-clock backpressure and no RAM aliasing.
6. **Test clock basis (`tests/m5_stock_c15_live.py`)**: Changed `half+full` shutter hold from host wall-clock `1.5s` (only `~0.70–0.73s` guest time under TCG, yielding `17–18` frames) to `1.5s` of guest sensor ticks (matching `half`), keeping `--min-jpg 22 --max-jpg 24` unchanged.

## 2. `direct-dx-hud` Timeout Investigation (`p15` / `p16`)

- `p15` and `p16` ran concurrently with `ninja -j16` (`build2.sh`), stalling at `150c active=e/6` (and STM32 `SYSRESETREQ` in `p16`).
- All `z502-dx-sensor.patch` changes are gated on `z502_dx_internal_active(s)` (false during cold boot). Under idle host conditions, the clean build passed `direct-dx-hud` in both C15 and M4 runs; however, intermittent cold-boot `SYSRESETREQ` / blank-preview flakes were also observed once each during earlier uncontended M4 checks (`m4_reg1`/`m4_reg2`) and remain outside this patch's scope.

## 3. Clean Build & Acceptance Verification

| Check | Result | Key Metrics |
| --- | --- | --- |
| WSL clean build (`tools/build.py --subprojects ... --jobs $(nproc)`) | PASS | QEMU `10.2.4`, cache `0ccdbce777da126f` |
| `tests/m5_stock_c15_live.py --mode C15` | PASS (`1m18s`) | `23` JPEGs (`DSC_7826..DSC_7848`, `518,032` B, `5568×3712`, `MPF=3`, `23/23` unique SHA-256), `153/151/NV16/thumb = 23/23/23/23`, `15e2 = 179`, `SD writes = 23,881`, `150c = 0x3f5f`, `DX HUD=True`, `PRE=True`, `exit=0`, `cancelled=1=0`, `UNMODELLED/Z63_STOP/Z63_POWER/Z63_UNMAPPED/RAMDMP = 0` |
| `tests/m4_he_still.py` | PASS | `3` paired JPG+HE NEF (`DSC_7826..DSC_7828`), `UNMODELLED/Z63_STOP/Z63_POWER/Z63_UNMAPPED/RAMDMP/SYSRESETREQ = 0`, `exit=0` |
| `tools/audit_m4_final_patches.py --repo . --strict` | PASS (`7/7`) | `debug_markers`, `guest_writes`, `private_paths`, `build_manifest`, `he_sig_bytes`, `sd_noc_group12`, `sensorif_pc_gate` |
| Windows `python tools/check_project.py` | PASS | `417` tests (`1` skipped) |

## 4. Scope & Limitations

- TDEC only reconstructs packets matching the current session's encoded HE payload; general HE decoding is not implemented.
- Timing, internal FIFO handshakes, and pixel approximations are functional simulation models, not hardware-verified EXPEED 7 behavior.
- This closes stock C15 JPEG burst write-back (`M5-2`); V1.1 C15 RAW-only (`M5-3`) and C30 remain separate follow-up tasks.
