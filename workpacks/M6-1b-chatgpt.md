# Workpack M6-1b (ChatGPT #2) — Live End-to-End Integration Test for `z502_webui` Against Real `nikon-z502-c103` QEMU

> **Project**: Open-source Python integration testing (`GPL-2.0-or-later`) for `z502-c103-qemu` — **Zero `qemu/` C changes**
> **Workspace**: `f:\qwen3.8\nikonea\z502-c103-qemu` (create an isolated git worktree on branch `m6/webui-z502-e2e`, e.g. `../z502-c103-m6-1b`, based on latest `main`)

## 1. Objective (Pure Python — Zero Conflict with `qemu/` or `tools/build.py`)

Close the remaining live verification gap noted in `M6-1` by adding a real end-to-end WSL integration test (`tests/webui_z502_e2e.py`) that launches `z502_webui` connected to a real running `nikon-z502-c103` QEMU 10.2.4 instance (with real `eg2295_0103d0.bi` + `ex2295_010300.bi` + disposable NAND copy) and verifies the full browser-API loop:

1. Start real `nikon-z502-c103` QEMU with a Unix QMP socket + start `z502_webui` HTTP server bound to `127.0.0.1:0` (ephemeral port).
2. Via `z502_webui` HTTP endpoints only (not direct QMP):
   - `GET /api/status` confirms connected live QEMU state.
   - `GET /api/frame` (or live frame endpoint) returns a valid `720×480` image (initial startup screen).
   - `POST /api/key` sends `full` (and release) → subsequent `GET /api/frame` hash changes to the normal shooting HUD.
   - `POST /api/key` sends `menu` (and release) → subsequent `GET /api/frame` hash changes to the native Setup Menu.
   - `POST /api/touch` sends a tap + release and `POST /api/eye` toggles eye sensor → both return HTTP `200` and QEMU records 0 `UNMODELLED` / 0 `Z63_STOP` / 0 `bank0/3 0x38` NACKs.
3. Cleanly shut down both WebUI server and QEMU (`exit 0`), saving any debug frames only under `.local/runs/m6-1b/` (never in Git).
4. Register `webui_z502_e2e.py` in `tools/run_smoke_suite.py` (optional `--wsl-full` suite) if clean, and ensure `tests/test_smoke_suite.py` + `tests/test_webui.py` + `python tools/check_project.py` all pass.

## 2. Reference Files

- `z502_webui/server.py`, `z502_webui/qmp_client.py`, `tools/webui.py`
- `tests/inputs_z502.py`, `tests/touch_eye_z502.py`
- `tools/run_smoke_suite.py`

## 3. Strict Boundaries

- Do **NOT** modify `qemu/`, `tools/build.py`, `project/roadmap.json`, or `dashboard/index.html`.
- Do **NOT** commit `.local/` files or PNG/PPM screenshots.

## 4. Verification Commands

```powershell
wsl.exe --exec python3 tests/webui_z502_e2e.py
python -m unittest discover -s tests -p test_webui.py -v
python -m unittest discover -s tests -p test_smoke_suite.py -v
python tools/check_project.py
```

Commit on branch `m6/webui-z502-e2e` and report commit hash, file list, and real test outputs.
