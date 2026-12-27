# M4-8i · 0x40c00370(0x2a) 开启点与 0x2a 句柄持有者穷举 → 0x40c161a4(handle,0) 追踪 → 触发序列真正编排者（纯静态）

- 2026-12-25 · 分支 m4/power-hold-all-0x2a-holders · worktree ../z502-c103-m4-8i · 基线 main d903117 · 纯静态只读（未启 QEMU；未改 qemu/、tools/、tests/、project/roadmap.json）
- 输入 eg2295_0103d0.bi 80,017,781 B（base 0x40160000，sha256 824b1cfb…）· .local/m4-8i/batch_m4_8i.py → batch_m4_8i.out：2.24 s < 3 s，84/84 CHECK ALL PASS · numpy A64 全图 BL/B 位扫 + 有界 capstone 窗 + adrp 完备网，无 80 MB 线性反汇编

## §1 (a) 开启点与持有者穷举 —— 唯一开启点 / 唯一持有者

| 项 | 结论 | 证据 |
|---|---|---|
| 全图 BL/B → 0x40c00370 | 146 点；w0 于调用点前 24 指令窗正向逐点跟踪（mov/movz/movk/movn/ldr 传播） | **唯一 w0==0x2a = 0x40c08200** |
| 同族直开 | 0x40c001f4 直调点无 w0==0x2a；姊妹 getter 0x40c003a4（表2 @0x448C079C：[0x25]=0x1bf、[0x2a]=0x1c3，非恒等）无调用者 | hits1f4==[]；callers3a4==0 |
| 0x40c00370 语义 | `x8=*0xA02C04FE8; w0=x8[w0]`；boot 0x40d6b990→0x40c00358 写入 0x448C006C（0x41150b08 返回）→ **恒等表** [0x2a]=0x2a、[0x25]=0x25 | 0x40c00358..0x40c00388 |
| 0x40c001f4 语义 | `x0=*0xA02C04000[w0*8]` → 描述符指针（8B/entry；由 0x40c001cc 族 101 个调用点 + 循环填充 0x40c16a14/0x40c18bdc 填写） | 0x40c001f4..0x40c00208 |
| **唯一开启点** | **0x40c08200**：`mov w0,#0x2a; bl 0x40c00370; bl 0x40c001f4; x8=0xA02C38438; str x0,[x8]`@0x40c08218 —— 属电源初始化函数 **0x40c081d4**（0x40c081dc-0x40c081f8 开 0x25→0xA02C38430；0x40c08234-0x40c08254 注册 {mode=1, fn=0x40C08270} 至 0x25；0x40c08260 bl 0x40c16554(0x25,1)） | 0x40c081d4..0x40c0826c 全量反汇编 |
| **持有者** | **唯一 0xA02C38438**；写点=0x40c08218（str）、读点=0x40c083d4（ldr）—— 全图唯一读写构造点（无结构体偏移变体、无 adrp 变体） | 构造扫描 0x8438：仅 0x40c08208/0x40c083c0 |
| pin 表 idx42 | 静态表 @0x449B7068（40B/entry）：**idx42 entry @0x449B7270 = {1,0,0xA02D9EED0,0xa,0xA0280C2F8,0xa,0x2a,3,11,0x01000101}**；0x449B6000..0x449BC000 内 (0x2a,port3,bit11) 唯一；idx37 entry @0x449B71A8={…,0x25,3,6,…}；无内嵌 u64 引用（运行时经 idx/desc 表间接） | 表 dump + 唯一性扫描 |
| init 调用链 | 0x40c081d4 ← 0x40c052e8 ∈ 电源初始化 **0x40c052b4**（[0xA02C0D344]=0→0x40c08dcc(0)→0x40c01a98/0x40c068d4/0x40c079d8/0x40c0895c→0x40c081d4→开 0x8b→0xA02C0D338）← 0x40d6c870（boot 段） | bl callers 扫描 |

**判定 (a)：「必然存在第二处 open(0x2a) / 第二持有者」假设被静态证伪** —— 唯一开启点（0x40c08200）、唯一持有者（0xA02C38438）、唯一读点（0x40c083d4）。

## §2 (b) 0x2a 句柄 → 0x40c161a4(handle,0) 追踪

