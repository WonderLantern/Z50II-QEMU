# Workpack M2-2 (ChatGPT) — Clean-Room Z50II GPIO Matrix Contacts, Default Released Pins & QMP Key Input

> **Project**: Open-source QEMU 10.2.4 (`GPL-2.0-or-later`) machine model `nikon-z502-c103`
> **Workspace**: `f:\qwen3.8\nikonea\z502-c103-qemu` (create an isolated git worktree on branch `m2/z502-matrix-keys`, e.g. `../z502-c103-m2-2`)
> **Base commit**: current `main` (`cdf3326` or newer)

## 1. Objective (Pure Open-Source QEMU Engineering)

Implement the Z50II 4×5 GPIO key-matrix contact model, direct-GPIO key routing, and default released+power-on pin state for the `nikon-z502-c103` machine in QEMU 10.2.4, following the exact modular pattern used in `../zf-qemu/qemu/hw/arm/nikon-zf-matrix.h` and `../zf-qemu/tests/matrix-contract.c`.

## 2. Authoritative Input Specification (Read These First)

1. `.local/specs/M1-4-inputs-spec.md` — clean hardware pinout & matrix specification:
   - **PF 4×5 active-low matrix**:
     - Rows (outputs, pulled low one bit at a time via GPIOF ODR `0x001e`): `PF1`, `PF2`, `PF3`, `PF4`
     - Columns (inputs with pull-up): `PF7`, `PF8`, `PF9`, `PF10`, `PF11`
     - Confirmed key coordinates `(row, col)`:
       - Row `PF1`: `play`=`PF7`, `i`=`PF8`, `disp`=`PF9`, `menu`=`PF10`
       - Row `PF3`: `up`=`PF7`, `down`=`PF8`, `left`=`PF9`, `right`=`PF10`
       - Row `PF4`: `delete`=`PF8`, `zoom-in`=`PF9`, `zoom-out`=`PF10`
   - **Direct active-low GPIO inputs**:
     - `power` = `PC5` (low = power on; high causes ~8s power-hold drop)
     - `half` = `PG1`, `full` = `PG13`
     - `af-on` / `ae-af-lock` = `PG2`
     - `ok` = `PG10`
     - `movie` = `PB1`
     - `fn` = `PB15`
   - **Default released + power-on pin baseline** (18 pins):
     `G0=1 G1=1 G2=1 G3=0 G4=0 C5=0 F6=1 A7=1 C8=1 E9=1 C12=1 F13=1 B15=1 G10=1 G13=1 F5=1 F0=1 B1=1`
2. Reference implementations in `../zf-qemu`:
   - `../zf-qemu/qemu/hw/arm/nikon-zf-matrix.h`
   - `../zf-qemu/tests/matrix-contract.c`
   - `../zf-qemu/qemu/hw/arm/nikon-z63.c` (how `zf_menu_contact_low` / `zf_navigation_contact_low` / `zf_button_contact_low` hook into STM32 GPIO IDR read)
3. Current Z50II machine files:
   - `qemu/hw/arm/nikon-z502-c103.c`
   - `qemu/hw/arm/nikon-z502-inputs.h`
   - `tools/build.py`

## 3. Deliverables & Constraints

1. **New modular header `qemu/hw/arm/nikon-z502-matrix.h`**:
   - Define the Z50II 4×5 PF matrix contact table & pure inline contact evaluation helpers (active-low only when target column is configured as input and target row is configured as output driven low; no diode/ghosting claims).
   - Define the Z50II direct-key table (`half`, `full`, `ok`, `af-on`, `fn`, `movie`) and the default released+power-on pin string constant.
   - Support pressing multiple keys simultaneously via a single clean `mcu-keys` token string (e.g., `"menu"`, `"full"`, `"half+full"`, `"up"`, `"ok"`, `""` to release all) on `nikon-z502-c103`.
2. **New minimal patch `qemu/z502-matrix.patch`** (wired into `tools/build.py` `PATCHES` and `sync_board()`):
   - Hook `nikon-z502-matrix.h` into the STM32 GPIO input read path **scoped strictly to `nikon-z502-c103`** (zero behavior change for `nikon-z63` or `nikon-zf`).
   - Apply the Z50II default released+power-on pin baseline automatically when `nikon-z502-c103` boots (while still allowing explicit `mcu-pins` override via CLI/QMP).
   - Keep `qemu/hw/arm/nikon-z502-c103.c` concise (< 120 lines).
3. **Tests**:
   - Host unit test (`tests/test_matrix_z502.py` or C contract test run via Python unittest so `python tools/check_project.py` executes it cleanly on Windows without requiring WSL): verify every matrix cell `(row, col)` only pulls low when its exact row is output-low and column is input, verify non-selected rows stay high, verify direct keys and default released baseline.
   - WSL integration test (`tests/inputs_z502.py`):
     1. Boot `nikon-z502-c103` with default pins (no manual 18-pin `mcu-pins` override needed).
     2. Confirm QMP `qom-set /machine mcu-keys "full"` clears the startup prompt and transitions the scanout to the normal shooting HUD (non-err frame hash change verified via `screendump`).
     3. Confirm QMP `qom-set /machine mcu-keys "menu"` (followed by release `""`) changes the rendered screen (proving PF1→PF10 matrix contact is consumed end-to-end by the guest).
4. **Strict Boundaries**:
   - Do **NOT** modify `project/roadmap.json` or `dashboard/index.html`.
   - Do **NOT** touch SD (`nikon-z502-sd.h`, `z502-sd.patch`), sensor (`nikon-z502-sensor-geometry.h`), or still (`still-0059-0060.patch`) files.
   - Do **NOT** commit any `.local/` files, screenshots, logs, or firmware binaries.
   - Do **NOT** use fake MCU replies or `guest_writes`.

## 4. Verification Commands

Run in the isolated worktree and include exact outputs in your report:

```powershell
wsl.exe --exec python3 tools/build.py --source ../qemu-10.2.4 --subprojects /home/a/z63-qemu-work/subprojects --jobs 12
wsl.exe --exec python3 tests/inputs_z502.py
wsl.exe --exec python3 tests/smoke_z502.py --count
wsl.exe --exec python3 tests/still_z502.py
wsl.exe --exec python3 tests/sd_z502.py
python tools/check_project.py
```

Commit your work on branch `m2/z502-matrix-keys` (or fast-forward to local `main` if clean and zero conflict) and report the commit hash, file list, and real test outputs.
