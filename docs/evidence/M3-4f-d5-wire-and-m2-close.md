# M3-4f · PD5 默认接线与 M2-3 验收

- 基线 `acb6a08`。独立工作树 `../z502-c103-m3-4f`，分支 `m3/d5-wire-and-m2-close`。
- 板级默认值及 smoke 期望均为 `B14=a3:2+E3=a3:3+D12=a4:3+G6=a4:7+G8=a3:12+D5=a3:7`。
- PD5 配置成输出时，STM32 IDR 和 EXPEED 接线均读 ODR。现有镜头触点只设置外部输入电平。冷启动日志实测 PG8 请求及 PD5 完成脉冲的上升和下降沿。
- WSL 输入校验通过。QEMU 10.2.4 从干净构建目录完成 1996 步，`qemu-system-aarch64` SHA-256 为 `c15ce767e8d17df1d25d5c64920c894fc6dc16b8109a487595e0aea7a5672e9f`。

## M2-3 原样验收

| 检查 | 结果 |
| --- | --- |
| 3 次冷启动 | 3/3 通过，HUD 签名 `db35bf0e54b7`，彩条中心签名 `5b0681dbbaac` |
| 菜单与触摸 | 七类原厂菜单页、USB 供电触控开关及 MENU 退出均通过，退出后 HUD 前缀 `1a4a157c63c8` |
| i 菜单与 DISP | i 菜单开关、标准、简化与信息显示通过，详细显示出现 Err（`ca121ee7a8e6`） |
| 眼感 | GPIO3.13 近/远为 0/1。远离后 i 菜单未重绘，EXPEED 拉低电源保持线，QMP 报 Broken pipe |
| 整套结果 | 退出 1。各场景 bank 0/3 的 0x38 NACK、UNMODELLED、Z63_STOP 均为 0 |

在每次 DISP 前增加 1.5 秒的两轮定向复测均在信息显示出现 Err（`507cae55df4c`）。
只读 TCG 复测在详细 DISP 出现 Err 时命中 `0x40e9c9f8`，`x0=0x40`，调用返回地址 `0x40f1b1b8`。同一复测的眼感远离后 i 菜单和 HUD 恢复均通过。眼感近侧多停留 1 秒、远离后按键前再等待 1.5 秒的两轮复测均未完成重绘，QMP 均报 Broken pipe。保留原验收断言，未使用 `guest_writes`。

## M 档与核心回归

- 真实 MCU、独立 NAND 副本、4 GiB FAT32 卡及 DX 彩条冷启至 M 档 HUD，画面前缀 `173e049e796c`。QMP `xp /1wx 0x0A03CF1138` 返回 `0x00000000`，bit 123 为 0。
- `smoke_z502.py --count`、`inputs_z502.py`、`battery_z502.py`、`touch_eye_z502.py`、`sd_z502.py`、`sensor_z502.py`、`m5_hud_z502.py`、`webui_z502_e2e.py` 均退出 0。
- `mode_dial_z502.py` 原样退出 1，间接依赖 `m4_still_live_probe.py` 导入已移除的 `BAD_LOG`。在 `.local` 装载 `742a40a` 的兼容辅助模块后，原模式拨盘测试 6/6 通过。
- `tools/check_project.py` 通过，166 项。

本地记录位于 `.local/m3-4f/` 与 `.local/runs/m2-3/regression-ojwq_fhf/`。M2-3 未满足关门条件。
