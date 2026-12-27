# Workpack M4-1f · ChatGPT #2：只读活体采集 `M` 档全按期间 `z63log-c103` 原厂日志

## 1. 目标（纯开源 QEMU TCG 插件只读诊断）

`M4-1d` 已在 `nikon-z502-c103` 上实测证实：
- 设置 ADC1 CH1 = `0x5fb`（`M` 档）、挂载 4 GiB FAT32 虚拟 SD 卡与 5600×3728 DX 彩条、开启 `battery-standin=on` 后，冷启动直接进入 `M` 档取景 HUD（`F--`、`[323]`）。
- 按下 `half` 与 `half+full` 时，GIC 触发 `EXT_INT_4` (INTID 59) 与 `EXT_INT_5` (INTID 60)，CPU1 正确应答并读出 port 3 bits 4/5 = `0x30`，但之后未发出 capture-sync 也未发起 D980 单帧请求，SD 卡 `DCIM/` 为空。

本工单目标：**通过已有的 `tools/z63log-c103.c` TCG 插件采集 `M` 档半按→全按→释放窗口内的完整 EG 与 MCU 日志，并对照 `../zf-qemu` / `../z63-qemu` 的静态拍摄测试条件，定位全按被门控/忽略的精确原因。**

## 2. 执行步骤

1. 基于 `main` 最新提交创建独立 worktree `../z502-c103-m4-1f`（分支 `m4/shutter-block-log`）。
2. **无需重编 QEMU**（可复用现有 `.local/build` 或 `../z502-c103-m3-3t/.local/build` 的 QEMU 10.2.4 二进制），按 `tools/z63log-c103.c` 编译或复用 `libz63log-c103.so`。
3. 跑一次带 `z63log-c103` 的 `M` 档冷启动（`lens=on,D5=0` 与 `lens=off,D5=1` 任选其一或各跑一次）：
   - 等待 HUD 就绪 (`[323]`) → `half` (0.5 s) → `half+full` (0.5 s) → 释放（观察 5 s）→ QMP `quit`。
   - 重点截取半按前 1 s 到释放后 5 s 的全部 EG `log` / `syslog` 与 MCU `mcu` 行，以及是否有 `camera-error` 或释放门控相关输出。
4. 对照本地参考仓 `../zf-qemu`（或 `../z63-qemu`）里的拍照测试/文档，核查在仿真环境中触发首张 JPG 落盘所需的全部前置条件（例如：是否要求 `McMngFlg` 处于 idle、是否要求菜单“无镜头释放”、AF 模式、电子前帘/静音拍摄、或合成镜头握手成功）。

## 3. 严禁触碰

- **严禁修改** `qemu/`、`tools/build.py`、`tests/`、`project/roadmap.json`、`dashboard/index.html`。
- 所有临时日志、脚本和 `.so` 仅放在 `.local/m4-1f/`（不入 Git）。

## 4. 交付物与验收

- `docs/evidence/M4-1f-shutter-block-log.md`（≤ 60 行）：
  - 关键时间线（半按、全按、释放）及对应的 EG/MCU 原厂日志摘要；
  - 与 `zf-qemu`/`z63-qemu` 拍照前置条件的逐项对照表；
  - 明确给出下一步解除首拍阻塞的最小动作建议。
- 运行 `python tools/check_project.py` → `check_project: PASS`，提交分支并回报提交号与核心发现。