| 项 | 结论 |
|---|---|
| 全图 0x40c161a4 | 203 点（BL 185 + B 18）；w1==0 共 126（复现 M4-8e/8h） |
| **w1==0 且传 0x2a 句柄的唯一调用点** | **0x40c083d8**：`x8=0xA02C38438; mov w1,wzr; ldr x0,[x8]; bl 0x40c161a4`；所属函数 = **紧急断电状态机 0x40c08270**（prologue stp x21,x20,[sp,#-0x20]!） |
| 其余 125 个 wzr 点 | x0 载入其它描述符/立即数，均不读 0xA02C38438 |
| 0xA02C38430（0x25）读写 | 写 0x40c081f8；读 0x40c08288（→0x40c161e8 读 bit6）、0x40c08430/0x40c0844c（→b 0x40c16554）—— 不经 0x40c161a4 |
| 0x40c08270 可达性 | **全图无直接 BL/B 调用者**；唯一入口 = 0x40c08254 注册的回调（fn=0x40C08270 构造唯一 @0x40c08234，{mode=1}→EXT_INT_6 派发链 stub 0x40C167A0→0x40C168C0→br，M4-8h §3） |

## §3 真正编排者与精确触发条件

**编排者 = 0x40c08270（紧急断电状态机），drop 路径 0x40c08388→0x40c083dc，按序**：
1. 0x40c083a0 [0xA02C38440]=1；0x40c083a4 bl 0x40c05314(2)→[0xA02C0D344]=1→尾跳 0x40c08dcc→自旋锁 0xA02C3856C（bl 0x40c0a488）→[0xA02C38568]=1（strb）→解锁（bl 0x40c0a4ac）—— **存 NOR +0x5980000**（QEMU 观测，M4-8h）；
2. 0x40c083b8 bl 0x40c08a58(1,1,[0xA02C38444],0)→0x40c06cfc 通知；
3. 0x40c083bc bl 0x40c01548→PIC 蹦床（lit@0x40c01558=0x9C1FB8330 + adr 0x40c0154c = 0xA02BB987C RAM 蹦床）→**RAMDMP 0x40c07bc0**（实测 pc=0x40c07cb4）→写文件 **NOR +0x5a00000**（0x40c07d40→0x40d6ea44，M4-8e）；
4. 0x40c083c0-d8 `x8=0xA02C38438; mov w1,wzr; ldr x0,[x8]; bl 0x40c161a4`→**0x40c161e0 str w8,[x10]**（0x0D15100C bit11←0，拉低 power-hold）→0x40c083dc `b .` 死循环。

**精确触发条件**（逐条指令验证）：每次 EXT_INT_6 派发 ① 经 0x40c161e8 读 pin 0x25（0xA02C38430）→w19（0x40c08288-0x40c082a0）；② `cmp w19,#1`（0x40c082c4）要求 port3 bit6==1；③ `tbnz w0,#0`（0x40c082d0；0x40c02874→[0xA02C0C6E2]，M4-8c）要求异常标志 bit0==0；④ 计数 [0xA02C38448] 逐次 +1（0x40c08314），去抖 `(cntpct/24 − [0xA02C38450]) − 0x79E ≤ 0x96`（0x40c082dc-0x40c0830c；magic 0xAAAAAAAAAAAAAAAB+lsr#4=÷24；MOVN #0x79D=−0x79E；超限 0x40c083e0 清零）；⑤ `cmp w9,#0xa`（0x40c0837c）计数==10 → drop。**非待机 c3**（无 RTC/计时器注册）、**非看门狗**、**非电压比较**（全程不读 0x0A03CAF3EC）。唯一另一拉低路径 = 待机直写 0x4019502C：0x401952dc-0x401952f0 `mov w10,#0x100c+movk #0xd15→0x0D15100C; mov w11,#0x8000000; str w11,[x10]; wfi`（值 bit6=0）—— pc=0x401952f0≠0x40c161e0，排除。

## §4 判定与 QEMU 闭环

- 观测序列（NOR +0x5980000 → RAMDMP → +0x5a00000 → pc=0x40c161e0）与 0x40c08270 drop 路径逐条吻合；0x2a 句柄唯一消费者 = 0x40c083d8；无第二开启点 / 第二持有者。
- **对 M4-8i 前提**（EXT_INT_6 level 复位 0 ⇒ 0x40c08270 不可达）：静态上 0x40c08270 确无直接调用者、只能经 EXT_INT_6 回调触发 —— 但派发 stub 0x40C168C0 每次采样真实 GPIO 寄存器 0x0D15100C（经 port 表 0xA02D9F1C0），而非 extint level[] 数组；QEMU 模型 0x0D15100C bit6 复位值=1（M4-8h 实测）→ 电平/pending 使派发链持续活动 → 连续 10 次 bit6==1 → 首拍后约 16 s 误断电。level[]=0（无外设驱动线）与 GPIO 寄存器 bit6=1（浮空）不矛盾。
- 修复建议（一句话）：模型复位保持 EXT_INT_6 / 0x0D15100C bit6 为低（无真实事件不上拉），并新增断言 emergency-drop 路径的专项测试。

- 复算：python .local/m4-8i/batch_m4_8i.py → .local/m4-8i/batch_m4_8i.out（2.24 s，84/84 CHECK ALL PASS）