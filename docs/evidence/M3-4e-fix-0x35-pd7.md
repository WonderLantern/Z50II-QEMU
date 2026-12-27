# M3-4e · PG8 请求、MCU 应答与 0x35 实测

基线为 main 6678459，独立 worktree 为 ../z502-c103-m3-4e，分支为 m3/fix-0x35-shutter-pd7。WSL 输入校验通过。QEMU 10.2.4 完整构建 1996 步，二进制 SHA-256 为 0cc7b644919950370a9f7560c885ccb50d9cb240e0c3d2d09cc369cdab7540e7。

## 默认接线

使用真实 Cortex-M4、独立 NAND 副本、5600×3728 RGGB14 彩条及 4 GiB 稀疏 SD。只读 TCG 探针记录 GPIO A–K 的 MODER/ODR/BSRR/AFR 与 TIM1–8 的 CR1/CCMR/CCER/CCR 等写入。以 CPU4 进入 0x08033CEC 为零点，表中时间采用主机单调时钟。板级日志核对连线和步进。

| 请求 | 0x08033E18 / 0x08033490 | CPU4 写 GPIOD_BSRR = 0x20 | 前 200 ms 定时器写 | EXPEED |
| --- | --- | --- | --- | --- |
| 退出 MENU | 0.258 / 0.275 ms | 0.286 ms 置 PD5，2.202 ms 复位 | 66 次，均为 TIM1 | 0x40F1B18C 报 0x35 |
| 原厂格式化 | 0.218 / 0.239 ms | 0.256 ms 置 PD5，1.616 ms 复位 | 44 次，均为 TIM1 | 0x40F1B18C 报 0x35 |

- 两个请求均抓到 a3:12 → PG8 上升沿。CPU4 快门状态块 +0x18 指向 0x2000E16C，GPIO 基址为 0x40020C00，实测置位掩码为 0x20。两窗均未捕获 PD7 置位或 PD7 → a3:7 上升沿。
- TIM1 冷启动 CCMR1=0。窗口内 CH2 CCR2 为 0x15E/0xC8，DIER=4 启用比较中断，属于冻结输出比较模式。两窗未见 PB11/PC1 使能翻转或 TIM2/3 PWM 写入。板级采样的两个 CCR2 为 0，PC6/PC7 双高，未记录电机步进。
- 工单指定的两个例程已经执行并发出 PD5 脉冲。当前记录无实测电机驱动条件可用于校准供电、PWM 或步进。保留设备模型。

## PD5 接线对照

同一二进制，仅通过现有 mcu-wires 启动参数将 a3:7 对端设为 D5。真实 MCU 在冷启动和后续请求中均给出 PD5 → EXPEED port 3 bit 7 上升及下降沿。

| 场景 | 对照结果 |
| --- | --- |
| 退出 MENU | 返回彩条 HUD（173e049e796c），未命中 0x35 站点。 |
| 原厂 4 GiB 格式化 | 「是」已确认，未命中 0x35 站点。等待格式化完成超时，SD 写事件 0，已分配 0 字节，LBA0 签名 0000，未生成 FAT32。 |

## 正式验收和回归

- M2-3 退出 1。三次冷启与七个原厂菜单页通过。退出设置菜单及详细 DISP 显示 Err，眼感远离后的重绘失败并出现 Broken pipe。
- M3-3 退出 1。直接进入彩条 Live View，遍历 4 个 DISP 模式，到达原厂格式化确认。有效镜头帧为 0，格式化完成超时，SD 写事件 0，卡无 FAT32，未执行格式化后重启识别。
- smoke_z502.py --count、inputs_z502.py、battery_z502.py、touch_eye_z502.py、sd_z502.py、sensor_z502.py 退出 0。
- mode_dial_z502.py 原样在导入 BAD_LOG 时失败（00456b0 后的辅助接口不兼容）。在 .local 包装器加载 742a40a 的辅助接口后，原 6 项测试通过。

tools/check_project.py 退出 0。

构建与探针原始记录见 .local/m3-4e/，正式运行目录为 .local/runs/m2-3/ 和 .local/runs/m3-3/。本工单的真实 PD7 上升沿、M2-3 及 M3-3 验收均未达成。
