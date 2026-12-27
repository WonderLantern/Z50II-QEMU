# M4-8e DeepSeek 回执

- 分支 m4/power-off-and-6050mv-static · worktree ../z502-c103-m4-8e · 基线 main dcc3717 · 纯静态（未启 QEMU，未改 qemu/、tools/、tests/、project/roadmap.json）
- 脚本 .local/m4-8e/batch_m4_8e.py：0.919 s < 5 s，27/27 CHECK ALL PASS（numpy 全图 BL 位扫 + 7 个 capstone 窗 1604 B/389 ins，无 80 MB 线性反汇编）

## 核心结论
1. **power-hold 调用者**：0x40c161a4 共 203 条 BL 调用者，其中 126 个 w1=wzr（潜在拉低）；真正落地 power-hold（port3 bit11，句柄 0x2a @0xa02c38438）的是 **0x40c083d8**，属紧急断电状态机 **0x40c08270**（注册 0x40c052e8→0x40c081d4）。
2. **整套序列编排函数 = 0x40c08270**：保存 NOR +0x5980000 经 0x40c05314（设置保存），RAMDMP 经 **0x40c07bc0**（拷贝环读 PC 0x40c07cb4，包装 0x40c07d40 写 NOR +0x5a00000），再 0x40c01548 → 0x40c083d8 拉低 power-hold（0x40c161e0）。
3. **触发条件 = (d) 内部异常/紧急断电**：判据仅「port3 bit6 连续 10 次为 1（cmp w9,#0xa）且异常标志 0xa02c0c6e2==0」；全程不读 0x0A03CAF3EC、无电压比较、无 RTC/待机计时器 → 非待机 c3、非低电量。
4. **0x0A03CAF3EC=6050mV 源**：**非 SPI4 family=4/kind=3**（那只喂 0x0A03CAEE4C→0x0A03CAEE94=8200），**亦非 STM32F4 ADC 通道**（ADC1 0x40012000 仅 0x804300c/0x8043178，不连电池任务）。它来自独立电池信息事件块：0x0A03CAF1E8 由 0x41248500 memcpy(0x4c) 自 0x0A03CAEEE8[1] 指针拷入，采样取 **+0x10/+0x12/+0x14/+0x16**（u16，各 6050）经 0x40e870dc udiv 求均值写 F3EC。
5. **使 F3EC==8200mV**：将源缓冲 +0x10..+0x16 四个 u16 各置 8200（0x2008，LE=08 20）；等值采样均值=样本值 → 8200。

## 交付
- docs/evidence/M4-8e-power-off-and-6050mv.md（37 行，表格化）
- .local/m4-8e/batch_m4_8e.py + .local/m4-8e/batch_m4_8e.out（复算入口）
