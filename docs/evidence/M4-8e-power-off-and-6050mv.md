# M4-8e · power-hold 断电调用者枚举 + 0x0A03CAF3EC=6050mV 独立源溯源（纯静态）

- 2026-12-25 · 分支 m4/power-off-and-6050mv-static · worktree ../z502-c103-m4-8e · 基线 main dcc3717 · 纯静态只读（未启 QEMU；未改 qemu/、tools/、tests/、project/roadmap.json）
- 输入 eg2295_0103d0.bi 80,017,781 B（base 0x40160000，sha256 824b1cfb…）· .local/m4-8e/batch_m4_8e.py → .local/m4-8e/batch_m4_8e.out：0.919 s < 5 s，27/27 CHECK ALL PASS · 7 capstone 窗共 1604 B / 389 ins · numpy 全图 BL 位扫，无 80 MB 线性反汇编

## §1 power-hold（port 3 bit 11）经 0x40c161a4 的调用者枚举

| 项 | 结论 | 证据 |
|---|---|---|
| 助手语义 | 0x40c161a4(pin_desc,val)：0x40c161a4 `ldrb w8,[x0,#0xc]` 门；0x40c161ac `ldp w12,w8,[x0,#4]`→w12=port、w8=bit；0x40c161d0 `ldr x10,[x10,x12,lsl #3]`（表 0xa02d9f1c0）；**0x40c161e0 `str w8,[x10]`**。bit=11,w1=0 → 清 bit11 → 拉低 power-hold（0x0d15100c） | batch ins 40c161a4/ac/d0/e0 全 PASS |
| BL 调用者总数 | **203** 条 `BL 0x40c161a4`（numpy 全图扫描） | batch count==203 PASS |
| w1=wzr（潜在拉低）| 其中 **126** 个调用点 w1=wzr；其余 77 个 w1≠0（#1/寄存器）为置位/其它脚 | batch wzr==126 PASS |
| power-hold 句柄 | port3 bit11 = 句柄 **0x2a**，存于 0xa02c38438（0x40c081fc `mov w0,#0x2a`→0x40c00370→0x40c001f4→str） | M4-8c §1 已核 |
| 真正落地点 | **0x40c083d8** `mov w1,wzr`+`ldr x0,[x8]`+`bl 0x40c161a4`（0x40c083dc 死循环）属 wzr 集 | batch 0x40c083d8 in wzr PASS |

## §2 整套序列「保存 NOR +0x5980000 → RAMDMP → 保存 +0x5a00000 → 0x40c161e0」

| 层 | 地址 | 证据 |
|---|---|---|
| 编排状态机 | **0x40c08270..0x40c08418**（紧急断电）| 0x40c0828c `bl 0x40c161e8` 读 0x25 句柄(port3 bit6)；0x40c082b0 `bl 0x40c02874`→ldrb 0xa02c0c6e2 异常标志；0x40c082c4 `cmp w19,#1`；0x40c0837c `cmp w9,#0xa` |
| 落 drop | 0x40c08388..0x40c083d8 | [0xa02c38440]=1；w0=2→**0x40c05314**（设置保存，写 0xa02c0d344→尾跳 0x40c08dcc，对应 NOR +0x5980000）；0x40c08a58(1,1,cnt,0)；**0x40c01548**；⇒0x40c083d8 拉低 power-hold |
| RAMDMP | **0x40c07bc0**（6 条 BL：0x40c07d44/7d9c/7e70/8080/80bc/814c）| 拷贝环 0x40c07cb4 `ldr w10,[x1,x8]` 读 0x0a02c36430 stride 0x20 表；包装 0x40c07d40 尾跳 0x40d6ea44 写文件（NOR +0x5a00000）；读 PC 0x40c07cb4 与 M5-1b/M4-1h 一致 |
| 注册入口 | 0x40c052e8→0x40c081d4 | 0x40c052e8 `bl 0x40c081d4` 初始化 0x25/0x2a 句柄并注册 0x40c08270 回调 |

**触发条件判定 = (d) 内部异常/紧急断电（emergency）**：状态机判据只有「port3 bit6 连续 10 次为 1（`cmp w9,#0xa`）且异常标志 0xa02c0c6e2==0」；**全程不读 0x0A03CAF3EC、无电压比较、无 RTC/待机计时器** → 非 (a) 待机 c3、非 (b)/(c) 低电量。对应 zf-qemu nikon-z63.c 三条 drop 路线中的 emergency（"after ten bad readings of an input"）。

## §3 0x0A03CAF3EC（6050 mV）独立源溯源

| 项 | 结论 | 证据 |
|---|---|---|
| 非 SPI4 直拷 | SPI4 family=4/kind=3 喂 **0x0A03CAEE4C SOURCE**→0x0A03CAEE94=8200mV（白名单报告字段）；**F3EC 不经 SOURCE** | M5-1b §2；batch 0x40e87230 `mov x8,#0xf3ec` |
| F1E8 缓冲写入者 | **0x0A03CAF1E8** 由 0x41248500 memcpy（0x4c B）自 **0x0A03CAEEE8[1]** 指针拷入；该指针在 0x40e84b8c `ldr x9,[x19,#8];str x9,[x8,#8]` 由事件参数 x19[8] 装入 → 独立电池信息事件块 | 0x40e842e4/0x40e84b8c（STATIC_DERIVED 事件头长未证实） |
| 采样→均值链 | 0x40e86ff8..0x40e87078 从 0x0A03CAF1E8 **+0x10/+0x12/+0x14/+0x16**（u16，各 6050）→ 0x0A03CAF40C 数组 → 0x40e870dc `udiv w21,w9,w8` 求均值 → 0x0A03CAF420/0x0A03CAF3E4 → 写 0x0A03CAF3EC | batch ins 40e86ffc/701c/7048/7068/70dc 全 PASS |
| 非 STM32 ADC | ADC1 0x40012000 仅在 0x804300c/0x8043178（通用 ADC 驱动，不连电池任务）→ **非任何 STM32F4 ADC 通道** | M5-1a §2；ex2295_010300.bi |
| 使 F3EC==8200mV | 源事件缓冲 **+0x10/+0x12/+0x14/+0x16** 四个 u16 字段各置 **8200（0x2008，LE=`08 20`）**；等值采样 udiv 均值=样本值 → 均值 8200。当前 6050（0x17A2） | 静态推导 |

**复算**：python .local/m4-8e/batch_m4_8e.py → .local/m4-8e/batch_m4_8e.out（0.919 s，27/27 CHECK ALL PASS）
