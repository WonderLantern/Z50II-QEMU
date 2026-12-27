# M3-3g：0xA03CDC6C8 的 0x39 写点 / 0xA03CDB4F0 bit2 置位点 / EG 真镜头 SIO

- 2026-12-24 · 分支 m3/err-writers-and-eg-lens-sio · worktree ../z502-c103-m3-3g · 基线 main f4926a1
- 纯静态，未启动 QEMU，未改 qemu/ 与 project/roadmap.json；输入 eg2295_0103d0.bi（base 0x40160000）

## 1 谁往 [0xA03CDC6C8] 写 0x39

| 项 | 结论 | 证据（地址/指令） |
|---|---|---|
| 唯一写点 | 0x40F158E0 `str w9,[x8]`，x8=0xA03CDC6C8，w9=0x40F158CC `ldr w9,[x19]`（x19=x1） | 0x40F158C8 mov x8,#0xc6c8; +movk 0x3cd; +movk 0xa → 0x40F158DC；0x40F158E0 存 |
| 所在 handler | 0x40F151E0 的 message id 0x03030001 分支：0x40F152E4 mov w8,#1; 0x40F152E8 movk w8,#0x303,lsl16; 0x40F152EC cmp w0,w8; 0x40F152F0 b.eq 0x40F158C8 | 0x40F152E4..0x40F152F0 |
| 全图扫描 | 64-bit movz/movk 链产生 0xA03CDC6C8 的只有 2 处：0x40F1248C（0x40F124A4 ldr w10,[x10] 读）与 0x40F158C8（写）。无第三处，无字面量指针 | 全图 imm 链扫描 |
| 传入值 | 值 = *(u32*)x19 = *(u32*)0xA04B31B38（bit0 分支的 x1 参数块） | 0x41145280 add x1,=0xA04B31B38; 0x41145290 w0=w19(0x03030001); blr [0xA04B31B30] |
| 谁调 0x40F151E0 | 不是常规 dispatcher 的 w0(msg)：0x40F0EC30 调 0x411457A8(0x40F151E0) → 存 [0xA04B31B30]（=回调指针） | 0x411457A8: mov x8,#0x1b30 → [0xA04B31B30]=x0 |
| 直接上游 | 0x41145248（事件位→消息转换）：w20 bit0 置位 → x1=0xA04B31B38, w0=0x03030001 → blr [0xA04B31B30] → 0x40F151E0 | 0x41145264 tbz w20,#0; 0x41145268 ldr x8,[0xA04B31B30]; 0x41145280..0x41145294 blr |
| 谁造 w20 | 0x411451C0: 0x40C0020C(x0=0xA04B31A78, x1=0x41145248, w2=0x1ff, x3=obj) 建 0x40C00264 事件循环（0x40D30A5C wait 0x1ff → blr x1=0x41145248） | 0x411451d4..0x411451fc |
| 值 0x39 的写入源 | [0xA04B31B38] 由 0x41145554 `str w12,[x11]` 写：message 0x03030011 的 4 字节 payload（x19[0..3] 小端拼成 w12） | 0x41145518..0x41145554（0x411454fc cmp 0x03030011） |
| 结论 | 0x39 不是 MCU family-9 回复、也不是某硬件状态字段：CCOMP 事件位 bit0 → 消息 0x03030001 → 0x40F151E0 把 0xA04B31B38 的 32 位值抄进 [0xA03CDC6C8]；0x39 由 0x03030011 的 payload 装入 0xA04B31B38 | 静态直证 |

## 2 0xA03CDB4F0 的 bit2（flags=4）置位点

| 项 | 结论 | 证据 |
|---|---|---|
| 唯一置位块 | 0x40F16F40: `mov x0,#0xb4f0; movk#0x3cd; movk#0xa`; `mov w1,#4`; 0x40F16F54 b 0x40F16F2C → 0x40F16F2C bl 0x40D309B4（置位） | 0x40F16F40..0x40F16F54; 0x40F16F2C |
| 进入条件 | 0x40F165B8 块：log w0=8 → ldr w8,[0xA03CDC60C]; 0x40F165E0 cbz w8,→0x40F16F40（w8==0 才置位） | 0x40F165B8..0x40F165E0 |
| 所在 handler | 0x40F16340 的 message 0x03030001 分支：0x40F16590 sub w8,w0,#0x03030001; cmp w8,#5; ldr x8,[0x4B3E2F0 + x8*8]（0xA02AF02F0[0]=0x40F165B8）; 0x40F165B4 br x8 | 0x40F16590..0x40F165B4；表 0x4B3E2F0[0]=0x40F165B8 |
| 判据 [0xA03CDC60C] | 0x40F1A1C0 存 w20=w1 → 0x40F1A144 的 w1 入参（0=blocking）；==0 才让置位 | 0x40F1A1C0 见 M3-3f |
| 上游 | 同一 0x41145248：w20 bit1 → ldr x8,[0xA04B31B28]（0x40F16340，0x41145784 注册）; w0=w19=0x03030001; x1=0 → blr | 0x41145298..0x411452bc；0x41145784→[0xA04B31B28] |
| 等什么 | 不是硬件中断/EXT_INT/Sensor/GFX 中断：是 0x411451C0 用 0x40C0020C 注册的 0x1ff 位事件监听任务（0x40C00264）在 0x40D30A5C 取到 w20 后回调 0x41145248 派生的软件消息 0x03030001 | 0x411451C0..0x411451FC; 0x40C00264 |

## 3 EG RTOS 侧镜头 SIO 实例号 + RDY/REQ（对照 Z63 0x4117ad38）

| 项 | 结论 | 证据 |
|---|---|---|
| Z63 0x4117ad38 | 不是函数入口，是 0x4117ad18..0x4117ad40 wrapper 内 local label（0x4117ad2c cbz→0x4117ad38）；lens transport 状态机函数入口 0x4117a264 | Z63 disasm |
| Z63 真源 | 0x4101addc mov w0,#2 → bl 0x40aa040c（table[2]−0x157）→ 实例; 随后 0x4101ae10 bl 0x40b45f24(inst, cfg 0xA02AFF508: +24=8000000) → Z63 lens 实例 = 3 | Z63 0x4101addc..0x4101ae14 |
| C1.03 同型 | 镜头端口初始化 0x41143750：0x411437f8 mov w0,#2 → bl 0x40C00414（table[2]−0x157）→ 存 [0x...d9b0]; 0x41143818 ldr w0,[x19]; x1=0x4B26B80（8000000@+24, 0x10=16bit, 0xff）→ bl 0x40CA6540(inst,cfg) | 0x41143750..0x41143828 |
| SIO 实例号 | **3**（与 Z63 同：同一索引 2 → 同一 lookup 语义）；**不是 5**——SIO5 的 0xffff00000045a15c 属 CPU3 Linux 内核 | |
| RDY | **pin41 = port3 bit10 = EXT_INT_10**（0x4114382c mov w0,#0x29 → 0x40C00370 pin 描述符查表） | |
| REQ | **pin58 = port4 bit11**（0x4114375c mov w0,#0x3a → 0x40C00370） | |
| 备注 | C1.03 0x40C00414: table[0xA02C04FF8][w0]−0x157；lookup 表在 .bi 文件范围外（0x4C52FF8>0x4C4F975），数值用 Z63 同型 3 定 | |