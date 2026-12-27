# M4-1n · bit 92 两条清零源头 × [0x2001B230+0x1C] 精确引脚（纯静态）

- 2026-12-24 · 分支 m4/bit92-and-pin1c · worktree ../z502-c103-m4-1n · 基线 main bd541bf · 纯静态（未启动 QEMU；未改 qemu/、tools/、project/roadmap.json）
- 输入 eg2295_0103d0.bi 80,017,781 B（base 0x40160000，sha256 824b1cfb…）· ex2295_010300.bi 524,288 B（base 0x08000000，sha256 ade9b131…）· ex-static-init-2000d000.bin 6,868 B（RAM 0x2000d000，sha256 6355ce19…）
- 单批脚本 .local/m4-1n/batch_m4_1n.py → .local/m4-1n/batch_m4_1n.out（214 行，S1/S2 asserts OK）；EG data VA→file offset = VA−0x9FDFB2000

## §1 bit 92 两条清零源头

- 0x0A03F548B0 全图 mov/movk 地址构建块 5 个（10 条命中，无 8 B 字面量）：0x40FFD00C → 0x40FFD018 ldr w8,[x8]（clrA92 路① 前置 cmp #2）；0x41002238 → 0x41002268 str w20,[x9]（唯一写）；0x4100250C → 0x4100251C ldr w24,[x21]；0x41003F54 → 0x41003F5C ldr w20,[x8]（getter）；0x4100AE6C → 0x4100AE74 ldr w9,[x9]（cmp #4）。除 0x41002268 外全为只读。
- 唯一写函数 0x41002228(w0=event)：w19=[0x0A03F548B0] → x10=0x0A02AE6204+w19*0x24 → w20=[x10+w0*4] → 0x41002268 str w20,[x9]（无条件）→ w20≠w19 打 0x410108cc(0x1e,w19,w20,w0)；w20>6 走 0x4100e2d8(0xa,0x1942)。
- 表 0x0A02AE6204 = 7 状态 × 9 事件（u32）：0=[1,0,0,0,0,0,0,0,0] 1=[1,2,5,1,1,4,6,1,1] 2=[2,2,5,3,1,4,6,2,2] 3=[3,3,1,3,3,4,6,3,3] 4=[4,4,6,4,4,4,6,4,4] 5=[5,5,5,5,5,6,6,5,5] 6=[6,6,6,1,1,6,6,1,0]；次态跳表 0x0A02AE5FE8[0..7]=0x410022a8/0x410022d0/0x410022a8/0x410022a8/0x410022a8/0x410022a8/0x41002300/0x41002bd0。
- 进入 state 2 的 <state,event> 唯一非自环=(1,1)（自环 (2,0)(2,1)(2,7)(2,8)）⇒ 写成 2 = 0x41002228 在 state==1 时以 w0=1 调用：仅 0x41004858（函数 0x410046F4 尾）/ 0x41004C4C（0x410048F4）/ 0x4100750C（0x41006D50）。state 初值 0：w0=0 的 4 点 0x41001F64/0x41006348/0x410070E0/0x41007CB0 可把 0→1（row0[0]=1）再 1→2。
- 15 个 bl 0x41002228 调用点的 w0：0x40FFB46C:6 0x40FFB89C:2 0x40FFB9A8:5 0x41001F64:0 0x41002520:8 0x4100266C:5 0x41002AB0:6 0x41004858:1 0x41004C4C:1 0x41006348:0 0x410070E0:0 0x4100750C:1 0x41007A10:8 0x41007CB0:0 0x4100A4EC:7。
- 语义：x3=0x0A02AE6BF1 字符串 = "FrontEndService.c"（本路 x3 同址，0x40FFD04C/0x40FFE02C）⇒ 0x0A03F548B0 是 FrontEndService 的 7 态软件状态机状态字（非 GPIO/TIM/ADC 寄存器）；2 = state1 经 event1 的下一态。
- 0x40D73888(0x3e7)：0x40D73888 是字节状态表 getter。0x40d711b8(8,7) 真→ldrb [0x0A035B2E98+w19]，假→ldrb [0x40d6f0b0(8)+w19]（另一 bank）。表 0x0A035B2E98，0x1fffc B（131068 项）；0x40D739A4 以 memcpy(0x0A035B2E98,0x43E8254A,0x1fffc) 装初值，index 0x3e7 初值 = 0。
- 写表唯一入口 0x40D73900：w9=w0(index) w8=w1(value) → 0x40D73924 strb w8,[x10=0x0A035B2E98,w9,uxtw] → 0x40d6f464。14 个直接分支（13 bl + 1 b 尾 0x40829928）w0 全为 {0x4d5×2,0x41c,0x351×2,0x417,0x41b,0x11e×5,0x426,0x290}，无 0x3e7 ⇒ 全图静态没有把 0x3e7 置 1 的直接写者；0x40D73888 的 11 个 bl w0=0x3e7 读点（0x408607bc/0x40e968e0/0x40f1fd14/0x40f3eac8/0x40f57e5c/0x40f5b388/0x40f5f24c/0x40f878d4/0x40ffa8c0/0x40ffe01c/0x41001e4c）全为条件判 ==1。

## §2 [0x2001B230+0x1C] 精确引脚

- 0x08032B0C ldr r4,[pc,#0x100] → 字 @0x08032C10 = 0x2001B230（r4）。0x08032B48 movs r0,#0x68 → 0x08032B4A bl 0x080404D0 → 0x08032B4E bl 0x08021134 → 0x08032B52 str r0,[r4,#0x1c]。
- 0x080404D0：ldr r1,[pc,#8]→0x2000EFCC；ldr r1,[r1]；ldrh.w r0,[r1,r0,lsl #1]（u16 索引表）。0x08021134：ldr r1,[pc,#4]→0x2000EAD4；ldr.w r0,[r1,r0,lsl #2]（pin 对象指针数组）。
- 0x08021160 注册写 [0x2000EAD4+idx*4]=ptr：0x080403E0 ldr r1,=0x2000E48C → idx=0x67 写；0x080403E8 同 r1 adds #0x10=0x2000E49C → 0x080403EA movs r0,#0x68 → bl ⇒ [0x2000EAD4+0x68*4]=0x2000E49C。
- 0x2000E49C 16 B pin 对象（ex-static-init-2000d000.bin @0x149C）：id=0x68，nameptr=0x2000F61A，GPIO_base=0x40021800，mask=0x100。port_idx=(0x40021800−0x40020000)/0x400=6→G，bit=8 → name_str "PG8"；id=0x68=(6<<4)|8 ✓，mask=0x100=1<<8 ✓。114 个 plausible pin 对象中 id==0x68 唯一命中。
- 结论：0x08032B52 写入 [0x2001B230+0x1C] 的 pin = PG8（GPIOG pin8，bit mask 0x100）；0x080331C8 的 EXTI line8 掩码 0x100 同值、SYSCFG_EXTICR3 nibble=6 与 M3-4c 实测 0x00000006 一致。早期 M3-3a 的「0x68 PG7」为误标；M3-4b EXTICR3=0 是 IMR/RTSR=0 的未配置快照。