# M3-4j · Z50II 真 Z 卡口镜头引脚静态闭环

- 基线 main 5a9a31c · 分支 m3/true-lens-pins-static · worktree ../z502-c103-m3-4j · 纯静态只读(未起 QEMU;未改 qemu/、tools/、project/roadmap.json)
- 输入 ex2295_010300.bi(524288 B)+ ex-static-init-2000d000.bin(6868 B);脚本 .local/m3-4j/true_lens_pins.py(0.06 s,限 <5 s)

## 1 结论:真 Z 卡口镜头 = LnMng 模块,块 0x2001acf0(设备对象 0x2001ac80+0x70)

模块名证据 'LnMngSem'@0x0802e823、'LnMngOpe'@0x0802e830、'LnPrtAlC/R'@0x0802f5ab/bc;代码区 0x802e3cc-0x802e7b0 + 供电时序 0x802f078-0x802f378。
与 Z63 lenshw(块 0x200193c4,0x80355e0-0x80359ac)同源:字段布局、函数形状、通用驱动(Z50II 读 0x804374c/写 0x804375e ↔ Z63 0x804bb10/0x804bb22)全同。
解析三层静态链:pin 对象表(ex-static-init,id=(port<<4)|pin,+8 base,+0xc mask,114 个)+ 恒等 tbl0@0x0804ecee(0x00-0x6f 全验证)+ 恒等 pintbl@0x2000ead4(注册器 0x803ffce-0x804043e)。

| 字段 | 引脚 | 极性 | 函数 | pin 对象 |
|---|---|---|---|---|
| +0x20 在位检测 | **PG0** | **低有效**(读 0=在位) | 0x802e404→0x804374c;EXTI 0x802e4f4/0x802e54c→0x40013c14 | 0x2000e41c id=0x60 GPIOG mask=0x1 |
| +0x14 供电 A | **PB11** | 高有效 | 0x802e658→0x804375e | 0x2000dfcc id=0x1b GPIOB mask=0x800 |
| +0x18 供电 B | **PA9** | 高有效 | 0x802e674→0x804375e | 0x2000deac id=0x09 GPIOA mask=0x200 |
| +0x1c 供电 C | PB12 | 高有效 | 0x802e68c→0x804375e | 0x2000dfdc id=0x1c mask=0x1000 |
| +0x24 供电 D | PD15 | 反相(arg=1→0) | 0x802e758→0x804375e | 0x2000e20c id=0x3f GPIOD mask=0x8000 |
| +0x28 EXTI 辅助 | PG4 | 输入 | 0x802e5a0/0x802e600→0x40013c14 | 0x2000e45c id=0x64 mask=0x10 |
| +0x2c/+0x30 辅助 | pintbl[0x9c]=TIM14 对象 | — | 0x2000e77c base 0x40001800;子对象 0x2001ad20 | id=0x9c |

## 2 与 Z63/Zf 核对:检测与供电 B 同,供电 A 不同

- 同:**PG0 低有效检测**(Z63 lenshw_detect_read 0x08035600 与 0x802e404 同形:block+0x20→通用读→反转,0=在位);**PA9 供电 B**(两侧 cfg 索引均 0x09;Z63 set_b 0x0803586c ↔ 0x802e674)。
- 异:Z50II 供电 A=**PB11**(cfg 索引 0x1b),Z63 供电 A=PB0(索引 0x10);Z50II 供电 C=PB12(索引 0x1c),Z63 索引 0x5c。供电 D 两侧索引均 0x3f(PD15),EXTI 辅助均 0x64(PG4)。
- ⇒ M3-4k 应接 **PG0(低有效检测)+ PB11/PA9(任一路高=供电)**,不是 PC12/PC11,也不是 PB0。

## 3 更正:0x2001b0e8(PC11/PC12)是热靴 Sb 块,非 Z 卡口

- 名证 'SbCtlFlg'@0x080393cf、'SbMngAl1/2/3'@0x0803a34f/60/70、'SbMngCyc'@0x0803a380、'SbMngFlg'@0x0803a390;代码 0x8039448-0x803axxx。
- 该块:检测 +0x34=PC12(0x8039cf0→0x804374c),供电 +0x30=PC11(0x803a080→0x804375e,M3-4i 运行时 ODR bit11=1 与静态链吻合),另有 PE10(+0x1c)/PE12(+0x20)/PG9(+0x38);交换 0x803997c 经 block+0x40 子对象=**SPI3**(pintbl[0x75]=SPI3 资源对象,base 0x40003c00)——与 Z63 模型 SPI3=SbCtl(nikon-z63-stm32.h:1934)一致。
- M3-4i"拉低 PC12 进 0x0803997c 写 SPI3 0xa1/0xff"=热靴握手,非 Z 卡口镜头;M3-3b §3"镜头块 0x2001b0e8"及其 PD5/PD3/PF1/PF5/PG8 映射一并更正(PD5 实属快门块 0x2001b230+0x18,pintbl[0x35])。

## 4 MCU→EG 报告路径

PG0 EXTI(0x802e4f4/0x802e54c 写 mask 至 0x40013c14,0x80001c4/0x80001d2 门控中断)→ LnMng 设备任务(0x2001ac80,vtable +0xc/+0x10 经 0x802f718 派发)→ 供电时序(0x802f078-0x802f378,状态字节 1/2/3/5,set_a/set_b 交替)+ 事件投递(0x80209ec→消息对象 0x2001acc8,事件 0xa;0x80214e6/0x802153a 族)→ EX→EG SPI4 帧(M1-2:family 1/route 1/kind 2,PE3 握手)→ EG 镜头驱动(0x40ca6540,SIO3 0x0e700300,M3-4i)对接镜头。在位报告的具体消息编号未在 <5 s 内静态闭环。

## 5 置信度

- 引脚/极性/函数地址:高(pin 对象表+恒等 cfg 表+恒等 pintbl 三重静态证据;Sb 块静态链与 M3-4i 运行时读数 0x2000e0cc/0x2000e0dc 完全吻合,验证解析机制)。
- Z63 同源:高(函数形状/字段布局/驱动全同);供电 A=PB11 vs Z63 PB0:高(索引 0x1b vs 0x10 均读自恒等表)。
- 报告路径消息编号:中。TIM14 辅助对象职责:未闭环。
