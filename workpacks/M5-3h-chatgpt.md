# Workpack M5-3h · ChatGPT #1：修复 `m5_v18_hud_live.py` 并拿下 v18 四模电量 HUD 100% 全绿 PASS

## 1. 背景与目标（纯开源 QEMU 10.2.4 帧缓冲回归）

`M5-3g` 已经实测证实：
- Z50II QEMU 10.2.4 成功加载本地离线合成的测试覆盖镜像（80,017,781 B），零停机（`Z63_STOP=0`、大写 `UNMODELLED=0`），QEMU 正常退出 `0`；
- 起始拍摄 HUD 帧在实测电池 ROI `650,392,70,38` 产生 **834 / 2,660 像素差异（31.35%）**，v18 电量 HUD 已真实渲染！
- 上轮脚本仅因两个测试脚本自身问题退出 `1`：
  1. 日志检查用了不区分大小写的 `unmodeled`，把正常的 `Z9_1508_GROUP ... (unmodeled output)` 诊断输出误判为停机（实际大写 `UNMODELLED` 和 `Z63_STOP` 均为 `0`）；
  2. 第 1 次按 `disp` 节拍过短或未等待帧变化，导致 `view15` 和 `view16` 抓到了同一帧（已知 Z50II 有 4 种互不相同的 DISP 视图）。

本工单目标：修复 `tests/m5_v18_hud_live.py` 的上述两点，并实跑通过退出码 **`0`**，正式拿下 **v18 四模 DISP 电量 HUD 100% 全绿验收**！

## 2. 具体修改要求

1. **精准停机判定**：区分大小写检查 `UNMODELLED` 与 `Z63_STOP`（不得把正常的小写 `Z9_1508_GROUP ... (unmodeled output)` 误判为停机），并在日志摘要中分别打印 `UNMODELLED`、`Z63_STOP` 与诊断行数。
2. **可靠 4 视图 DISP 采集**：
   - 进入拍摄 HUD 并等剩余张数稳定后抓第 1 帧（`view15`）；
   - 随后连续 3 次按键 `disp`（按下保持 150–250 ms 后释放），每次按完后轮询 `screendump`（最长等 6 s）直到新帧 SHA-256 与上一视图不同且连续两次采样稳定，从而抓齐 4 个互不相同的 DISP 视图（`view15..view18`）；
   - 分别输出基准轮（4 帧）与覆盖轮（4 帧）的 SHA-256、两轮对应视图在电池 ROI（`650,392,70,38` 及各视图实测变化像素数）的对比结果，以及 `tools/m5_hud_audit.py` 的全绿审计结论。
3. **复跑验证**：使用 `--overlay-eg` 与 `--zplugin` 两种入口各跑通 1 次，均退出码 **`0`**！

## 3. 允许改动范围（与其他并行工单零重叠）

- 仅修改 `tests/m5_v18_hud_live.py` 与更新 `docs/evidence/M5-3g-v18-hud-live.md`（≤ 55 行，严禁写入固件字节/密钥/绝对私密路径）。
- 禁止修改 `qemu/`、`tools/`、`z502_webui/`、`project/roadmap.json`、`dashboard/index.html`。

## 4. 独立 Worktree 与验收

基于 `main` 最新提交创建独立 worktree `../z502-c103-m5-3h`（分支 `m5/v18-hud-pass`），复用最新 QEMU 10.2.4 构建运行 `tests/m5_v18_hud_live.py`（退出 `0`）与 `python tools/check_project.py`（`check_project: PASS`）后提交并回报。
