# M5-3d: V1.1 C15/C30 RAW-Only Pre-Capture Live Runner

- **Branch**: `m5/v11-live-runner` (base `main` `4630e0a`) · **Scope**: `tests/` and `docs/evidence/` only (`qemu/`, `tools/`, `project/roadmap.json`, `dashboard/index.html` untouched).
- **Zero-cheat invariant**: `guest_writes` is never used; C15 (`HSFC_MODE=6`) / C30 (`HSFC_MODE=3`) and PRE are driven strictly through native STM32F4 MCU co-simulation (`mcu-mode-adc=1531,battery-standin=on,sio-sink=9:8:7`) and native menu navigation (`Silent ON -> f1 Release Mode -> i-menu C15/C30 + PRE`), cross-checked read-only at `0x0a03ce7a48`.

## 1. Deliverables

- `tests/m5_v11_precapture_live.py`: WSL QEMU live runner loading external patched EG (`--eg-patch`, default `.local/inputs/eg_v11.bi`) with per-scenario isolated 4 GiB FAT32 SD and NAND copies.
- `tests/test_m5_v11_precapture_live.py`: offline unit tests covering all 6 scenarios (`1+1`, `3+1`, `15+3`, `cancel`, `early-full`, `wrap`), `C15`/`C30` parameter matrix, SD/NAND copy isolation, `virtual_ns` timeline schema, and `--dry-run`/`--plan-only` CLI flow.

## 2. Scenario Matrix & Offline Audit Wiring

| Scenario | Key Sequence | Expected NEF / JPG | Isolation & Audit |
| --- | --- | --- | --- |
| `1+1` | `half -> half+full -> ""` | `== 2` / `0` | Dedicated `card.img` + `nand.img` copy |
| `3+1` | `half -> half+full -> ""` | `== 4` / `0` | Dedicated `card.img` + `nand.img` copy |
| `15+3` | `half -> half+full -> ""` | `== 18` / `0` | Dedicated `card.img` + `nand.img` copy |
| `cancel` | `half -> ""` | `== 0` / `0` | Dedicated `card.img` + `nand.img` copy |
| `early-full` | `half -> half+full -> ""` | `>= 1` / `0` | Dedicated `card.img` + `nand.img` copy |
| `wrap` | `half -> half+full -> ""` | `>= 2` / `0` | Dedicated `card.img` + `nand.img` copy |

- **Virtual Timeline JSON**: writes `half_press_ns`, `pre_ready_ns`, `full_press_ns` (`null` for `cancel`), `release_ns`, and `finish_ns` alongside `m4-5y-v2` `full_triggers` and `frames`, directly consumable by `tools/m5_precapture_timing_audit.py`.
- **Offline Media Audit**: after clean QEMU shutdown, exports DCIM offline via `sd_export.export()` and invokes `tools/m5_plugin_audit.py` forwarding `--nef-decoder-exe` and `--require-nef-pixels` to enforce RAW-only (`0` standalone JPG) and 14-bit NEF pixel decode.
- **Cross-Reference**: aligns with [M5-2a Regression Spec](M5-2a-v11-regression-spec.md).

## 3. Verification Commands

```powershell
# Windows dry-run / plan-only matrix self-check (no WSL QEMU needed):
python tests/m5_v11_precapture_live.py --mode C15 --scenario all --dry-run --require-nef-pixels
python -m unittest discover -s tests -p test_m5_v11_precapture_live.py -v
$env:PYTHONUTF8 = '1'; python tools/check_project.py
python tools/audit_release_readiness.py --repo . --strict

# WSL live run (with local patched EG, clean 4 GiB FAT32 SD seed, and NAND seed):
python3 tests/m5_v11_precapture_live.py --mode C15 --scenario all --eg-patch .local/inputs/eg_v11.bi --sd-seed <clean-card.img> --nand-seed .local/m0-6/nand_prov.img --nef-decoder-exe <he-decoder> --require-nef-pixels
```
