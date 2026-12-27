# M4-5g · C1.03 0x150C0210 bit5 (0x20) ISR 入口、GIC INTID 与屏蔽条件（纯静态）

- 2026-12-25 · 分支 m4/150c-bit5-isr-static · worktree ../z502-c103-m4-5g · 基线 main 85f225e · 纯静态只读（未启 QEMU；未改 qemu/、tools/、tests/、project/roadmap.json）
- 输入 eg2295_0103d0.bi 80,017,781 B（base 0x40160000，sha256 824b1cfbaca58e29…）· 单脚本 .local/m4-5g/batch_m4_5g.py → .local/m4-5g/batch_m4_5g.out（0.44 s，36/36 CHECK PASS，整进程 0.76 s < 5 s）
- 方法：numpy 4-byte 向量筛 wide-move imm16=0x150c 11 候选（hw=1 4 条，无 64 位 lsl16；另 5 条 sf=1/hw=0 为 mov x,#0x150c）；0x20c/0x210/0x204/0x21c imm12 解码 + BL 目标向量筛；只对 ≤1 KB 窗口 capstone 反汇编，无全 80 MB 线性反汇编。

## §1 ISR 入口 × GIC INTID

| 项 | 值 | 证据 |
| --- | --- | --- |
| GIC INTID | 0x106 (262)，SPI 0xE6 (230) | 0x40c1fce0 `mov w0, #0x106` → 0x40c1fcec `bl 0x40c00710`；同块 0x106→0x40c1fd64, 0x107→0x40c1fea0, 0x108→0x40c1ff10, 0x109→0x40c1ff9c, 0x10a→0x40c2000c |
| 注册块 / 上下文 | 0x40c1fcb4 · ctx 0x0a280d6a8 | 0x40c1fcc8 w0=0x1a0 → 0x40c1fcd0 bl 0x40c001cc；0x40c00710 槽={INTID,ctx,handler}（0x40c1fce8 x1=x19, 0x40c1fcd4 x2=0x40c1fd64） |
| ISR 入口 | **0x40c1fd64** | 0x40c1fd94 `ldr x8, [x19, #8]`（150c 块基址）→ 0x40c1fd98/9c/a4 读 +0x204/+0x210/+0x21c |

- 与 Z6III/Zf 同号：zf-qemu `nikon-z63-z9lab.c:21823` `qdev_get_gpio_in(gic, 0x106 - 32)`（engine150c_irq），C1.03 注册号一致。

## §2 0x150c0210 bit5 (0x20) 处理路径（0x40c1fd64 ISR）

| 地址 | 指令 | 含义 |
| --- | --- | --- |
| 0x40c1fd98 / 0x40c1fd9c / 0x40c1fda4 | `ldr w10,[x8,#0x204]` / `ldr w11,[x8,#0x210]` / `ldr w9,[x8,#0x21c]` | 读三组状态字，sp 快照 (sp+0/+4/+8) |
| 0x40c1fdac / 0x40c1fdb8 / 0x40c1fdc0 | `str w10,[x8,#0x204]` / `str w11,[x8,#0x210]` / `str w9,[x8,#0x21c]` | **立即原值写回 = W1C 清全部位（含 0x210 bit5），无条件、无分支可跳过** |
| 0x40c1fdbc / 0x40c1fdc4 | `tst w9, 0x7efdc00` / `b.eq 0x40c1fe78` | 只对 0x21c 的 stop-cause 位决定是否走 0x40c1fdc8..0x40c1fe74 解码（与 bit5 无关） |
| 0x40c1fe78..0x40c1fe8c | `ldr x8,[x19,#0x10]`; w0=0x41030001; x1=sp; `blr x8` | 清完后回调：事件 0x41030001 + `{0x204,0x210,0x21c}` 快照 |
| 0x40caead4（0x40cae86c reg idx0→0x40c200b4） | `ldr w20,[x19,#4]`(=0x210) → `tst w8,0x1492a124` → w20=`[0x0a302ec08]`&w8 → 0x40caece8 `tbnz w20,#5,0x40caef14` | 0x41030001 消费者：bit5→0x40caef14 `w0=0x200000` → `bl 0x40cb0eac` / `bl 0x40d309b4(0x0a302cb60,0x200000)` |

## §3 0x150c020c bit5 屏蔽 / 停止 W1C 0x20 的条件

- 150c 驱动区 0x20c 写点：配置写 0x40c0b94c(低4位)/0x40c14128(全字,x1[8])/0x40c1c00c(低2位,x1[6])/0x40c1c390(13位,x1[0x3a])/0x40c29584(仅[31:24] bfi)；运行时按位增删只有 **0x40c206ac**(ctx, w1 bit0 1=OR/0=BIC, x2=16-word mask): `[x2+4]`→0x20c，OR `str w1,[x8,#0x20c]`@0x40c2070c，BIC@0x40c207c8。3 个 BL caller：0x40caf5d0(w1=1 初装; 静态 mask 0x240000, bit5=0)、0x40cafb00(=0x40caf908 尾,w1=入参&1)、0x40cb0d98(w1=0 但 x2[1]=0→不动 0x20c)。
- 唯一能 BIC 0x20c bit5 的路径 = **0x40caf908 的 w1=0 支**：x0 五 dword 的 OR=w9，`w9 bit3`→`orr w10,w10,#0x20`→[sp+4]→0x20c bit5（0x40caf9d8 tbz w9,#3 / 0x40caf9dc；0x40caf9d0 w9 bit6→#4）; 5 caller 中 w1=1=0x40caf8e0/0x40cafd40/0x40cb0878，w1=0=**0x40cafe20**（0x40cafc50 收尾）/ **0x40cb0afc**（状态机退支）。
- 0x40c1fd64 内读写序列无条件执行：无任何分支可达前跳过 `str w11,[x8,#0x210]`。故「停止 W1C 0x20」只能=上述 BIC 清 0x20c bit5 → engine150c_irq 失电平 → INTID 0x106 不再触发（或 GIC 级屏蔽）；无单独 bit5 屏蔽位，不存在按位跳 W1C 的支路。

## §4 其它状态/清除偏移

- 同 ISR 还读+原值写回 0x150c0204 与 0x150c021c（配 0x150c0200 / 0x150c0218 掩码，zf 模型 engine150c_stop_irq_update 三组同构）；0x150c0210 组 bit5 即 statistics_pending=0x20（M4-5d）。
- C1.03 ISR 只碰 0x204/0x210/0x21c：全窗口无 0x208/0x214/0x220 引用（zf 模型的 raw/unmasked 别名不用）；0x150c0214 仅出现在 config writer 0x40c0ed1c..0x40c0ed28，非状态读。