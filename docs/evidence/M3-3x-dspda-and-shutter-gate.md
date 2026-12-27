# M3-3x · DspDa 归零条件 × EG 0x40FA72F4 全按门控

main ead5a2b · 分支 m3/dspda-and-shutter-gate · worktree ../z502-c103-m3-3x · 纯静态（未启动 QEMU，未改 qemu/ 与 project/roadmap.json）

## §1 DspDa→0x080326A0(0x03050001) 归零条件（ex2295_010300.bi 0x080323B0..0x08032940）

- 对象 0x20019B5C：state=[+2]=0x20019B5E，counter=[+1]=0x20019B5D，index=[+5]=0x20019B61，4B 块=[+0x10]=0x20019B6C，事件对象=+0x18=0x20019B74；0x08032650→0x8021488(r0=0x20019B74,r1=0x080326C1,r2=0x10011033) 注册 0x080326C0 分派器（bit0/1/4/5/12/16/28）。
- 事件 0x10：0x080326E6 lsls r0,r4,#0x1b 测 bit4 → 0x080326EA 读 state → 仅 state==0 才 bl 0x08032510。
- 0x08032510：校验 4B 块（byte0∈{0,1,2,3,0x10,0x11,0x50,0x51,0xa0,0xa1,0xf1,0xf4}；byte1∈{0,3}；byte2∈{0,1,2}）→ 0x0803296E 用 byte0 得到表 0x08050170 的索引写 [0x20019B61]（byte0=0→索引1）→ [0x20019B5D]=0，[0x20019B5E]=2（state=2）。
- 之后必须依次拿到三个事件位（全是软件事件，无 GPIO/TIM/ADC/EXTI/SPI 条件）：
  ① bit1 0x2 → 0x08032720(state2→0x0803275C) → 0x080326A0(0x03050004) → 0x08033D24→0x08033FA0 → state=4；
  ② bit12 0x1000 → 0x0803283C(state4→0x08032884) → [0x20019B5D]++（0→1）→ bl 0x8032af8 → state=5；
  ③ bit16 0x10000 → 仅 state==5 进 0x08032438：i=[0x20019B61]=1，entry=0x08050170[1]=0900010100000000（b2=1,b3=1,d4=0），[0x20019B5D]=1 ≥ b3=1 → [0x20019B60]=b2=1 → 0x08032478 bl 0x080326A0(r0=0x03050001) → [0x20019B5C+8]=0x08033D24 → r0−0x03050001==0 → 0x08033D40 mov.w r1,#0x800 → 0x80214DA(0x20015378,0x800) → McMngFlg state 2→0（成功）。
- 更正 M3-3w 的「0x504」：0x08033D24 的常数字面量是 0xFCFAFFFF（=−0x03050001），不是 0x504。四站实参：0x08032478=0x03050001（唯一走 bit11 0x800）、0x08032754=0x03050002、0x0803276A=0x03050004/0x03050005、0x08032822=0x03050004/0x03050005。
- 为何未走到：0x08032510 校验已过（全零块→索引1）并置 state=2；此后 bit1→bit12→bit16 三段事件位从未出现。对 0x20019B74 的 80214DA 只有 6 处：0x0803278A(mask 2|0x10000)、0x080327C6(0x10000000)、0x08032916(0x1000)、0x08032924(1)、0x0803293C(0x10)、0x0803295C(0x20)。bit1/bit16 仅由槽 [0x2001B228] 回调 0x0803277C 收 msg 0x02090001/0x02090002 发（0x08032674 经 0x8032f60/0x8032f74 注册）；bit12 仅由 0x08033864→0x08032908（McMngFlg bit9 0x200 state2 分支）发。当前仿真停 state=2，无硬件条件可绕。
- 循环补：state5+bit16 若 [0x20019B5D]<b3 → 0x0803245C 设 state=6，再 bit1 → 0x08032720 state6 → counter++ → state5。state2 的 bit28→0x080327E4→0x03050004→state=0（非 bit11）。

## §2 EG 0x40FA72F4 全按门控条件（eg2295_0103d0.bi，AArch64）

- 函数 0x40FA6C20..0x40FA7BAC（995 指令，93 条件跳转；入口 sub sp,sp,#0x60；0x40FA7BAC ret）。0x40FA72F4 不是判定点，是 0x40FA72F0 bl 0x40FA49DC 的返回地址（该函数印 lvl43 code=0xff b=0x6ac）；同块 0x40FA72EC bl 0x40FA4990 印 lvl42 a=0x8000000 code=0 b=0x699。0x40FA72F4 之后 b 0x40FA7B94（收尾）。
- 入口总开关：0x40FA6C4C ldr w8,[0x0A03CF13E0]（state 0..8；cmp #8 b.hi 退出）→ 0x40FA6C68 跳表 0x0A02AE31E0[w8] → 9 个 state handler：0→6C70 1→6D38 2→6DAC 3→6E14 4→6E8C 5→6EF0 6→6F34 7→6F44 8→6F60。w19=w0（入参事件码）。
- 到 0x40FA72F4 的末段：0x40FA7198 打 a=0x18dc/0x18e0/0x18e4（w1=0x18dc,w2=[0x0A03CF13E0],w3=w19；第二组 w2=w20）→ 0x40FA7208 ldr w8,[x22]; cmp #2; b.ne 0x40FA7224 → 0x40FA7224 and w8,w20,#0xf; cmp #8; b.hi 退出 → 跳表 0x0A02AE3280[w8]（9 项，1→0x40FA72AC）→ 0x40FA72AC cmp w19,#4（==4 多一次 0x40fa69fc(2)，两路都到）→ 0x40FA72BC：mov w8,#1; str w8,[0x0A03CF13E0]（state 0→1）; 清 [0x0A03CF1474],[0x0A03CF1478] → bl 0x40FA4990 → bl 0x40FA49DC → 0x40FA72F4 → b 0x40FA7B94。
- 直接门控 = (w20&0xf)==1 → 0x40FA72AC → （两路）0x40FA72BC；入口 state [0x0A03CF13E0]==0。本轮日志证：w19=0,w20=1,[0x0A03CF13E0]=0。
- w20=1 的 state0 支路：0x40FA6C70 cbnz w19（须0）→[0x0A03CF13F0]!=2→0x40FA6CC0→[0x0A03CF1300]==0→0x40FA6CF0→([0x0A03CF13D0]|[0x0A03CF13DC])&1==0→0x40FA6D20→0x40FA6F70。0x40FA6F70: bl 0x40FA39A4; tst w0,#1; csinc w20,w8(=3),wzr,ne → 0x40FA39A4 只返 ldrb [0x0A03CF11D4]：==0→w20=1，==1→w20=3（另一支）。
- 前置字段（state0 路径）：[0x0A03CF13E0] 主状态、[0x0A03CF13F0]、[0x0A03CF12D4]、[0x0A03CF1300]、[0x0A03CF147C]、[0x0A03CF13D0]/[0x0A03CF13DC]、[0x0A03CF1488]、[0x0A03CF1430]/[0x0A03CF1434]/[0x0A03CF1438]、[0x0A03CF11D4]。
- 93 条条件跳转全表（含 <0x40FA72F4 的 53 条 addr|mnemonic）在 .local/specs/M3-3x-dspda-and-shutter-gate-spec.md §2.4；逐项核对无 快门类型/静音模式/无镜头释放/AF/capture index/McMngFlg(0x200153xx) 地址 → 门控是 EG 内部状态机（state 0→1 的拒绝分支），与上述候选无关。
