# M3-3y · 0x2001B228 发信者 × EG 0x0A03CF11D4 写入者

- 2026-12-24 · 分支 m3/last-hop-static · worktree ../z502-c103-m3-3y · 基线 main 949ea39 · 纯静态（未启动 QEMU，未改 qemu/ 与 project/roadmap.json）
- 输入 ex2295_010300.bi 524,288 B（base 0x08000000）· eg2295_0103d0.bi 80,017,781 B（base 0x40160000）· 单批脚本 .local/m3-3y/batch_m3_3y.py

## §1 0x2001B228 发信与硬件条件

- 注册：0x08032674 `bl 0x08032F60`(r0=0x0803277D)→0x08032F60 `str r1,[0x2001B228]`；`b.w 0x08032F74`(r0=0x0803279D)→`str r1,[0x2001B22C]`。两回调=0x0803277C（r0=0x02090001→r1=2；0x02090002→r1=0x10000；0x80214da→0x20019B74）与 0x0803279C。
- 唯一读 [0x2001B228] 并调用的是 thunk 0x08032F3C：`ldr r2,=0x2001B228; ldr r2,[r2]; cmp r2,#0; beq +; bx r2`；其指针 0x08032F3D 由 0x0803C854 写 [0x2001BA04+0x18]。再上一层 0x0803C10C=`ldr r2,[0x2001BA04+0x18]; … bx r2`，全图 11 个调用点。姊妹槽 [0x2001B22C] 同型：thunk 0x08032F4C←[0x2001BA04+0x1c]←0x0803C868→0x0803279C（0x0803C11C 的 7 个调用点全走它，非本路）。
- 11 个 0x0803C10C 调用点：0x02090001 = 0x803B3A6(fn 0x803B390)·0x803B5A6·0x803B5D6(fn 0x803B574)·0x803B78E·0x803B7A0(fn 0x803B73C)·0x803C16C(fn 0x803C12C)·0x803C5BC(fn 0x803C570)·0x803C63E(fn 0x803C5CC)；0x02090002 = 0x803C4E6·0x803C4F0(fn 0x803C4B4)·0x803C6A6(fn 0x803C658)。
- 上游事件：0x803BA7C `bl 0x8021488(0x2001BA30, 0x803C12D, 0x31FFF, …)` 把 0x803C12C 注册为事件对象 0x2001BA30 的 handler（mask 0x31fff）。0x803C12C 按 r4=mask 位派发：bit0→自身 0x803C16C；bit12→0x803C570；bit2→0x803C5CC；bit3→0x803C658；bit13→0x803C4B4。
- bit0 路：`bl 0x803bed4(0)==1` 才走 0x803C16C→0x02090001。0x803bed4(0) 判 0x8032c80()/0x8032c8c()（GPIOC IDR 读，0x8032c74 反相，1=低）==0x8050bac[0:2]=(0,0) ⇒ **PC9=1 且 PC11=1（双高）**；否则 0x803C172 发 status=6 另一条（0x803C11C 路）。
- 次级闸门：0x803C570 需 [0x2001BA04+4]==10 且 [+3]==1→0x803C5BC；0x803C5CC 先把 [0x2001BA06] 拷到 [+4]，state==9→0x803C63E；0x803C658 state∈{1..9,11}→0x803C6A6；0x803C4B4 state∈{1..8,10,11} 且 sub∈{0xf,0x11}→0x803C4E6/0x803C4F0。八函数共同判据同 0x803B390：code=0x8050bc2[state]（5–8→2，10→3，其余0）→0x803bed4(code) 比 0x8050bac[code] 的 (PC9,PC11) 对→1 才发。
- 硬件结论：全链无 TIM/ADC/DMA/EXTI 寄存器；唯一外设条件=GPIOC IDR PC9(0x200)/PC11(0x800)（0x8032c80/0x8032c8c→0x804374c）。其余全为 0x2001BA30 软件事件位 + [0x2001BA04+4] 状态机 state/sub。

## §2 0x0A03CF11D4 写入者与 w20=3 分支

- 全图只有 6 处 movz/movk 构造 0x0A03CF11D4：4 写+2 读。写均为 `strb w9,[x8]`：0x40FA36C8(fn 0x40FA3450)·0x40FA38A8(fn 0x40FA37C4)·0x40FA3B74(fn 0x40FA3AAC)·0x40FA3D3C(fn 0x40FA3C74)。
- 四块同型：w0=bl 0x40FA2CB8(0x0A03CF1140,0x0A03CF1168)（逐字 `tst` 两 bitset，命中→1）；w9=(w0^1)&1；仅当与旧 ldrb 不同才写 ⇒ **w0==0（bitset 无交集）→写 1，w0!=0→写 0**；相等则不写。非镜头/卡/capture index/对焦/快门/MCU 帧。
- 只读：0x40FA39A4（ldrb w0,[x8]; ret；3 调用 0x40FA5BA0/0x40FA6F70/0x40FAD614）·0x40FA455C 内 0x40FA45A0 ldrb w8,[x8]; cbnz。
- 0x0A02AE3280 9 项：0→40FA7248 1→40FA72AC 2→40FA72F8 3→40FA734C 4→40FA73AC 5→40FA7424 6→40FA74C0 7→40FA74C8 8→40FA74D0。
- 0x0A02AE3280[3]=0x40FA734C 前 40 条（全 40 行见 spec §2.4）：#1 mov x9,#0x1474 · #2 ldr w20,[x22] · #8 mov w8,#3 · #11 cmp w20,#4 · #12 str w8,[x22] · #13/14 str wzr,[x9]/[x10] · #15 b.ne 0x40FA74DC · #16-20 mov x8,#0x12d0…ldrb w8,[x8] · #21 cbz →0x40FA7B94 · #22 ldr w0,[x23] · #23 bl 0x40FAE230 · #24 b 0x40FA7B94 · #25-35 T4[4] 序（cmp w19,#4…）· #36-40 ldr w8,[x22]…。
- 判定：**0x0A02AE3280[3] 不是真正发起拍摄/放行的分支**：它只把 [0x0A03CF13E0]=3、清 0x1474/0x1478；旧态≠4→0x40FA74DC（0x40fa0e18(1)→0x40e9bd98→写 0x1400 的长前置链）；旧态==4 只查 [0x0A03CF12D0]→bl 0x40FAE230。首 40 条无 capture-sync/D980 请求。
- [0..8] 其余项：0→state←0 · 1→state←1 · 2→state←2 · 4→state←4 · 5→state←5 · 6/7/8→state←6/7/8 —— **逐项核对 9 项全部只是 [0x0A03CF13E0] 状态赋值/前置检查跳板，没有任何一项直接调用 capture-sync 或 D980 发起拍摄**（0x40FA7254 后的 T4[0] 长块、T4[3] 0x40FA74DC 长块同属前置门）。

- 复跑：`python .local/m3-3y/batch_m3_3y.py`（report 档）。全部结论为静态直证；未启动 QEMU。
