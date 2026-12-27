# M4-8h · power-hold 精确触发源：全调用点穷举 + RAMDMP 上层链 + bit6 初值与注册机制（纯静态）

- 2026-12-25 · 分支 m4/power-hold-exact-trigger · worktree ../z502-c103-m4-8h · 基线 main 5f0bd26 · 纯静态只读（未启 QEMU；未改 qemu/、tools/、tests/、project/roadmap.json）
- 输入 eg2295_0103d0.bi 80,017,781 B（base 0x40160000，sha256 824b1cfb…）· .local/m4-8h/batch_m4_8h.py → batch_m4_8h.out：0.40 s < 5 s，16/16 CHECK ALL PASS · numpy A64 全图 BL/B 位扫（BL 332,812 / B 191,369；候选索引法，无 80 MB 线性反汇编）

## §1 power-hold（port3 bit11 / 句柄 0x2a）拉低点穷举

| 项 | 结论 | 证据 |
|---|---|---|
| 调用点总数 | **203** = BL 185 + B 18（尾调用）→ 0x40c161a4；w1=wzr **126**，其余 77 为 `mov w1,#1` 等置位 | batch ==203/==126 PASS（复现 M4-8e） |
| 助手语义 | 0x40c161a4：`lsl w13,1,bit`；`lsl w9,1,bit+16`；`bic w9,w9,w13`；`lsl w8,w1,bit`；`orr w8,w9,w8`；`str w8,[x10]`（x10=0xA02D9F1C0[port]）→ 寄存器格式 bits16-31=写选通 + bits0-15=值；bit11,w1=0 → **0x08000000**（1<<27 选通\|0<<11）→ 清 bit11 → 拉低 power-hold | 0x40c161a4..e4 全量反汇编 |
| **唯一传入 0xa02c38438 的点** | **0x40c083d8**：x8←0xA02C38438（mov #0x8438 + movk #0x2c3 lsl16 + movk #0xa lsl32 + movk #0 lsl48）→ `mov w1,wzr`；`ldr x0,[x8]`；`bl 0x40c161a4`；`b .` 死循环。x0=mem[0xa02c38438]=句柄 0x2a 描述符{port3,bit11}。126 条 wzr 全回溯（前 12 指令）唯一命中；其余 125 条均为其它脚 | batch PH 集 == {0x40c083d8} PASS |
| 直写扫描 | 0x0d15100c 无字面量/adrp；mov+movk 构造仅 5 处：**0x401952dc**（待机 0x4019502C：→0x0d15100c；`mov w11,#0x8000000`；**0x401952f0 `str w11,[x10]`=0x08000000 直拉 bit11（bit6=0）**；`wfi`）+ 0x40d6b92c/0x4160114c（读）+ 0x40c15b98/0x40c16354（0x0d151000 基址，无 +0xc 写）；loader 二进制亦无 | batch 直写 == [(0x401952f0,0x08000000)] PASS |

**判定 (a)**：唯一 power-hold 拉低调用点 = **0x40c083d8**（紧急断电状态机 0x40c08270 内）；另有待机路径 0x4019502C 在 0x401952f0 直写 0x08000000（Z50II 待机断电，对应 zf-qemu sub_4019502C；sub_4009360C 属 loader 段不在本镜像）。QEMU 实测 pc=0x40c161e0（助手 str）→ **观测触发 = 紧急状态机**（待机直写 pc=0x401952f0，排除）。

## §2 RAMDMP 0x40c07bc0 六个调用点与上层链

| 点 | 含函数 | 上层调用者 | 说明 |
|---|---|---|---|
| 0x40c07d44 | 0x40c07d40（叶） | 0x40c07d8c（b，0x40c07d74←0x403e3d18 b←0x403e3d08 bl）；0x40fe0d0c（BL，0x40fe0a80 段批量保存编排：写 0x5a/0xd/0xe/0xf） | RAMDMP→`b 0x40d6ea44`（0x57，buf 0xA1B2F22C0，0x20000）=写文件 NOR +0x5a00000；门控 0x40d73888(0x220)==1 |
| 0x40c07d9c | 0x40c07d98（叶） | 无直接（0） | RAMDMP→`b 0x40d6ea44`（type 6） |
| 0x40c07e70 | 0x40c07dcc（叶） | 无直接（0） | 0x40c05c64(1)〔置 pin 0x8b@0xA02C0D338〕→0x40d6f0b0(6)→memcpy→0x40c07f4c→**RAMDMP**→0x40c07f4c→0x40c05c64(0) |
| 0x40c08080 | 0x40c08074（叶） | 0x40c08128（b，0x40c08114←0x403e3d08 bl） | 0x40c05c64(1)→**RAMDMP**→0x40c07f4c→0x40c05c64(0)；门控 0x40d73888(0x221)≠0 |
| 0x40c080bc | 0x40c080b0（stp） | 0x40c059c8（b 尾；其自身无直接调用者=跳表） | 0x40c05c64(1)→**RAMDMP**→0xA04164B512→0x40c05c64(0) |
| 0x40c0814c | 0x40c08134（stp x22） | 无直接（0，经指针调用） | (x0,x1,x2)→**RAMDMP**→0x40d6f0b0(6)→回 handle+size |

