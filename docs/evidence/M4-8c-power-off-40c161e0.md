# M4-8c · pc=0x40c161e0 关机调用链与触发条件（纯静态）

- 2026-12-25 · 分支 m4/power-off-40c161e0-static · worktree ../z502-c103-m4-8c · 基线 main c828b71 · 纯静态只读（未启 QEMU；未改 qemu/、tools/、tests/、project/roadmap.json）
- 输入 eg2295_0103d0.bi 80,017,781 B（base 0x40160000，sha256 824b1cfb…）· .local/m4-8c/batch_m4_8c.py → .local/m4-8c/batch_m4_8c.out：0.116 s < 5 s，68/68 CHECK ALL PASS · 7 capstone 窗共 844 B / 211 ins · numpy 全图 BL 位扫，无 80 MB 线性反汇编

## §1 调用链（自下而上）

| 层 | 地址 | 证据 |
|---|---|---|
| L0 GPIO 位写助手 | 0x40c161a4..0x40c161e4 | 0x40c161a4 `ldrb w8,[x0,#0xc]` 门；0x40c161ac `ldp w12,w8,[x0,#4]` → w12=port index、w8=bit；0x40c161d0 `ldr x10,[x10,x12,lsl #3]`（表 0xa02d9f1c0）；0x40c161d8 `lsl w8,w1,w8` / 0x40c161dc `orr w8,w9,w8` / **0x40c161e0 `str w8,[x10]`**。bit=11,w1=0 → 写值 0x08000000（1<<27 掩码位 11，低半 0）→ 清 bit11 → 拉低 power-hold（0x0d15100c） |
| L1 直接调用者 | 0x40c083d8 | 0x40c083c0 `mov x8,#0x8438`→0xa02c38438；0x40c083d0 `mov w1,wzr`；0x40c083d4 `ldr x0,[x8]`；0x40c083d8 `bl 0x40c161a4`；0x40c083dc `b #0x40c083dc` 死循环。0xa02c38438 = 0x2a 号 pin 句柄 = pin 表 idx42 {0x2a,port3,bit11}（0x40c081fc `mov w0,#0x2a`→0x40c00370→存 0xa02c38438） |
| L2 决策状态机 | 0x40c08270..0x40c08418（107 ins） | 0x40c08288 取 0xa02c38430=0x25 号句柄（idx37 {0x25,port3,bit6}）→0x40c0828c `bl 0x40c161e8` 读位→w19 (0x40c082a0)；0x40c082b0 `bl 0x40c02874`→w0=ldrb 0xa02c0c6e2（异常标志）；0x40c082c4 `cmp w19,#1` / 0x40c082cc `b.ne` / 0x40c082d0 `tbnz w0,#0` 门 |
| L3 注册/入口 | 0x40c081d4 → 0x40c052e8 | 0x40c081d4 初始化 0x25/0x2a 两句柄，0x40c08234 `mov x9,#0x8270`+0x40c08238 `movk x9,#0x40c0,lsl #16`→0x40c08270，0x40c08254 `bl 0x40c163e8` 以 [sp]={1,0x40c08270} 注册回调（x0=0x25 句柄） |

## §2 触发条件（0x40c08270 状态机的全部判据）

| 判据 | 位置 | 值/方向 |
|---|---|---|
| 输入位 | 0x40c0828c → 0x40c161e8(0x25 desc) | **port 3 bit 6（资源 0x25）读 1**（w19==1；w19!=1 → 0x40c08324 走复位支路，永不 drop） |
| 异常标志 | 0x40c082b0 → 0x40c02874 → ldrb 0xa02c0c6e2 | 须 ==0（==1 即 0x40c02ce0 置的 exception 标记，0x40c02ce0 旁串 0x41649fcb「**** !! exception !! ****」→ 0x40c08324，不行） |
| 计数窗 | 0x40c082d8..0x40c0830c / 0x40c0837c / 0x40c08384 | 首次 0x40c0834c 置 [0xa02c38448]=1；0x40c08310..18 自增；**cmp w9,#0xa：>=10 才 0x40c08388 落 drop**；cntpct_el0 (0x40c082dc, /24→µs) 限时：x8>0x96(150) → 0x40c083e0 复位 |
| 落点 | 0x40c08388..0x40c083b8 | [0xa02c38440]=1；w0=2→0x40c05314；0x40c08a58(1,1,[0xa02c38444],0)；0x40c01548；⇒ 0x40c083d8 落 power-hold |
| 旁 | 0x40c082a4 | [0xa02c38444] 每次自增（poll 计数） |

**判定 = (d) 内部异常/紧急断电（emergency power-off）**：zf-qemu nikon-z63.c:2378-2380 明列三种 drop 路线（standby 0x4019502c / loader 0x4009360c / emergency 0x40C07EB8「after ten bad readings of an input」）；本链 `cmp w9,#0xa` 正对“十次坏读”。
- 非 (a)：qemu.log:13 唯一 PC5 记录 `Z63_STM32: PC5 driven 0`（全程无跳变，M1-4:30 要 PC5=1 约 8 s 才关）；全 log 0 条 MCU_FRAME（无 family4 关机帧）。此处 0x25 是 port3 bit6 而非 MCU PC5。
- 非 (b)：Z50II 待机断电路径为 WorkSRAM pc=0x82012f0（M2-3f:22），非 0x40c161e0；状态机只读 cntpct 的 ~2 ms 去抖窗，无 RTC/待机计时器。
- 非 (c)：状态机全程不读 0x0A03CAF3EC / 无电压比较；判据只有上表两条。
- 复算：python .local/m4-8c/batch_m4_8c.py → .local/m4-8c/batch_m4_8c.out（0.116 s，68/68 CHECK ALL PASS）