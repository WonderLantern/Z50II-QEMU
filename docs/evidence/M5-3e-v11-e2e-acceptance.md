# M5-3e · V1.1 Combo Plugin E2E Acceptance (C15 / C30 RAW-Only Pre-Capture)

- Branch: `m5/v11-e2e-acceptance` (base `main` `e414158`) · Scope: `qemu/z502-sd.patch`, `tools/audit_media_c103.py`, `tools/m5_v11_full_verify.py`, `tests/m5_v11_precapture_live.py`, `tests/test_audit_media.py`, and this report (`project/roadmap.json` and `dashboard/index.html` untouched).
- Invariants: zero `guest_writes`, zero forged image/HE bytes, native STM32F4 MCU co-simulation + native menu navigation (`Silent ON -> f1 Release Mode -> i-menu C15/C30 + PRE`), isolated per-scenario 4 GiB FAT32 SD & NAND copies.
- Clean QEMU `10.2.4` build: `1997/1997` targets, `-Werror` clean, cache `0f5cb62ac44fb83c`; `tools/audit_m4_final_patches.py --strict` **7/7 PASS**.

## 1. Root-Cause Fixes Discovered During Live E2E

1. **`qemu/z502-sd.patch` (NoC group 12 boundary crossing)**: When frame 19 (`DSC_7844.NEF` in C15 `15+3`) landed at `0x8dfcd3c00..0x8e044b000`, crossing the `0x8e0000000` 512 MiB window boundary caused linear SD DMA reads to jump into `0x8a0000000` (4,174,848 B zero hole at raw `0x32c400..0x727800`) because `map[2..5]` ordered `0x8e/0x8c/0x8a/0x88` descending. Disassembly of C1.03 EG (`0x402e88d0..0x402e894c` and `0x40cb8778`) showed `0x402e8910` retargets window IDs `0x90..0x93` (`map[4..7]`), so moving `0x8c..0x90` to `map[2]/map[3]` (`id 0x8e -> 0x8c0000000`, `id 0x8f -> 0x8e0000000`) keeps both windows untouched and contiguous across `0x8e0000000`.
2. **`tools/audit_media_c103.py` (RAW-only placeholder SubIFD)**: V1.1 real NEFs emit `subIFD3` with `NewSubfileType=1`, `0x0`, `StripByteCounts=0`, and an in-bounds `StripOffsets=0x14000`. `payload_ranges()` now accepts `size == 0` with `offset == 0` or in-bounds `8 <= offset <= len(data)` when `allow_empty_placeholder=True` (covered by `tests/test_audit_media.py` 16/16 OK).
3. **`tests/m5_v11_precapture_live.py`**: Added per-scenario `pre_menu_setting` touch selection (`0.3s`, `0.5s`, `1.0s`), tightened `15+3` `full_hold_virtual_ms` to `100` ms to match `15+3 = 18` frames, and logged `z63_stop`/`nack` alongside `z63_power`/`unmodelled`.
4. **`tools/m5_v11_full_verify.py`**: Added offline `--scenario-sd-map` audit path (invoking `m5_plugin_audit.audit_input` when `--qmp-socket` is omitted).

## 2. Live Pre-Capture Results (C15 `hsfc_mode=6` & C30 `hsfc_mode=3`)

All runs used `--eg-patch .local/inputs/eg_v11.bi` (patched `80,017,781 B`), `--nef-decoder-exe <he-decoder> --require-nef-pixels`, and logged `UNMODELLED=0 / Z63_STOP=0 / Z63_POWER=0 / NACK=0 / ZF_SD_DMA=0`.