**编排者 = 0x40c08270（紧急断电状态机）**，drop 路径按序：① 0x40c083a4 `bl 0x40c05314(2)`→[0xA02C0D344]=1→尾跳 0x40c08dcc→0x40c0a488(0xA02C3856C)→**存 NOR +0x5980000**；② 0x40c083b8 `bl 0x40c08a58(1,1,[0xA02C38444],0)`；③ 0x40c083bc `bl 0x40c01548`→PIC 蹦床（lit@0x40c01558=0x9C1FB8330 + adr 0x40c0154c）→**br 0xA02BB987C（RAM 蹦床，静态不透明）**→运行时达 RAMDMP（实测 pc=0x40c07cb4）→写文件 **NOR +0x5a00000**（M4-8e 映射 0x40c07d40→0x40d6ea44）；④ 0x40c083d0-d8 `mov w1,wzr; ldr x0,[x8]; bl 0x40c161a4`→**拉低 power-hold**（pc=0x40c161e0）→`b .`。**精确条件**：port3 bit6（EXT_INT_6，句柄 0x25，0x40c161e8 读）==1（0x40c082c4 `cmp w19,#1`）且异常标志 [0xA02C0C6E2] bit0==0（0x40c082b0→0x40c02874）且计数 [0xA02C38448] 连续达 10（0x40c0837c `cmp w9,#0xa`），每次增量须落在 cntpct/24≤150 去抖窗内（否则 0x40c083e0 复位）。**非待机 c3**（无 RTC/计时器）、**非看门狗**、**非电压比较**（全程不读 0x0A03CAF3EC）。

## §3 0x0d15100c bit6 初值 + 0x40c163e8 {1,0x40c08270} 注册机制

| 项 | 结论 |
|---|---|
| 0x0d15100c 初始写 | **eg 固件从不显式写 0x0d15100c**：无字面量/adrp；唯一直写=待机 0x401952f0（0x08000000，**bit6=0**）；助手表 0xA02D9F1C0 由 gpio-init 0x40c15b88 填指针（0x40c15d74 `add x25,x10,#0xc`，x10=0x0d151000），不写寄存器；203 调用点中无句柄 0x25（槽 0xa02c38430）写入 → **bit6 初值=硬件/QEMU 模型复位值**；boot init 0x40d6b904 只读它（0x40d6b944 `ldr w8,[0x0d15100c]`；0x40d6b950 `and w8,w8,#0x40`）→ QEMU 实测读 bit6=1×10 → 模型复位/浮空=1 |
| 0x40c163e8 机制 | {1,0x40c08270}：mode=1→`orr` 置 [x23+0x14]（0x0d151014 使能位）；[x19,#4]=0（invert=0）→`orr` 置 [x23+0x18]（0x0d151018 极性位）；fn→[x21+0x18]、mode→[x21+0x20]、desc→EDE0 0xA02D9EDE0[event-0x37] |
| 派发链 | 静态事件表 **0x449BA140**（头 {0x155,0x19}；条目 {lo=line, hi=INTID=0x37+line, stub}）：EXT_INT_6={6,**0x3d**}@0x449BA260→stub **0x40C167A0**→`ldr x0,[EDE0+6*8]`→`b 0x40C168C0`→采样 0x0d15100c（经 0xA02D9F1C0）→更新 [x23+0x14]（pin 高→清/低→置）→`bl 0x40C0A4C8`=`msr daifclr,#2`（解屏蔽）→`ldr x2,[x20,#0x18]`；`br x2` 尾调 **0x40C08270** |
| 判定 | **中断线注册（EXT_INT_6），非周期轮询**：注册（0x40c163e8）与派发（0x40C168C0）全程无 timer/cntpct；唯一定时器=状态机自身去抖窗 0x40c082dc。INTID=0x37+line 与 M1-1 一致（EXT_INT_2=0x39/3=0x3a/7=0x3e）。QEMU 闭环：无外设驱动 EXT_INT_6、bit6 复位=1 → 电平/pending 使派发链持续活动 → 连续 10 次 bit6==1 → 首拍后约 16 s 紧急断电 |

## §4 判定与修复建议

- **判定 = (d) 内部异常/紧急断电（emergency）**：观测序列（NOR +0x5980000 → RAMDMP → +0x5a00000 → pc=0x40c161e0）与 0x40c08270 drop 路径逐条吻合；126 wzr 点唯一 power-hold 调用点=0x40c083d8；待机直写路径（0x401952f0）pc 不符，排除。
- **修复建议（QEMU/测试侧，一句话）**：在 Z50II C1.03 模型/测试 harness 中让 EXT_INT_6（0x0d15100c 的 port3 bit6）在复位时保持为低（或初始化 0x0d15100c 时 bit6=0 且无真实事件不上拉），使紧急状态机 0x40c08270 不再把浮空高电平计成 10 次坏读、从而在首拍后约 16 s 误 drop power-hold；并新增保持 bit6 为高的专项测试断言 emergency-drop 路径。

- 复算：python .local/m4-8h/batch_m4_8h.py → .local/m4-8h/batch_m4_8h.out（0.40 s，16/16 CHECK ALL PASS）