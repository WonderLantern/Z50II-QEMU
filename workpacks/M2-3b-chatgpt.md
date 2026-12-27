# Workpack M2-3b (ChatGPT #1) — Update 6 Live Tests for Err-Free DX Live-View Boot & Close M2 Gate (100%)

> **Project**: Open-source QEMU 10.2.4 Python integration suite (`GPL-2.0-or-later`) for `nikon-z502-c103` — **Zero `qemu/` C changes**
> **Workspace**: `f:\qwen3.8\nikonea\z502-c103-qemu` (create an isolated git worktree on branch `m2/err-free-liveview-tests`, e.g. `../z502-c103-m2-3b`, based on latest `main`)

## 1. Objective (Close M2 Milestone 100% — Pure Test-Suite Adaptation)

With `c0a76d9` (`M3-3r`), `nikon-z502-c103` now boots cleanly with `9/2/1 status=0` (zero startup `0x39` Err) and waits for the first live-view sensor frame before drawing the shooting HUD. Because the 6 older live tests did not attach a synthetic DX `5600×3728` Bayer frame and still waited for the old startup Err screen (`84adbe84e6da`) + `mcu-keys=full` reset, they timed out waiting for Err.

Update these 6 test scripts (sharing a small helper if clean, e.g. generating/caching a disposable `5600×3728` DX colorbars frame under `.local/runs/` via `tools/make_dx_bayer.py`) so they boot with synthetic DX Bayer attached and verify the **Err-free native Live View + HUD** path:

1. `tests/inputs_z502.py`:
   - Attach synthetic DX `5600×3728` Bayer frame.
   - Verify cold boot lands directly on Live View + shooting HUD (**no startup Err `84adbe84e6da`**, no `full` reset needed).
   - Verify `menu` opens native Setup Menu and exiting `menu` returns cleanly to Live View + HUD (no Err!).
2. `tests/touch_eye_z502.py`:
   - Attach DX Bayer, verify Err-free boot to HUD, touch tap/release (`0x02`/`0x03`), eye near/far (`GPIO3.13 0/1`), `0` NACK / `0` UNMODELLED.
3. `tests/battery_z502.py`:
   - Attach DX Bayer, verify both `battery-standin=off` and `battery-standin=on` (100% / 8200 mV) land directly on Err-free Live View + HUD.
4. `tests/m5_hud_z502.py`:
   - Attach DX Bayer, verify `battery-standin=on` Err-free 720×480 Live View HUD passes `tools/m5_hud_audit.py` + `--eg-override` checks.
5. `tests/webui_z502_e2e.py`:
   - Attach DX Bayer, verify WebUI HTTP API captures live 720×480 DX Live View HUD, opens `menu`, sends touch & eye toggle cleanly.
6. `tests/m2_menu_regression.py` (**M2 Milestone Gate**):
   - Attach DX Bayer.
   - Verify **3× independent cold boots** land directly on Err-free DX Live View + shooting HUD (deterministic frame hashes / non-black DX center, 0 NACK, 0 UNMODELLED, 0 Z63_STOP).
   - Verify **7/7 top-level MENU tabs**, **setting toggle + touch**, **clean exit from MENU back to Live View HUD (NO Err!)**, **`i` menu toggle**, **4-mode `disp` cycling (NO Err!)**, and **eye-sensor check**.
   - Update `docs/evidence/M2-3-menu-regression.md` with the new all-PASS M2 gate results!

## 2. Strict Boundaries

- Do **NOT** modify `qemu/`, `tools/build.py`, `tests/m3_lens_sd_lv.py`, `docs/evidence/M3-3-liveview-sd.md`, `project/roadmap.json`, or `dashboard/index.html`.
- Do **NOT** commit `.local/` files or screenshots.

## 3. Verification Commands

```powershell
wsl.exe --exec python3 tests/inputs_z502.py
wsl.exe --exec python3 tests/touch_eye_z502.py
wsl.exe --exec python3 tests/battery_z502.py
wsl.exe --exec python3 tests/m5_hud_z502.py
wsl.exe --exec python3 tests/webui_z502_e2e.py
wsl.exe --exec python3 tests/m2_menu_regression.py
python tools/check_project.py
```

Commit on branch `m2/err-free-liveview-tests` and report commit hash, file list, and real test outputs for all 6 suites.
