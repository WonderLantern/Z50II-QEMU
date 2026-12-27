# M3-3d：C1.03「请按快门释放按钮重置」Err 错误码来源 + 镜头 SIO/RDY/REQ 核对

- 2026-12-24 · 分支 m3/err-code-and-lens-sio · worktree ../z502-c103-m3-3d · 基线 main 059b55c · 未改 qemu/ 与 roadmap.json
- 输入 eg2295_0103d0.bi 80,017,781 B（base 0x40160000，sha256 824b1cfb…dd7ef7a8）；Z63 对照 eg2010_0200i1.bi

## 1 C1.03 camera-error 记录/派发函数 = 0x40E9C9F8（Z63 sub_40EB1414 同型）
- 入口 0x40E9C9F8：prologue 到 0x40E9CA04；0x40E9CA08 是 prologue 后首条 `sub sp,sp,#0x1d0`（x0/x1/x2 仍为入参，可作 hook 点）。
- 同型点：`mov w23,#0x11c`(0x40E9CA0C) 栈缓冲 → w0=0x2520 调 0x40FE136C/0x40FE1810；0x40E9CBD8 `sub w8,w20,#1; cmp w8,#0x44` 跳表；= z63 0x40EB1414 的 0x11c/0x2520/0x44 三件套。
- 通用派发入口 0x40F1B088 = z63 sub_40F35AD4 同型（`ldr w0,[x19,#8]`→bl→`mov w0,#0x11e`→bl），尾部 0x40F1B1B4 `bl #0x40E9C9F8`（LR 0x40F1B1B8），传 w0=[x19]、w1=[x19,#4]、w2=。

| 场景 | 实测错误码 | 调用者 PC（LR / BL 点） | 上一级判定点 |
|---|---|---|---|
| 冷启动 Err | **0x39** (x1=1 x2=1 x3=0x43c6) | 0x40F1B1B8 / 0x40F1B1B4 | 0x40F12674 (LR 0x40F12678)，w8=0x39 在 0x40F1265C 后 |
| 退出 MENU（HUD→MENU→MENU） | **0x34** (x1=1 x2=1 x3=0x43c6) | 0x40F1B1B8 / 0x40F1B1B4 | 0x40F1F920（LR 0x40F1F924）→0x40F1F8C8(x0=0)→表[0]=0x34；调用者 0x40F1A26C(w0=0) |
| 清 Err（按 full 进 HUD） | 0x0 | 0x40F13388 / 0x40F13384 | —（camera-error 清除路径） |

- 实测（z63log-c103 临时副本加 call=0x40e9c9f8:0x40f1b088，30 s 冷启动）：`call pc=0x40e9c9f8 x0=0x39 x1=0x1 x2=0x1 x3=0x43c6 from=0x40f1b1b8`；
  同行前 `log mod=0x42 lvl=1 a=0x0 code=0x31e6 from=0x40f1265c`（0x40F12644 分支置 w8=0x39）。HUD→MENU→MENU 后 `x0=0x34 ... from=0x40f1b1b8`；
  同一 run 还见 `x0=0x0 ... from=0x40f13388`（清错误，0x40F13384）。两次独立 run 同值。
- 结论：**开机 0x39、退出菜单 0x34**，两者同一调用者 0x40F1B1B8 / 同一函数 0x40E9C9F8；**不是快门电机/位置传感器步进**（M3-3c 实测 0 步进）
  判定路径所在子系统：**CaptureSequenceService**（0xA02AF2331 指向的源文件名 `CaptureSequenceService.c`，0x40F12450 取它为 x21 用于其 log/判定）。

## 2 镜头通信 SIO 实例号 / RDY / REQ（对照 zf-qemu nikon-z63-lens.h:90-95）

| 项 | Z63 | C1.03 |
|---|---|---|
| SIO 实例 | 3（0x4117AD38） | **5**（SIO 窗口 0x0E700500） |
| RDY | pin41 = port3 bit10 = EXT_INT_10 | pin41 = port3 bit10 = EXT_INT_10（同） |
| REQ | pin58 = port4 bit11（bank 2 字 0x210） | pin58 = port4 bit11（同） |

- C1.03 SIO 窗口基 0x0E700000、步长 0x100：0x40C14734 `movk x9,#0xe70,lsl16`（SIO driver 0x40C14410..0x40C15A00 与 z63 同型）。
- 冷启动 stderr（m3-3c cold/qemu.log L2074）：`Z63_SIO: instance 5 has TX words and no peer to clock them; the transfer waits (first word 0x80, pc=0xffff00000045a15c)`；同 run 只有 instance 7 在 DMA 模式，5 只此 1 条 → 唯一“等时钟”的实例=5。
- C1.03 pin 描述符表 0x4856BF8 stride 0x28 第 41/58 行：41={0x29,port3,bit10}=行号同 Z63；58={0x3a,port4,bit11} → RDY/REQ 编号与 Z63 一致。
- 现状：QEMU 继承的 z63 lens 模型固定 `Z63_LENS_SIO 3`（RDY/REQ 同）→ C1.03 实际写 SIO5 无对端 → 有效镜头帧 0。修法：为 nikon-z502-c103 覆盖 lens SIO=5（窗口 0x0E700500），RDY/REQ 不改。

## 3 置信 / 未闭合
- 0x40E9C9F8、0x39/0x34/0x0、调用者 0x40F1B1B8 为动态+静态双证（最高）。
- SIO5：运行期唯一证据 + driver 同型；未能静态闭合“5→lens”的显式调用链（中）。RDY/REQ：pin 描述符同行，未闭合消费点（中）。
- 未测第二次 DISP/格式化两条 Err 的码（工单只要开机与退出菜单）。

