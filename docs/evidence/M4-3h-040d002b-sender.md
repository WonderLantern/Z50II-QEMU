# M4-3h · 0x040D002B 的发送者 · 0x040D0017/2B 分派核对 · 0x40F9B3EC 第二调用者（纯静态）

- 2026-12-25 · 分支 m4/msg-040d002b-sender-static · worktree ../z502-c103-m4-3h · 基线 main 8367611 · 纯静态只读（未启 QEMU；未改 qemu/、tools/、tests/、project/roadmap.json）
- 输入 eg2295_0103d0.bi 80,017,781 B（base 0x40160000，sha256 824b1cfb…）· 单脚本 .local/m4-3h/batch_m4_3h.py → .local/m4-3h/batch_m4_3h.out（0.842 s <5 s，39 CHECK ALL PASS）· 窄窗 ≤2 KB，未全 80 MB 线性反汇编

## Q1 · 0x040D002B 的构造/发送者 = 0x40F4AE2C 内 3 个 ORR-trampoline 调用点
- 全图向量扫描：4B 字面量 0x040D002B 0 处；movz #0x2b 234 处 + movk #0x40d,lsl16 7 处，无形成 0x040D002B 的 movz+movk 对（7 处只属别家 0x040D0014/15/17/18/26/27）。唯一构造口 0x40F61F10 / 0x40F61F1C：
  `mov w8,#0x40d0000; orr w0,w0,w8; br x2`（w0=0x2b → 0x040D002B）。其 129 个 BL 调用点（65+64）中按“最后一条写 w0 的指令”=mov w0,#0x2b 筛恰 3 个 → 下表 3 个发送点。

| 发送点 | 指令 | 前置条件（全为 EG RAM 0x0A03CE… 标志；无外设/中断） |
| --- | --- | --- |
| 0x40F4C6C0 | 0x40F4C6B8 mov w0,#0x2b；0x40F4C6BC mov x1,xzr；0x40F4C6C0 bl 0x40F61F1C | 入块 0x40F4C5F4..0x40F4C630（w0=0x67/0x18/0x55 的 3 个 predicate 任一真）；且 [0x0A03CE3BFD]==0、[0x0A03CE3BFE]==1、[0x0A03CE2F58]!=0 ⇒ 置 [0x0A03CE3BFD]=1 一次性发 |
| 0x40F4C720 | 0x40F4C714 mov w0,#0x2b；0x40F4C718 add x1,sp,#0x10；0x40F4C71C mov x2,x8；0x40F4C720 bl 0x40F61F10 | [0x0A03CE3AD0]==3 且 0x40F61ED0(0x2b) 取到非 0（取走 [0x0A03CE7688+0x2b*8] 槽）；槽由 0x40F47DD8 注册：0x40F47DD0 mov w0,#0x2b; ldr x1,[x19,#8]; bl 0x40F61EB8 |
| 0x40F4CD94 | 0x40F4CD8C mov w0,#0x2b；0x40F4CD90 mov x1,xzr；0x40F4CD94 bl 0x40F61F1C | [0x0A03CE3C00]==0 入 0x40F4CD20 并置 [0x0A03CE3BF4]=1；再 [0x0A03CE3BFD]==0、[0x0A03CE3BFE]==1、[0x0A03CE2F58]!=0 |

- 3 点同属 0x40F4AE2C（sub sp,#0x90；x0=ctx）；全图 BL 进它仅 0x40F4949C / 0x40F49520（0x40F489A4 函数）/ 0x40F4AE14（0x40F4ADC8 函数）。门均为 0x0A03CE… RAM 标志 ⇒ 无外设/中断，纯 EG 软件状态机。

## Q2 · 0x040D0017 vs 0x040D002B 在 0x40F75054 的分派 → M4-3e 索引差一（off-by-one）
- 窗口：0x40F75098 mov w8,#-0x40d0001; 0x40F7509C add w8,w0,w8; 0x40F750A0 cmp w8,#0x2a（0..0x2a=43 槽 ⇒ 0x040D0001..0x040D002B）; 0x40F750A8..B4 造 x9=0x0A02AE0FA8（M4-3e 写的 0x0A02AEFA8 少一位）; 0x40F750B8 ldr x8,[x9,x8,lsl#3]; 0x40F750BC br x8。RAM 跳表无静态初值。
- 唯一静态顺序块表 0x44C8EDC0（313 项）按 index=w0−0x040D0001： [42]=0x40F766A8（0x040D002B）≠0x40F7672C； [22]=0x40F77C94=公共 epilogue（0x40F77C94 ldp x29,x30,[sp,#0xc0]…0x40F77CB0 ret，18/43 槽同值）=默认空臂。
- 0x40F7672C 在 313 项中仅 [43] 一处 → 同式得 w0=0x040D002C（43>0x2a 越窗：b.hi→0x40F756B0→0x40F77C94）⇒ 不能由该窗口派发。核对结论：0x040D002B 的候选块是 [42]=0x40F766A8，不是 0x40F7672C；0x040D0017（index 22）落公共 epilogue 无动作。0x40F7672C→0x40F9739C 链路本身不变，但挂在 0x040D002B 下的 M4-3e 关联需重定（消息号未定）。

## Q3 · 0x40F9B3EC = 0x40F9739C 的第二调用者（tail b，非 BL）
- 0x40F9B3EC 是块 0x40F9B3DC 的尾 `b #0x40F9739C`，属函数 0x40F9B334（x19=0x0A03CE8470；0x40F9B34C ldr w8,[x19,#0x10]; cmp w8,#3; b.ne 0x40F9B3D0）。
- 入口门：state==3 → 0x40F9B358 w0=3,x1=0 bl 0x40F7CE80 → 0x40F9B364 bl 0x40FA437C 需 bit0=1 → 0x40F9B36C w0=0x12 bl 0x40FA1F14 → [x19,#0x10]=4(w20), [x19,#0x1c]=1 → 0x40F9B39C ldr w8,[x19]; cbz w8 → 0x40F9B3DC。
- 到 0x40F9739C 的实参：w0=3（→0x40F974FC stp w20,w8,[x19,#0x30] 的 0x30 字=3）、x1=xzr（0x40F973C0 cbz x1→0x40F973D0 bl 0x40FAae40，无 payload；0x40F974D8 置 [x19,#0x10]=0；0x40F97468 设 [x19,#8]=0x40F978F8）⇒ 同一 state 机，独立旁路。
- 上游：0x40F9B334 ← BL 0x40F93D88（0x40F93D80 函数）/ B 0x40F82BBC（0x40F82B7C，[0x0A03CE8470+0x10]==2 支）。全图 →0x40F9739C：BL 仅 0x40F76768，B 仅 0x40F9B3EC。

## 复算
- python .local/m4-3h/batch_m4_3h.py → .local/m4-3h/batch_m4_3h.out（0.842 s <5 s，39 CHECK ALL PASS）；文中地址/立即数/跳转目标均已断言。
