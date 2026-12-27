# M4-1z · [base+0x590]+0x24E0 非零写者、0x40F58EC0 调用者与 bit14 消息 ID（纯静态）

- 2026-12-25 · 分支 m4/offset-24e0-and-bit14-static · worktree ../z502-c103-m4-1z · 基线 main e9fdce9 · 纯静态（未启 QEMU；未改 qemu/、tools/、tests/、project/roadmap.json）
- 输入 eg2295_0103d0.bi 80,017,781 B（base 0x40160000，sha256 824b1cfb…）· 单批脚本 .local/m4-1z/batch_m4_1z.py → .local/m4-1z/batch_m4_1z.out（1.46 s，<5 s，ASSERT OK）

## Q1 · 谁把 [base+0x590]+0x24E0 写为非 0
| 项 | 证据 |
| --- | --- |
| 非零写者（唯一） | 0x40E9579C 内三条 strb：0x40E96794 strb w8,[x19,x11]（w11=0x24e0）、0x40E9679C strb w10,[x19,x13]（0x24e1）、0x40E967A4 strb w9,[x19,x12]（0x24e2） |
| 入口 | 0x40F59318 bl 0x40E9579C（0x40F58EC0 内）：0x40F59308 mov x1,x21；x21=0x40F58F40 str x21,[x19,#0x590]=[x19+0x590]；x0=sp+0x68 |
| 值 | 0x40E966D0 ldrb w8,[x21,#0x18]→[0x24E0]；0x40E966D4 ldr w9,[x21,#8]；0x40E966C8 ldr w11,[x21,#0xb4]；w10: 0x40E966F0 [x20,#0x44]==1 或 0x40E96748 [x20,#0x48]==1∧w9∈{0xb,0xc}；w9=(w9≠2∧w8==0∧w9≠0x11) |
| 触发 | 0x40F58EC0 的 S 构造路径走到子对象初始化尾段，x1=x21=[x19+0x590]；[x21+0x18]!=0 → 0x24E0 非0（w8=0 时 cbnz 落 0x40E96764 且 w10=0）。纯软件参块字段，无 GPIO/MMIO |
| 清零写者 | 0x40F51328 strh wzr,[x8,x9]（0x40F51318 读 [x19+0x590]）；0x40F559CC strh wzr,[x8,x9]+0x40F559D0 strb wzr,[x8,x10]（0x40F559B4）— 只写 0 |
| 全图 0x24E0 | 36 处 movz #0x24E0（w32 25/w64 11）；除上表写者均为 ldrb/ldrh 读（含 0x40F59A08→0x40F59A14 源读、0x40FFBC08）；无其它非零 store |

## Q2 · 谁调用 0x40F58EC0
- 0x40F58EC0 是函数体中段；真入口 0x40F58EA8（stp x28,x27,[sp,#-0x60]!）。全图 BL/B 扫：bl 0x40F58EA8 唯一 0x40F58A48（0x40F55CAC 的 0x40F58A1C 块尾）；bl 0x40F58EC0=0；8/4 字节指针/vtable 项=0（EG/li/ex）。
- 触发：0x40F55CAC 状态机位图链，不是 w0 消息 switch：w28=[0x0A03CE2F10]|w27 → bics 链 0x84401→0x10002→0xB4C04→0x2008→0xB010→0x14020→0x800240 → 0x40F58990 bl 0x40F3F158(0x40) → [0x0A0292F4CC]!=1 → 0x40F58A1C → 0x40F58A48 bl 0x40F58EA8。0x40F55CAC 有 21 个 BL/B 调用方（w0 是位图/事件码，如 0x40F3CC0C w0=1）。
- 旁证：0x40FFA658 用 0x41080920 把 0x40FFF710 注册到 8 个 handler 槽 w0={0,3,7,8,0x10,0x11,0x12,0x13}（0x40FFA6B4..0x40FFA710）；与 0x40F58EC0 调用者无关。

## Q3 · 0x40FFE3A8 这段的 3 个 bit14 位：精确 w0 消息 ID
| 站点 | w0 消息 ID | 入口 |
| --- | --- | --- |
| 0x40FFF88C | 0x04220005 | 0x40FFF710 子分发 table 0x44C93E18[4]→0x40FFF83C（w0=0x4220001+4）；块首 0x40FFF83C |
| 0x40FFF980 | 0x04220005 | 同上块 0x40FFF85C b.ne→0x40FFF94C→0x40FFF964→0x40FFF968 |
| 0x40FFFAC8 | 无（非 w0 消息） | 函数 0x40FFFA80：0x40FFC6C4 x1=0x40FFFA80 → 0x40FFC6F0 bl 0x40D30504 注册（x0=0x0A03F54790）；0x40FFE3A8 CFG 不可达 |
- 反证：0x40FFE3A8 的 w0 top-switch（0x40FFE548 cmp w0,#0x411000A→0x40FFE558）走到的闭包止于 0x40FFF708（回 0x40FFF560 loop），不含 0x40FFF83C；208/303 块可达集不含三点。0x40FFF710 由 0x40FFA658 事件 handler 注册，不是 0x40FFE3A8 的 message。
- 三个点都置 bit14：0x40FFF888/0x40FFF97C/0x40FFFAC0 mov w1,#0x4000 → bl/b 0x40C002A0(0x0A03F546B0,0x4000)；0x40FFFAC8 是 0x40FFFA80 的 b。

## [0x0A03F55AA0+0x10] 写者
- 唯一：0x40C7A890 的 count++：0x40C7A8D0 ldr w8,[x20,#0x10] → 0x40C7A8D8 add w8,w8,#1 → 0x40C7A8DC str w8,[x20,#0x10]，x20=0x0A03F55AA0。
- 唯一调用点（x0=0x0A03F55AA0）：0x41007DFC bl 0x40C7A890，0x41007CD4 内（0x41007DEC mov x0,#0x5aa0）；前置 0x41007DB4..C4 读 [obj+0x590]+0x24E0==0 才走到。
- 0x0A03F55AA0 只 7 处字面量：0x40FFA7BC init（0x40C7A5DC→清 [0x10]=0）、0x40FFB0F8/0x40FFBE54/0x40FFE0F0/0x41008F8C/0x4100CC34 的 0x40C7A69C 空判 w0=([x0+0x10]==0)。

## 复算
- python .local/m4-1z/batch_m4_1z.py → .local/m4-1z/batch_m4_1z.out：1.46 s <5 s，ASSERT OK；文中地址全部断言。
