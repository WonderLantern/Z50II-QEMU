# M4-5n · 0x40FFC7FC 两条 clrA(92) 完整前置 × 0x041E0001 发送者 × [0x0A03F548B0]=2 写者（纯静态）

- 2026-12-25 · 分支 m4/041e0001-and-clra92-static · worktree ../z502-c103-m4-5n · 基线 main b62c3f7 · 纯静态只读（未启 QEMU；未改 qemu/、tools/、tests/、project/roadmap.json）
- 输入 eg2295_0103d0.bi 80,017,781 B（base 0x40160000，sha256 824b1cfb…）· 单脚本 .local/m4-5n/batch_m4_5n.py → .local/m4-5n/batch_m4_5n.out（0.467 s < 5 s，60/60 CHECK ALL PASS；全部 capstone 窗口 ≤0x600 B，无全 80 MB 线性反汇编）

## §1 两条 clrA(92) = 两条不同消息的两条独立路，无公共 gate

| 项 | A → 0x40FFD06C | B → 0x40FFE064 |
|---|---|---|
| 消息 w0 | **0x041E0001**：0x40FFCA6C `mov w8,#1` · 0x40FFCA70 `movk w8,#0x41e,lsl16` · 0x40FFCA74 `cmp w0,w8` · 0x40FFCA78 `b.eq 0x40FFCFE0`（上承 0x40FFC9C8 `mov w8,#0x41e0000` / 0x40FFC9D0 `b.gt 0x40FFCA6C`） | **0x04190001**：0x40FFC830 `mov w8,#-0x4190001` / 0x40FFC838 `cmp w8,#0x19` / 0x40FFC83C `b.hi 0x40FFCDF4` → 0x40FFC850 `ldr x8,[x9,x8,lsl#3]` / 0x40FFC854 `br x8`；0x0A02AE5BD8[0]@0x44C93BD8 = 0x40FFC858 |
| 子码 | 无（x19=x1 @0x40FFC80C） | **payload [x19+4] != 3**：0x40FFC86C `ldr w8,[x19,#4]` / 0x40FFC870 `cmp w8,#3` / 0x40FFC874 `b.ne 0x40FFD810`；0x40FFD824..2C `cmp #5`，0x0A02AE5CF8[0..5]@0x44C93CF8 六项全→0x40FFE018（>5 经 0x40FFDFF0 同归） |
| 状态闸 | **0x40FFD018 `ldr w8,[0x0A03F548B0]`**（0x40FFD004..14 构 0x48b0 / 0x3f5 / 0xa）→ 0x40FFD01C `cmp w8,#2` / 0x40FFD020 `b.ne 0x40FFDDD8` ⇒ **==2** | **0x40FFE018 `mov w0,#0x3e7` → 0x40FFE01C `bl 0x40D73888` → 0x40FFE020 `cmp w0,#1` / 0x40FFE024 `b.ne 0x40FFE074` ⇒ ==1**；无 [0x0A03F548B0] 检查 |
| 下一闸 | 0x40FFD048 `bl 0x40FE16E4(w0=0x0400270A,w1=1,w2=0,x3=0x0A02AE6BF1,w4=0xAC5)`；0x40FFD04C `cmn w0,#2`→0x40FFDDB8（log 0xad4）、0x40FFD054 `cbnz w0`→0x40FFDDC4（log 0xada）⇒ **返回 w0==0** | 0x40FFE04C `bl 0x40FE16E4(同参,w4=0x857)`；**无返回值判** → 0x40FFE050 直 `bl 0x40EA1354` |
| 尾 → clrA(92) | 0x40FFD058 `bl 0x40EA1354` → 0x40FFD06C `mov w0,#0x5c` → 0x40FFD070 `ldr x8,[0x0A03F54768]` → 0x40FFD074 `ldr x8,[x8,#8]` → 0x40FFD078 `blr x8` | 0x40FFE050 `bl 0x40EA1354` → 0x40FFE064 `mov w0,#0x5c` → 0x40FFE06C `ldr x8,[x8,#8]` → 0x40FFE070 `blr x8` |

- 0x40FFCFE0 起先 0x40FFCFE4 `bl 0x4100b7b4(x19)`、0x40FFCFF8..D000 `0x40D313C0(0x0A03F54714,0x11)`→w21；w21 只在 clrA 之后 0x40FFD07C `tbnz w21,#0,0x40FFDDDC` 用（→0x40D31388），不是闸。
- 两路不相交（direct-edge BFS）：0x40FFCFE0→0x40FFD06C 不到 0x40FFE018；0x40FFC858→0x40FFE018 不到 0x40FFD06C；0x40FFE018 的直接前驱仅 0x40FFD84C / 0x40FFE004；全函数 `mov w0,#0x5c` 恰 2 站 = 0x40FFD06C / 0x40FFE064。

