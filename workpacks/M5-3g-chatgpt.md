# Workpack M5-3g · ChatGPT #2：Z50II QEMU 实时四模显示 HUD 对比验收

## 1. 工程目标（纯开源 QEMU 10.2.4 帧缓冲回归验收）

目前仓库已具备完整的离线镜像合成与帧缓冲审计工具链：
- `tools/zplugin_to_patchmap.py`（转换补丁描述文件为 patch-map JSON）
- `tools/apply_patch_map.py`（在 `.local/` 中基于只读基准镜像生成临时测试镜像，绝不修改原文件）
- `tools/m5_hud_audit.py`（解析 720×480 PPM P6，比对基准帧 vs 叠加帧的 ROI 像素差异，并校验 4 种 DISP 视图去重与无 Err 屏）
- `battery-standin=on`（实测向来宾报告 100% / 8200 mV，无低电锁定，直进 5600×3728 DX 彩条 HUD）

本工单目标：编写并实跑自动化端到端验证脚本 `tests/m5_v18_hud_live.py`，在真实 Z50II QEMU 10.2.4 上完成 **基准镜像 vs 本地测试覆盖镜像** 的四模 DISP 720×480 HUD 实机渲染对比验收！

## 2. 执行步骤

1. 基于 `main` 最新提交创建独立 worktree `../z502-c103-m5-3g`（分支 `m5/v18-hud-live`）。
2. 在 WSL 中构建或复用包含 `main` 最新补丁的 QEMU 10.2.4（`tools/build.py --source ../qemu-10.2.4 --subprojects /home/a/z63-qemu-work/subprojects --jobs 12`）。
3. **离线只读合成临时测试镜像（全部在 `.local/m5-3g/`，绝不入 Git）**：
   - 检查本地只读目录 `../z502-c102-qemu/plugins/z502-precapture-c103/releases/v1.1-combo-c15c30-battv18-20261215/` 中已有的 `.zplugin` / 描述文件；
   - 使用 `tools/zplugin_to_patchmap.py` + `tools/apply_patch_map.py`（或直接运行 `tools/m5_regression_runner.py` 辅助函数）以 `.local/inputs/` 的基准镜像为输入，在 `.local/m5-3g/eg-overlay.bi` 产出等长临时镜像，并用 `tools/eg_patch_check.py` 校验通过。
4. **两次独立冷启动采集 720×480 PPM 并审计**：
   - 均开启 `battery-standin=on` + DX 5600×3728 彩条 + 独立 NAND 副本：
   - **基准轮**：加载原始基准镜像，进入拍摄 HUD 后抓取 `stock-view0.ppm`，并按 3 次 `disp` 抓取 4 个 DISP 视图。
   - **覆盖轮**：通过 `-machine ...,eg-image=<.local/m5-3g/eg-overlay.bi>`（或对应参数）加载临时测试镜像，进入拍摄 HUD 后抓取 `patched-view0.ppm`，并按 3 次 `disp` 抓取 4 个 DISP 视图（`view15..view18`）。
   - 调用 `tools/m5_hud_audit.py` 校验：
     - 两轮均无 `UNMODELLED`、`Z63_STOP`、无 Err 屏；
     - 基准帧与覆盖帧在电池条带 ROI（`560,448,150,32` 或实际实测 ROI）存在明确的像素差异且前景非零；
     - 覆盖轮 4 种 DISP 视图均互不相同且全部非黑屏。

## 3. 允许改动范围（与其他并行工单零重叠）

- 新增 `tests/m5_v18_hud_live.py`（支持 `--overlay-eg <path>` 或 `--zplugin <path>` 参数；未传入时可跳过或接受环境变量，确保零硬编码私密路径）。
- 新增 `docs/evidence/M5-3g-v18-hud-live.md`（≤ 55 行，仅记录命令、帧 SHA-256、ROI 像素差异统计、4×DISP 审计结果，**严禁写入任何固件字节、密钥或绝对私密路径**）。
- 禁止修改 `qemu/`、`tools/`、`z502_webui/`、`project/roadmap.json`、`dashboard/index.html`。

## 4. 验收与提交

- 运行 `wsl.exe --exec python3 tests/m5_v18_hud_live.py ...`（如实记录输出）与 `python tools/check_project.py`（必须 `check_project: PASS`）后提交分支并回报。
