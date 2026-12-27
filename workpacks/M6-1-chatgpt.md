# Workpack M6-1 (ChatGPT #2) — Port Local WebUI Control Panel (`zf-qemu` style) for `nikon-z502-c103`

> **Project**: Open-source Python/HTML WebUI (`GPL-2.0-or-later`) for `z502-c103-qemu` — **Zero `qemu/` C changes**
> **Workspace**: `f:\qwen3.8\nikonea\z502-c103-qemu` (create an isolated git worktree on branch `m6/webui`, e.g. `../z502-c103-m6-1`, based on latest `main`)

## 1. Objective (Pure Python + HTML/JS — Zero Conflict with QEMU Patch Stack)

Port the local localhost WebUI control panel from `../zf-qemu/zf_qemu/` (`gui.html`, `gui_server.py`, `qmp.py`, `runtime.py`, `media.py`) into a clean `z502_webui/` package tailored for **Nikon Z50II C1.03 (`nikon-z502-c103`)**, so the operator can interact with the running QEMU camera in a browser:
1. Live LCD/EVF display streaming (~3 FPS via QMP `screendump`, `720×480` native aspect ratio) with **click-to-touch** (`qom-set /machine touch "x:y"` and release `"up"` mapped to `0..720` × `0..480`).
2. **Z50II Body Controls**:
   - Shutter buttons (`half`, `full`, press/release)
   - Matrix & direct keys (`menu`, `i`, `disp`, `play`, `delete`, `zoom-in`, `zoom-out`, `up`, `down`, `left`, `right`, `ok`, `af-on`, `fn`, `movie`) wired to QMP `mcu-keys`
   - Eye sensor toggle (`near` / `far`)
3. **Media / SD Card Panel**:
   - Export and inspect captured JPG/NEF files from the virtual SD image using existing `tools/sd_export.py` and `tools/audit_media_c103.py`.
4. **Launch & Dry-Run Mode**:
   - Provide `tools/webui.py` CLI (`--host 127.0.0.1 --port 8765`, `--qmp-socket ...`, `--sd-image ...`, `--dry-run` mock mode so the UI and HTTP API can be tested cleanly on Windows without launching QEMU).

## 2. Reference Files (Read First)

- `../zf-qemu/zf_qemu/gui.html`
- `../zf-qemu/zf_qemu/gui_server.py`
- `../zf-qemu/zf_qemu/qmp.py`
- `qemu/hw/arm/nikon-z502-matrix.h` (authoritative Z50II `mcu-keys` names)
- `tools/sd_export.py` and `tools/audit_media_c103.py`

## 3. Deliverables & Constraints

1. `z502_webui/` package (`__init__.py`, `qmp_client.py`, `server.py`, `gui.html`) + CLI entrypoint `tools/webui.py`.
2. Host unit tests `tests/test_webui.py` (runs cleanly under `python tools/check_project.py` on Windows with zero external dependencies):
   - Starts the HTTP server in `--dry-run` / mock-QMP mode on an ephemeral localhost port (`127.0.0.1:0`).
   - Verifies `GET /` serves the Z50II WebUI HTML containing Z50II key names (`menu`, `disp`, `i`, `ok`, `full`, `touch`, `eye`).
   - Verifies `POST /api/key`, `POST /api/touch`, `POST /api/eye`, `GET /api/status`, and `GET /api/sd/list` return valid JSON and dispatch the exact expected QMP payloads to the mock QMP backend.
   - Verifies localhost-only binding safety by default (`127.0.0.1`).
3. **Strict Boundaries**:
   - Do **NOT** modify `qemu/`, `tools/build.py`, `project/roadmap.json`, or `dashboard/index.html`.
   - Do **NOT** commit `.local/` files or screenshots.

## 4. Verification Commands

```powershell
python -m unittest discover -s tests -p test_webui.py -v
python tools/check_project.py
```

Commit on branch `m6/webui` and report commit hash, file list, and real test outputs.
