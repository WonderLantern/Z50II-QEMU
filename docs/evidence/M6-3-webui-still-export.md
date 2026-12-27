# M6-3 WebUI 拍照监控与卡文件分类导出

- 分支：`m6/webui-still-and-sd-export`（基于 `main` ee98a21 新建独立 worktree）
- 范围：仅 `z502_webui/`、`tests/test_webui.py`、`tests/webui_z502_e2e.py` 与本文档；未改 `qemu/`、`tools/m5_*.py`、`project/roadmap.json`、`dashboard/index.html`

## 1. 后端状态与导出增强

- `z502_webui/server.py`：新增 `capture_stats(qmp)`，只读 `qom-get /machine/z9lab` 三个状态属性并汇总 `{d980_frames, he_jobs, he_acks, jpeg_jobs}`。
  - `primary-d980-single-frame-state.frames` → `d980_frames`
  - `engine152c-he-still-state.jobs/acks` → `he_jobs` / `he_acks`
  - `engine15e2-jpeg-state.jobs` → `jpeg_jobs`
- `GET /api/status` 在保留 `mode` / `dial_mode` / `mode_adc` / `sd_available` 的兼容字段外补充 `capture_stats`；QMP 断线时静默降级为零值，不抛异常。
- `MockQmp` 新增 `qom-get` 模拟与 `capture_state` 计数器：dry-run 下按 `full` 快门递增 D980 / HE jobs / HE acks / JPEG jobs。
- `GET /api/sd/list`（及 audit/export 的 manifest）为每个 `DCIM/` 文件补充 `kind`（`jpg`/`nef`/`other`）、`size`、`paired`（同 stem 的 JPG+NEF 成对），并给出 `jpg_count` / `nef_count` / `other_count` / `paired_count` / `total_bytes`。
- 新增 `GET /api/sd/file/<DCIM 相对路径>` 单文件下载：`check_download_path` 拒绝 `..`、绝对路径、盘符、NUL 等路径穿越；未知文件返回 400。
- 新增公共函数：`file_kind()`、`classify_manifest()`、`check_download_path()`。

## 2. 前端控制面板（`z502_webui/gui.html`）

- 新增「拍照计数条」`#capture-counts`：`#count-d980` / `#count-he` / `#count-he-acks` / `#count-jpeg`，由 `pollStatus` 的 `capture_stats` 刷新（`showCaptureStats`）。
- 「SD 卡文件列表区」增加 Kind 徽标（`.badge.jpg` / `.badge.nef` / `.badge.other`）、字节数、paired 列与 `Download` 链接（`/api/sd/file/` + 逐段 `encodeURIComponent`）。
- 现有按键 / 触控 / 模式拨盘 / 眼传感器交互与 `/api/frame` 轮询保持不变。

## 3. 测试

- `tests/test_webui.py`：新增 capture_stats（dry-run 递增、三点 `qom-get` 读取、离线容错）、`file_kind`/`classify_manifest` 分类与配对、SD list kind/size/paired、单文件下载与路径穿越拒绝、单 JPG 非配对、HTML 计数器与列存在等用例；`test_webui.py` 23 项 PASS。
- `tests/webui_z502_e2e.py`：`wait_running` 校验 `capture_stats` 键集；新增 `--contract-only` 离线 mock 合同检查（`check_offline_contract`）。
- 命令与结果：`python -m unittest discover -s tests -p test_webui.py` → 23 tests OK；`python tests/webui_z502_e2e.py --contract-only` → PASS。
- `python tools/check_project.py` → PASS；`python tools/audit_release_readiness.py --repo . --strict` → PASS（5/5）。

## 4. 复现

```powershell
python -m unittest discover -s tests -p test_webui.py -v
python tests/webui_z502_e2e.py --contract-only
python tools/check_project.py
python tools/audit_release_readiness.py --repo . --strict
```
