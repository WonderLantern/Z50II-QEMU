# M2-3g · Z50II 双输出 scanout

- 基线 `52a8b28`，分支 `m2/z502-scanout-outputs`。
- Z50II 复用 Zf 的双输出状态机。显示单元 1 的第二路中断接到 `DISP_1B`（INTID 101），按现有掩码和 W1C 实现完成事件。
- 只启用 Z50II 的路由与中断分支。真实 EXPEED/MCU 联仿，无 `guest_writes`。
- 最终 WSL 全量重编 QEMU 10.2.4，Ninja 1,996 步，退出 0。输入校验通过。
- 验收二进制 SHA-256 `6cf862ad72a5494e99f8c05520c575a5552edaefdcf19e63c6a0592dad91e46e`。

## 显示单元 1 只读对照

| 构建 | 眼感近侧 | 眼感远侧 |
| --- | --- | --- |
| 仅启用双输出 | EVF 1024×768 出帧，`+0x1294=0x10001` | GPIO 远侧生效，模式仍为 1，LCD 无新帧，原样回归退出 1 |
| 加上独立 DISP_1B | EVF 出帧，`+0x1294` 完成位已清 | `+0x15cc=0`、`+0x1200=0x13`、`+0x1280=0x12`，LCD 恢复出帧 |

- 定版探针远离后打开 i 菜单，LCD 帧前缀 `e0e7ae4b8444`，QEMU 退出 0。只读探针日志在 `.local/m2-3g-irq-probe.log`。


## M2-3 验收

原样运行 `python3 -u tests/m2_menu_regression.py`，使用同一二进制串行执行。

| 轮次 | 运行目录（位于 `.local/runs/m2-3/`） | 退出码 | 冷启动 / 菜单页 / DISP | 眼感远离 LCD |
| --- | --- | --- | --- | --- |
| 1 | `regression-36io1ct6` | 0 | 3/3、7/7、4 模式及绕回 | i 菜单 `e0e7ae4b8444`、HUD `1a4a157c63c8` |
| 2 | `regression-4dgq2bgv` | 0 | 3/3、7/7、4 模式及绕回 | i 菜单 `e0e7ae4b8444`、HUD `1a4a157c63c8` |

两轮均通过 USB 供电触控、MENU 退出和 i 菜单，统计到的 NACK、UNMODELLED、Z63_STOP 均为 0。完整输出见 `.local/m2-3g-irq-pass{1,2}.log`。


## 核心回归

- 退出 0：`smoke_z502.py --count`、`inputs_z502.py`、`touch_eye_z502.py`、`battery_z502.py`、`sd_z502.py`、`sensor_z502.py`、`m5_hud_z502.py`、`webui_z502_e2e.py`、`check_project.py`（166 项，跳过 1 项）。
- `mode_dial_z502.py` 原入口退出 1。基线 `52a8b28` 同样在导入 `m3_lens_sd_lv.scanout` 时失败。用 `.local` 中的 `cb2a7e2` 版 M3 辅助模块重跑定版模式拨盘断言，6 项通过，含 M 档冷启动。
- 暂停态 QMP 拓扑探针通过。Z50II 和 Zf 各有 LCD/EVF 两个控制台，Z63 使用单输出。
- 回归日志见 `.local/m2-3g-irq-core/`，项目检查日志见 `.local/m2-3g-irq-check-project.log`。
