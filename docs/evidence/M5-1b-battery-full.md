# M5-1b 静态核对：SPI4 电池帧满电字段 与 Sensor-IF 0x1508004c/0x15080058

- 2026-12-24 · 分支 m5/battery-full-spec · worktree ../z502-c103-m5-1b · 基线 main 776f537 · 纯静态（未启 QEMU，未改 qemu/）
- 输入 eg2295_0103d0.bi（80,017,781 B，base 0x40160000，sha256 824b1cfb…dd7ef7a8）

## 1 SPI4 电池帧（family=4 route=2 kind=3 len=112）的 EG 消费链

- 帧 256 B = 128×16-bit LE；body 112 B = wire[8..119]（wire[8]=3 kind），记 P[0..111]=wire[8..119]。
- 入口 0x40E84D08 的 0x430F0010 分支：0x40E84D2C..0x40E84D40 x0=0x0A03CAEE4C, x2=0x94, bl 0x41248500 → 148 B SOURCE。
- 消费 SOURCE 的 BatteryCheckService 大构造器 0x40E85F48（x25=0x0A03CAEE4C → x19=0x0A03CAEDC0 的 0x8C 快照）：
  - 0x0A03CAEE1C = TARGET+0x5C：0x40E861F4 `str w0,[x19,#0x5c]`；值 0x40E861B8←SOURCE+0x71（w24≠0） / 0x40E861EC←SOURCE+0x69（w24=0）。
  - 0x0A03CAF3EC：0x40E87264 / 0x40E872BC / 0x40E875AC（同函数内 `str w19,[x8]` 三处）。
  - 更新回调 0x40E85DA8 也写 +0x5C：0x40E85E84（源同 +0x71 / +0x69）；同写 +0x20/+0x34/+0x48/+0x70/+0x84。
- 无效(valid=0)或 level≥5 → 0x40E85E9C/0x40E85ED0 → 0x40FE6570(0x2501,1) → 「给电池重新充电」画面。

## 2 满电字段（SOURCE 0x0A03CAEE4C 偏移；w24=0 单银行 / w24≠0 双银行）

| 量 | w24=0 | w24≠0 | 写 TARGET 站点 | 满电典型值 |
|---|---|---|---|---:|
| 档位 A level（0x40E8516C 查表 0x43EAD1D0） | +0x28 | +0x2C | 0x40E86158 → +0x20 | 0 → 100 |
| 百分比 byte（=0x0A03CAEE1C） | +0x69 | +0x71 | 0x40E861F4 → +0x5C | 100 (0x64) |
| 字 valA（→ TARGET+0x34） | +0x40 | +0x44 | 0x40E86170 | 100 |
| 电压候选（→ TARGET+0x38） | +0x48 | +0x48 | 0x40E86120 | 8200 (0x2008) mV |
| 档位 B / C | +0x68 / +0x80 | +0x67 / +0x7F | 0x40E861F0 / 0x40E86288 | 0 |
| 供电状态字（→ pwr_state） | +0x04 | +0x04 | 0x40E860C0 → TARGET+0x04 | 0 → pwr_state 1 |
| 组 B/C 使能门 | +0x64 / +0x7C | 同 | 0x40E8615C / 0x40E861F8 | 0（==2 才启用组） |

- 电池状态正常：TARGET+0x0=1（0x40E86770）∧ pwr_state==1（SOURCE+0x04==0）∧ 所取 level<5（0x40E85EC8 `cmp w8,#5; b.lo`）。
- F3EC 输入不是 SOURCE 直拷：0x40E870DC `udiv w21,w9,w8` 的 u16 采样在 0x0A03CAF40C，0x40E86FFC..0x40E87068 从 0x0A03CAF1E8 +0x10/+0x12/+0x14/+0x16 读。
- 注：0x40E84D2C 是 0x94 整块 memcpy，无独立 112→SOURCE 解码器；上表为 SOURCE 内偏移。若 x1 前有 0x24 B 事件头（0x94−0x70），P 偏移=上表−0x24（P[0x04]=level、P[0x45]=pct、P[0x1C]=valA、P[0x24]=电压候选）；头长未证实，标 STATIC_DERIVED。

## 3 Sensor-IF 0x1508004c / 0x15080058（同一读 PC）

- 读 PC 0x40C07CB4 = 0x40C07BC0 的拷贝循环 `ldr w10,[x1,x8]`；x1 来自 0x0A02C36430 起 stride 0x20 表项 [0]（[8]=len）。
- 该函数是 RAM dump 构造器（0x4164B4C6 起 "A:\\RAMDMP_N.BIN"/"RDUMP" 串，0x40CCA434/0x40CCA3AC）：整块快照拷贝，无比较/分支、无写。
- 读法 4 B；无写引用（字面量 0 命中，0x15080000 基址引用中亦无写点）→ 只读状态量（非轮询位、非配置寄存器）；读回值不参与判定，返 0 即可。
- 对照 zf-qemu qemu/hw/arm/nikon-z63-sensorif.h：z63_sensorif_offsets[] 的 0x15080000 窗口无 0x004c/0x0058；同数只在 z63_sensorif_dev190_bank1_offsets[]（相对 0x15084000）出现，不能等同；status 表亦无 → c103 新增，需自行声明 read-4B。
