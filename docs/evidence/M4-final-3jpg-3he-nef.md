# M4 Final Acceptance: 3 Consecutive Paired RAW (HE NEF) + JPEG Normal Captures

- **Branch**: `m4/he-nef-and-postshot-lv`
- **Target**: `nikon-z502-c103` on QEMU 10.2.4 (`-smp 4,maxcpus=5`, real STM32F4 MCU, zero `guest_writes`)
- **Capture Script**: `tests/m4_he_still.py` (59s total, exit 0)

## Root-Cause Fixes Included

1. **`qemu/z502-dx-sensor.patch`**: Enabled upstream `engine150c_bit6_model` (`0x150c0204` bit 6 live-view frame-end, gated during active still capture until current-epoch D980 DMA completes) and `video_header_stop_model` (`0x15431000` bit 5 header stop ack) for `nikon-z502-c103`, eliminating dual 1500 ms PPCM stop timeouts in `0x40e5b068` that inverted `STOP_PPCM2` vs `PRIMARY_BOUNDED_RESET` and corrupted the `cpu1` mailbox on Shot #2. Admitted `0x700f` (`0x7006 | 0x9`) alongside `0x7006` in DX post-shot primary STOP.
2. **`qemu/hw/arm/nikon-he-forward.inc` & `nikon-he-runtime.cpp` & `z502-he-still.patch`**: C++17 HE encoder with 5-level `sig_bytes` fix (`w=5600`: 89 bits -> 12 bytes) and finite MIPU `0x152c` HE still FIFO + STOP ack.
3. **`qemu/z502-sd.patch` & `z502-sensorif-dump.patch`**: NoC group 12 8-pair R/W window table (zero 32-bit wrap-around) and strict `0x40c07cb4` PC gate across 11 EXPEED 7 RAMDMP windows.

## 3 Consecutive Paired Captures (`DCIM/125NZ502/`)

| File | Bytes | SHA-256 | Geometry / Format | Independent Pixel Decode |
|---|---:|---|---|---|
| `DSC_7826.JPG` | 518,032 | `2aadb0b66359d9d264cc28c471470967e5c5502c72481f5043d79491bb9b0b46` | 5568×3712 MPF (3 members: 5568×3712, 640×424, 1620×1080) | Pillow baseline-Huffman PASS |
| `DSC_7826.NEF` | 8,299,008 | `fbb5090fd2cd7efdd7deb0a437e0057a88d568739b59af6256ea390a34d8d08c` | 5600×3728 14-bit TicoRAW HE (`7,828,480` B raw, 3 previews) | External 14-bit decoder PASS |
| `DSC_7827.JPG` | 518,032 | `fd0d49feeb5814e6ced83795209b175f8e803e018676ea8221483430691beee5` | 5568×3712 MPF (3 members) | Pillow baseline-Huffman PASS |
| `DSC_7827.NEF` | 8,299,008 | `9fe02711240856b3d9d7ba2a08ac4dd224a8bf7d4fd31fb34b41e08809e9fc40` | 5600×3728 14-bit TicoRAW HE (`7,828,480` B raw, 3 previews) | External 14-bit decoder PASS |
| `DSC_7828.JPG` | 518,032 | `6e0acd2703972c798013652ee098dfebea3ad1e5de58cf9754327d7239fae849` | 5568×3712 MPF (3 members) | Pillow baseline-Huffman PASS |
| `DSC_7828.NEF` | 8,299,008 | `6ac9e36e276b7abc5e38cd3ffe1279bbb43e848efdc95034f81894ef7fdafb98` | 5600×3728 14-bit TicoRAW HE (`7,828,480` B raw, 3 previews) | External 14-bit decoder PASS |

- **Post-shot Live View & Counters**: `D980=3`, `HE=3`, `HE ACK=3`, `HE STOP ACK=3`, `JPEG=66`, `resets=9`, 3× `addr=150c0014 value=700f requested=0 stopped=0 pending=0`, post-shot `engine150c.active=0x3f5f`, `live-1`/`live-2`/`live-3` DX colorbar & live channel ticks advancing cleanly, `UNMODELLED=0`, `Z63_STOP=0`, `Z63_POWER=0`, `0x38 NACK=0`, `0 Err`.

## Verification & Regression Matrix

| Check | Result | Details |
|---|---|---|
| `tools/build.py` (WSL QEMU 10.2.4, `-Werror`) | PASS | 1997/1997 targets, zero warnings |
| `tools/audit_m4_final_patches.py --repo . --strict` | PASS | 7/7 checks pass, 0 warnings, 0 failures (24 files) |
| `tools/audit_media_c103.py ... --require-nef-pixels` | PASS | Exit 0; 3/3 MPF JPG + 3/3 14-bit HE NEF pixel decode pass |
| `tests/smoke_z502.py --count` (WSL) | PASS | 5/5 OK (CPU0=168,505, CPU4=95,899) |
| `tests/battery_z502.py` (WSL) | PASS | `standin=off/on` HUD + SPI4 8200 mV + QTest Sensor-IF PASS |
| `tests/sensor_z502.py` (WSL) | PASS | 2/2 OK (5600×3728 14-bit RGGB + FX/truncated rejection) |
| `tests/sd_z502.py` (WSL) | PASS | 3/3 OK (4 GiB sparse SD + empty slot + reject 2nd slot) |
| `tests/m3_lens_sd_lv.py` (WSL) | PASS | 4 DISP modes, touch FAT32 format (2192 writes), cold reboot PASS |
| `tools/check_project.py` (Windows) | PASS | 325 tests OK (skipped=1) |
