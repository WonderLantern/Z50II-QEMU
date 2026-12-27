# Workpack M6-3a (Client Gemini #1) — Unified Z50II QEMU + WebUI Launcher (`tools/launch_z502.py`)

> **原则**：纯 Python 标准库工具，**无需 WSL 构建，不改 `qemu/`、`tools/build.py`、`z502_webui/`、`tools/run_smoke_suite.py`、`project/roadmap.json`**。如本机命令行策略拦截，可直接将 2 个新增文件写入主仓 `tools/` 与 `tests/`（或暂存目录）并回报沙盒单测结果。
> **工作区**：独立 worktree `../z502-c103-m6-3a`（分支 `m6/unified-launcher`，基于最新 `main`）。

## 1. 目标

提供一个面向日常开发与演示的**一键启动器 `tools/launch_z502.py`**，自动完成输入检查、一次性 NAND 副本、4 GiB 稀疏虚拟 SD 卡、DX `5600×3728` 合成 Bayer 帧、外挂 `--eg-override` 校验，并拼装标准 `nikon-z502-c103` QEMU 10.2.4 命令行（可选联动 `tools/webui.py` 输出本地浏览器地址）。

## 2. 只读参考文件

- `config/local.example.json`、`config/firmware-c103.json`
- `tools/make_dx_bayer.py`、`tools/eg_patch_check.py`、`tools/webui.py`
- `tests/webui_z502_e2e.py`、`tests/battery_z502.py`（核对准确的 `-machine nikon-z502-c103,...` 参数）

## 3. 交付物与要求

1. **`tools/launch_z502.py`**：
   - CLI 参数：
     - `--config <path>`（默认 `.local/config.json`）
     - `--run-dir <path>`（默认 `.local/runs/launch-<timestamp>/`，绝不污染种子 NAND）
     - `--sd-size-gb <N>`（默认 4，创建稀疏 raw 镜像或挂载已有 `--sd-image`）
     - `--dx-pattern {colorbars,checkerboard}`（可选自动生成 5600×3728 Bayer）
     - `--lens` / `--battery-standin` / `--eg-override <path>`（自动调用 `tools/eg_patch_check.py` 校验）
     - `--webui` / `--webui-port 8765`
     - `--dry-run`（不启动子进程，校验参数并输出完整 JSON 计划：QEMU 命令行、路径、安全检查结果、WebUI URL）
   - 硬性安全约束：严禁注入 `mcu-peer`、`image-in-dram`、`gfx-skip-unmodelled` 或 `guest_writes`（强制 `-smp 4,maxcpus=5`）。
2. **`tests/test_launch_z502.py`**（`tempfile.TemporaryDirectory()` 自包含主机单测，零二进制入库）：
   - 验证 `--dry-run` 构造出合法的 `nikon-z502-c103` 命令行（含 `-smp 4,maxcpus=5`、可选 `lens=on`、`battery-standin=on`、`zf-sd-drive=sd0`），绝不含禁用选项；
   - 验证 `--eg-override` 对截断/损坏镜像在启动前即拒绝退出非 `0`；
   - 验证 `--webui --dry-run` 输出正确的 `http://127.0.0.1:<port>/` 与 QMP socket 路径。

## 4. 严格边界

- **严禁**修改 `qemu/`、`tools/build.py`、`z502_webui/`、`tools/run_smoke_suite.py`、`tools/m5_*`、`project/roadmap.json` 或 `dashboard/index.html`。
- **严禁**提交 `.local/` 或任何二进制文件。

## 5. 本地验证命令

```powershell
python -m unittest discover -s tests -p test_launch_z502.py -v
python tools/check_project.py
```
