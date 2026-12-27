# M4-2a 静态核对：C1.03 TENC/TDEC 的 MMIO 基址、INTID 与参考差异

- 2026-12-23 · 分支 m4/tenc-he-spec · 基线 main db6be1e · 纯静态，未启动 QEMU、未改 qemu/
- 输入：eg2295_0103d0.bi（80,017,781 B，base 0x40160000）；对照 ../zf-qemu/qemu/hw/arm/nikon-z63-tenc.h / nikon-z63-tdec.h
- 工单写的 ../zf-qemu/.../nikon-z9-tenc.h / nikon-z9-tdec.h 不存在（z8-qemu 也无同名头）；实际同款 Z6III 头为 z63 命名，以下按它比。
- 交叉 ../z502-c102-qemu/plugins/z502-precapture-c103/symbols/z50ii-c103.json：无 TENC/TDEC 的 MMIO/INTID 符号（仅有 TDEC 软件数据流符号）。

## 1 描述符 / 基址 / INTID（EG 反汇编）

| 块 | 描述符 | id | W1 基址 | W2 基址 | init | handler | INTID |
|---|---|---:|---|---|---|---|---:|
| TENC | 0x0a02da0a98 | 0x1fb | 0x152c0000 | 0x15ac0000 | 0x40c30e50 | 0x40c30ee0 | 0x10b |
| TDEC | 0x0a02da0a70 | 0x1fa | 0x15300000 | 0x15b00000 | 0x40c30664 | 0x40c306f4 | 0x10c |

- TENC：0x40c30e5c movk x8,#0x152c → 0x152c0000；0x40c30e6c 0x15ac；0x40c30e90 w0=#0x1fb；0x40c30ed0 w0=#0x10b，x2=0x40c30ee0；0x40c30edc b 0x40c00710。
- TDEC：0x40c30670 #0x1530；0x40c30680 #0x15b0；0x40c306a4 w0=#0x1fa；0x40c306e4 w0=#0x10c，x2=0x40c306f4；0x40c306f0 b 0x40c00710。
- 描述符三字段：+0 u32 id，+8 u64 W1，+0x10 u64 W2；固件无 size 字段，4 窗口各 0x1000 沿用 z63 的 Z63_*_SIZE 常量。
- 旁证：0x14e8b00 的 64×0x20 中断名表第 0x13/0x14 项 = TENC/TDEC。

## 2 与 z63 头的同异

| 项 | z63-tenc.h / z63-tdec.h | C1.03 | 判定 |
|---|---|---|---|
| TENC W1/W2 基址 | 0x152c0000 / 0x15ac0000 | 同 | 同 |
| TDEC W1/W2 基址 | 0x15300000 / 0x15b00000 | 同 | 同 |
| id | 0x1fb / 0x1fa | 同 | 同 |
| INTID | 0x10b / 0x10c | 同 | 同 |
| 完成位 | handler 读 +0x1c 写回，status&0x700 | 同（0x40c30ee0 / 0x40c306f4） | 同 |
| 触发 | start W2+0x38=1→+0x404=1→+0x14=1→+0x404=0→+0x8 0→1 | 同（0x40c310c4） | 同 |
| 偏移白名单 | TENC 99 项 / TENC2 15 项 | TENC 多 4+5 项 | 不同，非完全同构 |

- TENC 多出（z63 TENC 无、z63 TDEC/TDEC2 也有）：W1 +0x400、+0x414、+0x554、+0x558；W2 +0x58、+0x84、+0x100、+0x11c、+0x120。其余 99/99、15/15 全同。
- 代码级：C1.03 TENC 与 C1.02 同地址块 0x40c30b5c..0x40c312bc 逐字节 12 B 差（6 对数据指针 0x0a02d9→0x0a02da 重定位）；TDEC 0x40c30394..0x40c30a44 12 B 差（5 对数据指针 + 1 个 2 字节 bl 目标）。无语义差。
- TDEC 白名单对照（拓延扫描 0x40c30394..0x40c30bd4）：C1.03 扫到 83 项，z63 99 项中 16 项未命中（0x178/17c/278/27c/378/37c/400/414/52c/530/534/548/54c/550/554/558）、0 项多出；未命中未证为缺，仅静态扫描。
- 幅面 5600×3728 / 14-bit：z63 头无此字段可比。C1.03 TENC/TDEC 块内无 5600/3728 立即数；只有调用方配置 0x40c31388 的 [x1+4]→0x548、[x1+6]→0x54c（&0x3fff），0x554 的 4-bit 字段是位深候选（未证）。HE/HE* 档位码流头本块无字段。
- 复跑：python .local/m4-2a/verify_m4_2a.py → VERIFY PASS
