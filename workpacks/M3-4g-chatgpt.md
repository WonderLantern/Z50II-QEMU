# Workpack M3-4g · ChatGPT #2：定位 `D5=a3:7` 下原厂 4 GiB SD 格式化无写块原因（冲刺 M3 关门）

## 1. 背景与目标（纯开源 QEMU TCG 只读诊断，不改 `qemu/`）

`M3-4e`（`ea34140`）已实测证实：
- 使用 `mcu-wires=B14=a3:2+E3=a3:3+D12=a4:3+G6=a4:7+G8=a3:12+D5=a3:7` 后，原厂菜单格式化 4 GiB 空白稀疏 SD 卡在确认「是 → OK」后**不再报 `0x34` 也不再报 `0x35`**！
- 但格式化确认后等待完成超时，SDHCI 写块为 `0`，LBA0 签名仍为 `0000`。

本工单目标：**只读采集按「是 → OK」后 15 秒内的 `z63log-c103` EG 日志 + SDHCI (`0x17820000`) / EXS (`0x17a00000`) 寄存器与命令 trace，精准定位原厂格式化停在哪一步！**

## 2. 执行步骤

1. 基于 `main` 最新提交创建独立 worktree `../z502-c103-m3-4g`（分支 `m3/sd-format-trace`）。
2. 复用现有 QEMU 10.2.4 构建（通过命令行 `-machine ...,mcu-wires=B14=a3:2+E3=a3:3+D12=a4:3+G6=a4:7+G8=a3:12+D5=a3:7` 覆盖，**无需改 `qemu/`**）。
3. 使用空白 4 GiB 稀疏卡 + `battery-standin=on` + DX 彩条冷启动，同时开启：
   - `tools/z63log-c103.c` 只读 TCG 插件（含 `call=0x40e9c9f8` camera-error 钩子）；
   - QEMU `-d trace:sdhci_*,trace:sdcard_*`（或对应 SDHCI 寄存器访问日志）。
4. 走原厂设定菜单 → 格式化存储卡 → 选「是」→ 按 `ok`，并观察 15 秒：
   - 核查 SDHCI `PRESENT_STATE` (`0x17820024`，尤其 bit 19 写保护 WP 位！)、是否收到 `CMD24/25/32/33/38` 或任何报错；
   - 核查 EG 原厂日志在按 `ok` 后的精确序列（是否报写保护、卡未就绪、权限锁、还是仍在等某个 MCU/EXS 状态位）；
   - 对照 `../zf-qemu` 中的 `nikon-zf-sd.h` 确认 Zf 格式化 SD 卡需要哪些 SDHCI/EXS 状态位。

## 3. 严禁触碰

- 禁止修改 `qemu/`、`tools/`、`tests/`、`project/roadmap.json`、`dashboard/index.html`。
- 所有临时日志与脚本仅放在 `.local/m3-4g/`（不入 Git）。

## 4. 交付物与验收

- 仅新增 `docs/evidence/M3-4g-sd-format-trace.md`（≤ 55 行，含按 OK 后 SDHCI/EXS 状态、EG 日志摘要及解除格式化阻塞的最小修改建议）。
- 运行 `python tools/check_project.py` → `check_project: PASS` 后提交分支并回报。