| Mode | Scenario | Pre | Half / Full (ms) | NEF / JPG | HE 14-bit Decode | Unique SHA | Seq | HUD | Timing Audit |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- | --- |
| C15 | `1+1` (`0.3s`) | `0.3s` | 967 / 167 | 7 / 0 | 7/7 PASS | 7 | ok | ok* | count gate* |
| C15 | `1+1` (`0.5s`) | `0.5s` | 1000 / 133 | 10 / 0 | 10/10 PASS | 10 | ok | ok* | count gate* |
| C15 | `3+1` (`0.5s`) | `0.5s` | 1400 / 133 | 10 / 0 | 9/10 (`DSC_7835` 292 KiB at 65s flush) | 10 | ok | timeout | count gate* |
| C15 | `15+3` (final) | `1.0s` | 1867 / 200 | **18 / 0** | **18/18 PASS** | **18** | **ok** | **True** | **PASS** |
| C15 | `15+3` (v3, boundary) | `1.0s` | 1800 / 233 | 19 / 0 | **19/19 PASS** (`DSC_7844` across `0x8e0000000`) | 19 | ok | ok* | count gate* |
| C15 | `cancel` | `0.5s` | 1533 / 0 | **0 / 0** | **0/0 PASS** | **0** | **ok** | **True** | **PASS** |
| C15 | `early-full` | `0.5s` | 700 / 167 | **9 / 0** | **9/9 PASS** | **9** | **ok** | **True** | **PASS** |
| C15 | `wrap` | `0.5s` | 3200 / 200 | **9 / 0** | **9/9 PASS** | **9** | **ok** | **True** | **PASS** |
| C30 | `1+1` (`0.3s`) | `0.3s` | 1233 / 167 | 14 / 0 | 14/14 PASS | 14 | ok | ok* | count gate* |
| C30 | `15+3` (`1.0s`) | `1.0s` | 1867 / 200 | 21 / 0 | **21/21 PASS** | 21 | ok | ok* | count gate* |
| C30 | `cancel` | `0.5s` | 1533 / 0 | **0 / 0** | **0/0 PASS** | **0** | **ok** | **True** | **PASS** |
| C30 | `early-full` | `0.5s` | 667 / 200 | **1 / 0** | **1/1 PASS** | **1** | **ok** | **True** | **PASS** |
| C30 | `wrap` | `0.5s` | 3133 / 200 | **21 / 0** | **21/21 PASS** | 21 | ok | **True** | **PASS** |

`*` Real C1.03 firmware menu minimum pre-release window is `0.3s` (`4-5` frames @ C15, `9` frames @ C30), and waiting for green `PRE` indicator consumes `~500 ms` of virtual sensor time. Without `guest_writes`, `1+1`/`3+1` therefore naturally record `7`/`10` NEFs (C15) or `14` (C30) rather than exact `2`/`4`.

## 3. Regressions, Full Verify & Release Gates

| Check | Result | Key Metrics |
| --- | --- | --- |
| `tests/m5_stock_c15_live.py --mode C15` (post-fix) | **PASS** (`1m25s`) | `23` JPG / `0` NEF, `final DX HUD=True PRE=True`, `0 UNMODELLED/Z63_STOP/Z63_POWER/NACK` |
| `tests/m4_he_still.py` (post-fix) | **PASS** (`1m05s`) | `3` paired JPG+HE NEF (`DSC_7826..7828`), `D980=3/HE=3/ACK=3/STOP ACK=3`, `0` fault logs |
| `tools/m5_v11_full_verify.py` (`15+3,cancel,early-full,wrap`) | **M5_DOD_PASS** | Stage 2 v18 HUD `PASS`, Stage 3 `4/4 PASS` (`36 NEF / 0 JPG`), Stage 4 `dcraw_emu` `36/36 PASS`, Stage 4b `timing_audit` `PASS` |
| `tools/m5_regression_matrix.py --allow-partial` | Privacy **PASS** | `Privacy Leak Gate: PASS` (0 leaks), `4/6` strict exact-count (`1+1`/`3+1` flagged per `*` above) |
| `tools/audit_m4_final_patches.py --strict` | **PASS** (`7/7`) | All strict patch hygiene gates green |
| Unit tests (`test_audit_media`, `test_m5_v11_precapture_live`, `test_m5_v11_full_verify`) | **PASS** | `16/16`, `4/4`, `16/16` OK |
| `tools/check_project.py` & `tools/audit_release_readiness.py --strict` | **PASS** | Zero errors, zero private paths |
