# M3-4j 回执(DeepSeek)

- 分支 m3/true-lens-pins-static @ 5a9a31c;worktree ../z502-c103-m3-4j;纯静态(未起 QEMU;未改 qemu/、tools/、project/roadmap.json)。
- 脚本 .local/m3-4j/true_lens_pins.py,运行 0.06 s(<5 s 限);输入 ex2295_010300.bi + ex-static-init-2000d000.bin。
- 真 Z 卡口镜头 = LnMng 块 0x2001acf0:检测 **PG0 低有效**(0x802e404→0x804374c,EXTI 0x40013c14);供电 **PB11(A)/PA9(B)高有效**(0x802e658/0x802e674→0x804375e)+ PB12/PD15/PG4 辅助。
- 与 Z63 核对:PG0 同、PA9 同;**供电 A 不同(Z50II=PB11,Z63=PB0)**。M3-4k 应接 PG0 + PB11/PA9(非 PC12/PC11,非 PB0)。
- 更正:0x2001b0e8(PC11/PC12+SPI3 交换 0x803997c)= 热靴 Sb 块(SbCtlFlg/SbMng* 名证;SPI3=SbCtl 同 Z63),非 Z 卡口;M3-3b §3 映射一并更正。
- MCU→EG:PG0 EXTI→LnMng 任务(0x2001ac80)→供电时序+事件投递(0x80209ec→0x2001acc8)→EX→EG SPI4 帧(M1-2 family1/route1/kind2)→EG 镜头驱动(SIO3)。消息编号未闭环(中置信)。
- 证据 docs/evidence/M3-4j-true-lens-pins.md;check_project PASS。
