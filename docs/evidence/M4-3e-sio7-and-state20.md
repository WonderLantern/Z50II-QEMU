# M4-3e · 0x40C14C6C (SIO 7) 外设身份 · state-code 0x20 来源 · [43] 消息 ID（纯静态）

- 2026-12-25 · 分支 m4/sio7-and-state20-static · worktree ../z502-c103-m4-3e · 基线 main 5f33b3f · 纯静态只读（未启 QEMU；未改 qemu/、tools/、tests/、project/roadmap.json）
- 输入 eg2295_0103d0.bi 80,017,781 B（base 0x40160000，sha256 824b1cfb…）· 单脚本 .local/m4-3e/batch_m4_3e.py → .local/m4-3e/batch_m4_3e.out（0.227 s <5 s，32 CHECK ALL PASS）
- 窗口 0x40C14B04..0x40C15120（1564 B）· 0x40F978F8..0x40F97B7C · 0x40F9EDA0..0x40F9F004 · 0x40F75054..0x40F75200（428 B）· 0x40F7672C..0x40F76780；未全 80 MB 线性反汇编

## Q1 · 0x40C14C6C = SIO 7（0x0E700000 + idx*0x100）DMA 发起状态机 → BVRPRO（机身 VR 单元）
| 项 | 证据 |
| --- | --- |
| 所在函数 | 0x40C14B04（sub sp,sp,#0x50；0x40C14B08 stp x25,x24）· state-0 块入口 0x40C14BFC |
| SIO 实例 | 0x40C14B24 movk x23,#0xe70,lsl16 → x23=0x0E700000；0x40C14B28 ldr w9,[x19,#8]；0x40C14B34 add x8,x23,x9,lsl #8 ⇒ 0x0E700000+idx*0x100（idx=7→0x0E700700）|
| 0x40C14C6C | str w8,[x10,#0x3c]；其前 0x40C14C68 orr w8,w8,#1 ⇒ +0x3c |= 1（SIO enable）|
| DMA 模式 | 0x40C14C58/5C/60 ldr w8,[x10,#0xc] / orr #0x400 / str ⇒ +0x0c bit10=DMA；0x40C14C54 先写 [x10,#0x4c]（RX 阈值）；0x40C14C80..8C +0x64 |=1 start（+0x0c bit5=0 才走）|
| 调用者 | 0x40CA67CC / 0x40CA689C / 0x40CA6A48 / 0x40CA6A9C（同 0xE8 步长 SIO ctx 表 0x0A02813938）|
| 身份 | z63-qemu 同位 nikon-z63-hdmac.h:15-28 注释：SIO 7 只接 BVRPRO（task 41, body VR）DMA 通道；本固件 0x44C8CDF9 服务名表有 "BVRPRO" ⇒ BVRPRO |
| 是否要特定回包 | 否：全函数对被读回的数据字无立即数比较，只轮询状态位（0x40C14C7C tbnz w9,#5→0x40C14F80 abort；0x40C14CEC tbnz w8,#8；0x40C14C9C/C10 +0x3c bit0 自旋）⇒ 只须持续 clocking（sio-sink=9:8:7），不需特定回复字节 |

## Q2 · state-code 0x20 来源 = 状态机对象字段 [x0+0x10]（非参数/表），由 state 0x10 臂写回
| 项 | 证据 |
| --- | --- |
| 字段读 | 0x40F97908 ldr w8,[x0,#0x10]（selector 1）· 0x40F9EDAC ldr w8,[x0,#0x10]（selector 2）；先 0x40F978F8/0x40F9EDA0 ldr w9,[x0,#0x20]; cmp #4 → ret |
| 0x20 读臂 | 0x40F979F4 cmp w8,#0x20 → b.eq 0x40F97B44（x9=0x40F994A8, w8=0x400）· 0x40F9EDC8 cmp → 0x40F9EF2C（x9=0x40F9F14C, w8=8）|
| 写处 | 0x40F97B70 str w8,[x0,#0x10]; 0x40F97B74 str x9,[x0,#0x18] · 0x40F9EFFC / 0x40F9F000（同形）|
| 进入 0x20 唯一臂 | state 0x10：0x40F979F0 b.eq→0x40F97B2C（x9=0x40F99428；0x40F97B38 w8=0x20）· 0x40F9EDC4 b.eq→0x40F9EFD0（x9=0x40F9F38C；0x40F9EFDC w8=0x20）|
| 事件 | 无外设/中断条件：前态 0x10 的 handler（0x40F99428 / 0x40F9F38C）跑完后 selector 重入即中 0x20；初值 0 由 0x40F974D8 str wzr,[x19,#0x10] 写（0x40F9739C 内）|

## Q3 · 0x44C8EDC0[43]=0x40F7672C ↔ header 43 项窗口：w0 = 0x040D002B
| 项 | 证据 |
| --- | --- |
| header 窗口 | 0x40F75098 mov w8,#-0x40d0001；0x40F7509C add w8,w0,w8；0x40F750A0 cmp w8,#0x2a（43 项）→0x40F750A8 跳表 0x0A02AEFA8（0x40F750B8 ldr x8,[x9,x8,lsl#3]；0x40F750BC br x8）|
| 算式 | index = w0 − 0x040D0001（0..0x2a，共 43 槽）；第 43 项（index 0x2a）⇒ w0 = 0x040D002B |
| 表核 | 0x44C8EDC0+43*8 的 8B 值 = 0x40F7672C；0x44C8EDC0 起 313 个块指针（tbl[312]=0x40F7D518，tbl[313]=0x40F85B40 转下一表）· 0x040D002C 越界→0x40F750A4 b.hi→0x40F756B0→default |
| 注 | 0x0A02AE 跳表在 RAM 无静态初值 ⇒ 此为唯一 43 项窗口 + tbl[43] 的 1-based 43rd 对应；0x44C8EDC0 全表 313 项非 w0 直接索引 |

## 复算
- python .local/m4-3e/batch_m4_3e.py → .local/m4-3e/batch_m4_3e.out（0.227 s <5 s，32 CHECK ALL PASS）；文中地址/立即数/跳转目标均已断言。
