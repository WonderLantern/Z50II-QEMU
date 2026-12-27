# M3-3y DeepSeek 回执

分支 m3/last-hop-static · 基线 main 949ea39 · worktree ../z502-c103-m3-3y · 纯静态（未启动 QEMU，未改 qemu/ 与 project/roadmap.json）。
产出：docs/evidence/M3-3y-last-hop.md（26 行）；.local/specs/M3-3y-last-hop-spec.md；.local/m3-3y/batch_m3_3y.py（单批）。
① §1：唯一读 [0x2001B228] 并调用的是 thunk 0x08032F3C（[0x2001BA04+0x18]，上层 0x0803C10C）；其 11 个调用点：0x02090001 来自 0x803B3A6/0x803B5A6·5D6/0x803B78E·7A0/0x803C16C/0x803C5BC/0x803C63E（8 点，8 函数 0x803B390,0x803B574,0x803B73C,0x803C12C,0x803C570,0x803C5CC）；0x02090002 来自 0x803C4E6·4F0/0x803C6A6（fn 0x803C4B4,0x803C658）。
② §1：上游 = 事件对象 0x2001BA30 的 handler 0x803C12C（0x803BA7C bl 0x8021488(0x2001BA30,0x803C12D,0x31FFF)）；位→路：bit0→0x803C16C，bit12→0x803C570，bit2→0x803C5CC，bit3→0x803C658，bit13→0x803C4B4。
③ §1：唯一硬件条件是 GPIOC IDR 的 PC9(0x200)/PC11(0x800)（0x8032c80/0x8032c8c→0x804374c，1=低）：bit0 路须 0x803bed4(0)==1 ⇔ (0,0) ⇔ PC9=PC11=双高 → 0x803C16C 发 0x02090001；否则 0x803C172 status=6 另一线。其余为 0x2001BA04+4 的 state/sub 门（10+sub1、9、{1..9,11}、{1..8,10,11}+sub∈{0xf,0x11}）；全链无 TIM/ADC/DMA/EXTI。
④ §2：0x0A03CF11D4 全图 6 处 movz/movk：4 写（strb w9,[x8]：0x40FA36C8/fn0x40FA3450、0x40FA38A8/fn0x40FA37C4、0x40FA3B74/fn0x40FA3AAC、0x40FA3D3C/fn0x40FA3C74）+2 只读（0x40FA39A4、0x40FA45A0）。
⑤ §2：四写同型 w0=bl 0x40FA2CB8(0x0A03CF1140,0x0A03CF1168)（bitset 交集→1）；w9=(w0^1)&1，旧值≠w9 才写 ⇒ w0==0（无交集）→写 1；非镜头/卡/capture index/对焦/快门/MCU 帧。
⑥ §2：0x0A02AE3280[3]=0x40FA734C，前 40 条见 evidence/spec §2.4：只做 [0x0A03CF13E0]=3、清 0x1474/0x1478，旧态≠4→0x40FA74DC 前置链（0x40fa0e18(1)→0x40e9bd98→写 0x1400）；旧态==4→查 [0x0A03CF12D0]→bl 0x40FAE230。**不是**真正发起拍摄/放行的分支。
⑦ §2：0x0A02AE3280[0..8] 全 9 项只是 state←0..8 赋值/前置检查（0→7248、1→72AC、2→72F8、4→73AC、5→7424、6/7/8→74C0/C8/D0），逐项均无 capture-sync/D980 调用，无一项直接发起拍摄。
验证：python tools/check_project.py → check_project: PASS；已提交分支 m3/last-hop-static。
