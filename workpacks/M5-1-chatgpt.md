# Workpack M5-1 (ChatGPT #1) — Enable Z50II Battery Stand-In (`D13=1` + `nikon-zf-battery-standin.h`) & `--eg-patch` Validation

> **Project**: Open-source QEMU 10.2.4 (`GPL-2.0-or-later`) machine model `nikon-z502-c103`
> **Workspace**: `f:\qwen3.8\nikonea\z502-c103-qemu` (create an isolated git worktree on branch `m5/battery-and-eg-patch`, e.g. `../z502-c103-m5-1`, based on latest `main`)

## 1. Objective (Pure Open-Source QEMU Device & Runner Engineering)

Implement the **M5-1** infrastructure cleanly on `nikon-z502-c103`:
1. **Battery Stand-In & Default Battery-Present Pin (`D13=1`)** per `.local/specs/M5-1a-battery-spec.md`:
   - Add `D13=1` to `Z502_RELEASED_PINS` in `qemu/hw/arm/nikon-z502-matrix.h` (matching Zf default battery-present pin so the guest sees a seated battery at boot).
   - Enable the existing `battery-standin` property (`nikon-zf-battery-standin.h`) for `nikon-z502-c103` via a minimal patch `qemu/z502-battery.patch` (zero behavior change on `nikon-z63`/`nikon-zf`).
   - Verify the synthetic SPI frame hook (`family=4, route=2, kind=3, len=112`) is reachable when `battery-standin=on` on `nikon-z502-c103`.
2. **External EG Image Override (`--eg-patch`) Validation Helper**:
   - Add a clean helper module `tools/eg_patch_check.py` that validates an optional external EG image override path (existence, exact C1.03 size `80,017,781` B, SHA-256 diff against stock C1.03 fingerprint in `config/firmware-c103.json`, refuses zeroed/truncated files, prints a clear `stock` vs `patched` summary without leaking private content).

## 2. Authoritative Specifications & References

- `.local/specs/M5-1a-battery-spec.md`
- `../zf-qemu/qemu/hw/arm/nikon-zf-battery-standin.h`
- `qemu/hw/arm/nikon-z502-matrix.h`
- `tools/build.py` and `config/firmware-c103.json`

## 3. Deliverables & Constraints

1. Update `qemu/hw/arm/nikon-z502-matrix.h` (`D13=1` in `Z502_RELEASED_PINS`) and add `qemu/z502-battery.patch` (appended to `tools/build.py` `PATCHES`).
2. Add `tools/eg_patch_check.py` + host unit test `tests/test_eg_patch_check.py` (runs under `python tools/check_project.py` on Windows using `tempfile` fixtures).
3. Add WSL integration test `tests/battery_z502.py`:
   - Verifies `nikon-z502-c103` accepts `battery-standin=on` (and `off`), defaults `D13=1` in released pins, and completes cold boot + HUD transition (`mcu-keys=full`) with 0 `UNMODELLED` / 0 `Z63_STOP` / 0 `bank0/3 0x38` NACK.
4. **Strict Boundaries**:
   - Do **NOT** modify `project/roadmap.json`, `dashboard/index.html`, or TENC/M4-2 files.
   - Do **NOT** commit `.local/` files or firmware binaries.

## 4. Verification Commands

```powershell
wsl.exe --exec python3 tools/build.py --source ../qemu-10.2.4 --subprojects /home/a/z63-qemu-work/subprojects --jobs 12
wsl.exe --exec python3 tests/battery_z502.py
wsl.exe --exec python3 tests/inputs_z502.py
wsl.exe --exec python3 tests/smoke_z502.py --count
python tools/check_project.py
```

Commit on branch `m5/battery-and-eg-patch` and report commit hash, file list, and real test outputs.
