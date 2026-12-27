# Workpack M4-1q · ChatGPT #2：活体核查 `FrontEndService` (`0x0A03F548B0`) 当前态与 `SENSOR-IF` 交互轨迹

## 1. 背景与目标（纯开源 QEMU TCG 只读诊断，不改 `qemu/`）

`M4-1o` 静态指出：`bit 92 (0x5c)` 清零要求 `FrontEndService` 状态 `[0x0A03F548B0]` 经 `0x41002228` 从 `0 → 1 → 2`，而 `0x4100144C` 会等待 `0x0A03F54758` 的 `bit 8` / `bit 0x10`。

本工单在最新 `main`（已含 `G8=a3:12`）上做一次精准活体核查，与并行静态工单 `M4-1p` 交叉印证：
1. 基于 `main` 最新提交创建独立 worktree `../z502-c103-m4-1q`（分支 `m4/frontend-live-trace`）。
2. 复用最新 QEMU 10.2.4 构建，挂极轻只读 TCG 钩子跑一次 M 档冷启动到 HUD `[323]`：
   - 记录 `0x41002228`（`FrontEndService` 状态机）的全部命中（`t, w0=event, old_state, new_state`）与 HUD 就绪时的 `[0x0A03F548B0]` 实测值；
   - 记录 `0x4100144C` 及其等待 `0x0A03F54758`（`0x40d30a8c`）的实测命中与返回值（确认是否真的超时，还是实际已经到了 `state 1` 只差 `event 1`！）；
   - 记录冷启动期间 `SENSOR-IF`（`0x15080000`）全部读写轨迹与是否触发任何中断，并对照 `../zf-qemu/qemu/hw/arm/nikon-z63-sensorif.h` 标出 Z50II 实测差异点。

## 2. 严禁触碰

- 禁止修改 `qemu/`、`tools/`、`tests/`、`project/roadmap.json`、`dashboard/index.html`。
- 所有临时插件与日志仅放 `.local/m4-1q/`（不入 Git）。

## 3. 交付物与验收

- 仅新增 `docs/evidence/M4-1q-frontend-live-trace.md`（≤ 55 行）：
  - §1 `FrontEndService` `[0x0A03F548B0]` 活体状态转换表与最终停驻状态；
  - §2 `0x0A03F54758` 等待实测结果与 `SENSOR-IF` 交互摘要；
  - §3 对照 `nikon-z63-sensorif.h` 的差异结论。
- 运行 `python tools/check_project.py` → `check_project: PASS` 后提交分支并回报。