## §2 全图 0x041E0001 发送者：唯一发送函数 0x40D73BF8，2 个发送点

- 4 字节字面量全图 2 处（0x41E71396 未对齐、0x42020C04 对齐）皆非代码、无 32-bit 指针引用。全图 64 个 `movk/movz imm16=0x41e,lsl16` 候选中真构造 0x041E0001 恰 3：**0x40D73C84 w20=发送**、0x40F77FFC w9（0x40F78000 `cmp w0,w9` → 0x40F781AC，另一分发器）、0x40FFCA70 w8（本 switch 接收）。
- 发送函数 **0x40D73BF8**（0x40D73C18 `tst w19,#0x3f`）：0x40D73C88 `tbnz w19,#2`→0x40D73CF4 块 → **0x40D74688** `mov w0,w20; mov x1,x24; ldr x8,[0x0A035D3078]; blr x8`；0x40D73C8C `tbnz w19,#5`→0x40D746C4 块 → **0x40D74AEC** `mov w0,w20; mov x1,x23; ldr x8,[0x0A035D3078]; blr x8`。同 w20=0x041E0001 同槽。
- 槽 0x0A035D3078：0x40D75BC4 `str x19,[x10]`（在 0x40D75B44；唯一 BL caller 0x4100CBA0；0x4100CB8C..90 x1=0x40FFC7FC 构造）⇒ 回调 = 0x40FFC7FC。0x40D73BF8 无直接 BL caller（0 条）：0x40D73B74 `0x40C01234(0x10070)` + `0x40C0020C(0x0A035D2EA0,0x40D73BF8,0x3f,handle)` 注册为该对象事件处理器。服务：FrontEnd 对象 0x0A035D2EA0 状态事件（0x4100C9E8→0x4100CA88/CBA0 注册链，FrontEnd 消息）。

## §3 [0x0A03F548B0]=2 写者 与 0x40D73888(0x3e7) 查询

- 唯一写指令 **0x41002268 `str w20,[x9]`**（0x41002228）：0x41002230..38 构 0x0A03F548B0；0x41002240 构 0x0A02AE6204；0x41002258 `madd x10,x19,x8(=0x24),x10`；0x41002260 `ldr w20,[x10,w8,uxtw#2]` = 7 态 × 9 事件 FSM。表 @0x44C94204（.bi）= [[1,0,0,0,0,0,0,0,0],[1,2,5,1,1,4,6,1,1],[2,2,5,3,1,4,6,2,2],[3,3,1,3,3,4,6,3,3],[4,4,6,4,4,4,6,4,4],[5,5,5,5,5,6,6,5,5],[6,6,6,1,1,6,6,1,0]]；入 2 唯一非自环 entry=(state1,event1)，自环 (2,0)(2,1)(2,7)(2,8)。15 个 `bl 0x41002228` caller 中 w0=1 的 3 个 = **0x41004858 / 0x41004C4C / 0x4100750C**（=2 的写入点，state==1 时）；w0=0 的 4 个 0x41001F64 / 0x41006348 / 0x410070E0 / 0x41007CB0 先把 0→1。
- **0x40D73888 = 字节状态表 getter**：0x40D7389C `mov w0,#8; w1,#7; bl 0x40D711B8` 选 bank → 0x40D738BC `ldrb w8,[0x0A035B2E98,w19,uxtw]`（反之 0x40D6F0B0(8)）；`w19=0x3e7`。表 0x0A035B2E98（0x1fffc B=131068 项）由 0x40D739A4 `memcpy(0x0A035B2E98,0x43E8254A,0x1fffc)` 装初值（0x43E82540 "SETADS MX" 标签），[0x3e7] 初值 0。唯一写入口 0x40D73900（0x40D73924 `strb w8,[x10,w9,uxtw]`）的 13 个 BL caller w0 无 0x3e7 → 无写者；11 个 0x3e7 读点全 `cmp ==1`（0x408607bc/0x40e968e0/0x40f1fd14/0x40f3eac8/0x40f57e5c/0x40f5b388/0x40f5f24c/0x40f878d4/0x40ffa8c0/0x40ffe01c/0x41001e4c）→ **恒 0，B 路死闸**。
- 复算：python .local/m4-5n/batch_m4_5n.py → .local/m4-5n/batch_m4_5n.out（0.467 s，60/60 CHECK ALL PASS）
