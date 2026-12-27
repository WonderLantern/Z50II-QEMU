# M3-4b · EXTI8 / G8=a3:12 运行期核对

- 基线：main d8c43f3；独立分支 m3/exti8-wire-fix；QEMU 10.2.4，原版 ex2295 MCU，冷启动。
- 运行探针：`.local/runs/m3-4b-probe/exti8-debug-yohkg2xw/qemu.log`（默认线）；`g8-uxjsgd_1/qemu.log`；`a8-kk72laf7/qemu.log`。设置 `Z63_STM32_DEBUG=1`，每种接线观察 30 s。
- 固件侧静态依据：M3-4a 指明 line 8 上升沿经 EXTI9_5 bit 8 调用 0x08033CEC。
- 运行时 EXTI 快照：`IMR=0x000220c9`、`RTSR=0x000220c9`、`SYSCFG_EXTICR3=0x00000000`（日志 syscfg 第三个 32 位字）。STM32F4 EXTICR 编码 0 对应 PA，因此 line 8 选择 PA8。
- 默认 `PF4=a3:12`：观察到 EXPEED a3 bit 12 多次翻转；它不是 EXTI8 所选端口。
- 工单候选 `PG8=a3:12`：声明接线成功；30 s 内日志无 PG8→EXPEED bit 12 电平变化。
- 端口对照 `PA8=a3:12`：冷启动窗口观察到一次 PA8→EXPEED a3 bit 12 上升（=1）；EXTI 快照仍显示 line 8 映射 PA。
- 结论：运行证据否定 G8 是本次 EXTI8 信号源；PA8 与寄存器映射及一次观测边沿一致，但尚未直接证明该边沿命中回调，也未证明 McMngFlg 从 0x02 清到 0x00。
- MENU 退出 0x34 与原厂 SD 格式化未完成验收：现有 `tests/m3_lens_sd_lv.py` 传入 Z502 不支持的 `zf-sd-drive`，QEMU 报 `zf-sd-drive requires Zf before initialization`；因此没有将其结果当作功能失败或成功。
- 未修改默认接线：PA8 只观察到单次边沿，回调、MENU 退出和 FAT32 写入闭环都未验证。遵守工单条件，避免把推测写成默认模型行为。
- 本报告为 diagnostic evidence；下一步需提供适配 Z502 SD host 的原厂菜单格式化路径，再验证 PA8 及 McMngFlg/0x34。
