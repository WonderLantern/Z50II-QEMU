# Workpack M5-1c (ChatGPT #1) — Z50II Full-Charge Battery Stand-In Payload & Sensor-IF Read-Only Dump Offsets (`0x1508004c/0x15080058`)

> **Project**: Open-source QEMU 10.2.4 (`GPL-2.0-or-later`) machine model `nikon-z502-c103`
> **Workspace**: `f:\qwen3.8\nikonea\z502-c103-qemu` (create an isolated git worktree on branch `m5/battery-full-and-sensorif`, e.g. `../z502-c103-m5-1c`, based on latest `main`)

## 1. Objective (Close M5-1 End-to-End)

Complete **M5-1** using the exact static findings from `.local/specs/M5-1b-battery-full-spec.md`:

1. **Z50II Full-Charge Synthetic SPI4 Battery Payload**:
   - Currently `nikon-zf-battery-standin.h` zeroes `wire[9..119]`, which Z50II C1.03 correctly interprets as an empty battery ("Recharge battery").
   - Add a Z50II-specific full-charge mode (or dedicated helper `qemu/hw/arm/nikon-z502-battery.h` wired via `qemu/z502-battery.patch`, strictly scoped to `nikon-z502-c103`; zero change to `nikon-zf` or `nikon-z63`) that populates the verified full-charge fields per `.local/specs/M5-1b-battery-full-spec.md` (preserving the exact frame checksum residual at word 127) so that `battery-standin=on` reports a healthy full battery (100% / ~8200 mV) instead of empty.
   - Note: `.local/specs/M5-1b-battery-full-spec.md` marks the `0x24` header-to-SOURCE offset mapping as `STATIC_DERIVED`; verify empirically in WSL `tests/battery_z502.py` that `battery-standin=on` no longer triggers the "Recharge battery" lock screen and reaches the normal shooting HUD (`7c384d46984d` or equivalent full-battery HUD)! If the first offset hypothesis still triggers "Recharge battery", inspect the raw captured SPI4 frame bytes (already logged by QEMU) to confirm the exact payload offset before finalizing.
2. **Sensor-IF Read-Only Dump Offsets (`0x1508004c`, `0x15080058`)**:
   - Per `.local/specs/M5-1b-battery-full-spec.md`, `0x1508004c` and `0x15080058` are 4-byte read-only RAM-dump table copies (neither polling nor config registers; returning `0` is valid).
   - Add a minimal patch `qemu/z502-sensorif-dump.patch` (or extend `z502-dx-sensor.patch` cleanly, scoped strictly to `nikon-z502-c103`) so reads at `0x1508004c` and `0x15080058` return `0` without halting, while keeping unknown offsets fail-stop.

## 2. Authoritative Specifications

- `.local/specs/M5-1a-battery-spec.md`
- `.local/specs/M5-1b-battery-full-spec.md`
- `qemu/z502-battery.patch`
- `tests/battery_z502.py`

## 3. Deliverables & Constraints

1. Update `qemu/z502-battery.patch` (plus optional `qemu/hw/arm/nikon-z502-battery.h`) and add `qemu/z502-sensorif-dump.patch` (wired into `tools/build.py` and `tests/test_build.py`).
2. Update `tests/battery_z502.py` to assert:
   - `battery-standin=off` (`D13=1`): reaches HUD, `UNMODELLED=0`, `Z63_STOP=0`, `NACK=0`.
   - `battery-standin=on`: SPI4 `family=4, route=2, kind=3, len=112` replaced (`reports >= 1`, `sum=ok`), **no "Recharge battery" lock**, reaches normal shooting HUD with `UNMODELLED=0` and `Z63_STOP=0` (and QTest verifies `0x1508004c`/`0x15080058` read `0` on `nikon-z502-c103`).
3. Update `docs/evidence/M5-1-battery.md` with real verification outputs.
4. **Strict Boundaries**:
   - Do **NOT** modify `project/roadmap.json`, `dashboard/index.html`, or `z502_webui/`.
   - Do **NOT** commit `.local/` files.

## 4. Verification Commands

```powershell
wsl.exe --exec python3 tools/build.py --source ../qemu-10.2.4 --subprojects /home/a/z63-qemu-work/subprojects --jobs 12
wsl.exe --exec python3 tests/battery_z502.py
wsl.exe --exec python3 tests/sensor_z502.py
wsl.exe --exec python3 tests/inputs_z502.py
wsl.exe --exec python3 tests/smoke_z502.py --count
python tools/check_project.py
```

Commit on branch `m5/battery-full-and-sensorif` and report commit hash, file list, and real test outputs.
