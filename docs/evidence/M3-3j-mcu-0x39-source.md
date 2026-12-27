# M3-3j：ex2295_010300.bi 中 family 9 kind 1 / 0x39 源的静态否证

- 2026-12-24 · 分支 m3/mcu-0x39-source · worktree ../z502-c103-m3-3j · 基线 main d61281b
- 纯静态：未启动 QEMU，未改 qemu/ 与 project/roadmap.json；输入 ex2295_010300.bi 524,288 B，base 0x08000000，sha256 ade9b131…e048a

## 1 结论

| 项 | 结论 |
|---|---|
| ex2295 中「构造并发送 family 9 kind 1」的 MCU 函数 | 全图未找到（0 处）。无任何帧构造把 byte[0]=9 当 family；无 16B kind1 payload 打包常量 |
| 能写 0x39 的 MCU 引脚/TIM/ADC 条件 | 无。0x39 整条链在 eg2295（M3-3g/3h），ex2295 不参与 |
| 精确 QEMU STM32 硬件条件 | 不存在：改任何引脚/定时器/ADC 位都消不掉 0x39。不要改 STM32 侧，回 EG-side record id 0xa 的输入源头 |

## 2 已核实的 ex2295 帧链路（全图仅此两条，与 family 9 无关）

| 项 | 地址 / 指令 |
|---|---|
| RX task | 0x8031dc4：0x8031ddc 读 [0x2001a0c0+0x4e]（0x2001a10e）256B → 0x8031e56 bl 0x8031a64 校验 sum==0xff → 0x8031e6c ldr r3,[0x2001a0c0+0x10]; 0x8031e72 r0=0x42020001; r1=0x2001a10e; 0x8031e74 blx r3 |
| RX 回调 setter | 0x8031ca4: str r0,[0x2001a0c0+0x10]; bx lr（thunk 0x80323c8） |
| TX builder | 0x8032240：从 0x2001a328 队列收 16B 消息；0x803229c memset 0x2001a332 256B；0x80322a6 循环累加 0xff 字节 → 0x80322ba strb (0xff-sum) 到 [0x2001a431]；0x80322e6 memcpy 256B→0x2001a444；0x80322fa 把 [0x2001a2d8+0x20] 端口写 0x40013c14(EXTICR4, EXTI4) |
| 校验函数 | 0x8031a64：len [2:3] 对 [0xfc] nibble 乘积、sum 0xff；返 0x2ee1/2ee2/2ee3 日志码 |

## 3 搜索覆盖（可复跑）

- Thumb 线性扫描（capstone CS_ARCH_ARM, CS_MODE_THUMB，2B 步进，全 524,288 B）：`cmp #9` 28 处（0x8000e7a…0x8051f00，逐处=状态号/枚举上限，无一是帧 family）；`movs #9` 39 处（0x8001b22…0x8049f4a，逐处=状态号）；无 `ldrb [buf] == 9` 型 family 分发。
- 32-bit 字面量 0x39 仅 2 处：0x804f0b0、0x8050b20，均为 0x28..0x49 / 0x26..0x3a 的升序 id 表项，非错误码表。
- 0x39 立即数 17 处（0x8001582…0x8051676）逐处上下文：无一处把 0x39 当状态写入 payload。
- 无包「family=9+len=16」的 32-bit 打包常量（过滤 w&0xff==9 且 [2:3]∈{16,240} → 0 处）；无 9/f0 对。
- tbb 跳表 77 处已枚举：无 9 项 family 分发表；`ldrb [buf] == 9` 型判断 0 处。
- 0x2001a0c0 的全部代码引用 13 处、0x2001a2d8 的全部引用 16 处已过完 → 仅 RX/TX 两链路，无 family 分支。

## 4 与 M3-3g / M3-3h 对照（同一结论）

- M3-3h 原文：0x03030011 是 EG ErrorInformationService record id 0xa 的 selector byte==1 直发的内部消息，**不是 MCU 帧**；payload=*(u32*)[x0+8]。
- M3-3g：0x39 唯一写点 0x40F158E0 来自 message 0x03030001（0x41145248 w20 bit0）→ [0xA03CDC6C8]。全在 EG。
- 因而工单里的「0x03030011 = MCU SPI family 9 kind 1」只是类比：z63 donor 的 0x0303xxxx 也是 EG 事件码（donor 注：「family 9 完成」「family 9 message 3」），不是 SPI 帧。
- 下一步：回 EG 追 0x411458f8 的入参 x0 是谁按 byte==1 填的（ErrorInformationService record id 0xa 的写者）；不要在 STM32 侧找 family 9。

置信：以上为全量静态直证 + 全覆盖否证（枚举数字可复跑）；未运行 QEMU。