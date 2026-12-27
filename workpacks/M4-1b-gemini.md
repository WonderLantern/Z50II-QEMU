# Workpack M4-1b (Client Gemini #2) — M4 End-to-End Still Capture Orchestrator (`tools/m4_capture_runner.py`)

> **原则**：纯 Python 编排工具，**无需 WSL 构建，不改 `qemu/`、`tools/build.py`、`project/roadmap.json`**。若本机命令行策略拦截 `git`/`python`，可将交付文件写入 `..\z502-c103-m4-1b-stage\` 并回报沙盒单测结果由总控收编。
> **工作区**：独立 worktree `../z502-c103-m4-1b`（分支 `m4/capture-orchestrator`，基于最新 `main`）。

## 1. 目标

提前构建 **M4 里程碑（普通单张/连拍拍照闭环：3×JPG + 3×HE NEF 落盘、独立解码与拍后回取景）** 的自动化编排脚本 `tools/m4_capture_runner.py`，待 `M3-3d` 摘除开机 Err 后可一键跑通 M4 全链路验收。

## 2. 参考文件

- `z502_webui/qmp_client.py`（只读参考 QMP 协议交互）
- `tools/make_dx_bayer.py`（5600×3728 14-bit RGGB 合成帧生成）
- `tools/sd_export.py`（虚拟 FAT32 SD 卡导出）
- `tools/audit_media_c103.py`（DX 5600×3728 JPG / HE NEF 独立审计）

## 3. 交付物与要求

1. **`tools/m4_capture_runner.py`**：
   - CLI 参数：
     - `--scenario {jpg3,nef3,combo3x3}`（分别对应 M4 DoD：3 张 JPG、3 张 HE NEF、或 3 JPG + 3 HE NEF）
     - `--qmp-socket <path>`、`--sd-image <path>`、`--out-dir <path>`（默认写入 `.local/runs/m4-capture/`）
     - `--dry-run`（使用内置 mock QMP + 合成导出目录/FAT32 镜像演练全流程，便于 Windows 本地单测，不启动 QEMU）
     - `--json-out <path>`（输出完整结构化 M4 验收报告）
   - 编排步骤（每一步记录耗时、状态与帧 SHA-256）：
     1. 拍前抓基准 HUD 帧哈希（`pre_hud_sha256`）
     2. 连续执行 N 次快门半按→全按→释放序列（可配置按键保持与间隔秒数），每次拍后抓帧确认未停留在黑屏或已知 Err 屏，且恢复正常取景 HUD（`post_hud_sha256`）
     3. 调用 `tools/sd_export.py` 导出 `DCIM/` 文件
     4. 调用 `tools/audit_media_c103.py` 按 `--scenario` 执行精确门槛审计（`jpg3`: `--min-jpg 3`；`nef3`: `--min-nef 3`；`combo3x3`: `--min-jpg 3 --min-nef 3`）
     5. 汇总 `capture_ok`、`liveview_recovered`、`export_ok`、`audit_ok`，全部通过退出码 `0`，否则非 `0`。
2. **`tests/test_m4_capture_runner.py`**（`tempfile.TemporaryDirectory()` 自包含主机单测，零二进制入库）：
   - 覆盖 `--dry-run` 下 `jpg3` / `nef3` / `combo3x3` 全流程正向通过并生成 JSON 报告；
   - 覆盖「拍后未恢复 HUD（命中 Err 哈希）」时判负（退出码非 `0`）；
   - 覆盖「SD 导出文件数不足（如只要 3 张却只拍出 2 张）」时判负。

## 4. 严格边界

- **严禁**修改 `qemu/`、`tools/build.py`、`tools/sd_export.py`、`tools/audit_media_c103.py`、`tools/m5_hud_audit.py`、`z502_webui/`、`project/roadmap.json` 或 `dashboard/index.html`。
- **严禁**提交 `.local/` 或任何 `.img`/`.NEF`/`.JPG`/`.ppm` 二进制文件。

## 5. 本地验证命令

```powershell
python -m unittest discover -s tests -p test_m4_capture_runner.py -v
python tools/check_project.py
```

提交分支 `m4/capture-orchestrator`（或暂存至 `..\z502-c103-m4-1b-stage\`）并回报结果。
