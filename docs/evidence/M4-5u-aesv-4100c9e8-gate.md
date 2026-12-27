# M4-5u · 0x40FFE548 前置闸 → 0x4100C9E8 全分支闸 → [0x0A035D2F20] 全写入（纯静态）

- 2026-12-25 · 分支 m4/aesv-4100c9e8-gate-static · worktree ../z502-c103-m4-5u · 基线 main 9c3f22c · 纯静态只读（未启 QEMU；未改 qemu/、tools/、tests/、project/roadmap.json）
- 输入 eg2295_0103d0.bi 80,017,781 B（base 0x40160000，sha256 824b1cfbaca58e29）· 单脚本 .local/m4-5u/batch_m4_5u.py → .local/m4-5u/batch_m4_5u.out（0.938 s < 5 s，71/71 CHECK ALL PASS）· capstone 窗 35 个 max 0x400 B 总 0x39E4 B；numpy 全图 BL 位扫 332812 条，无 80 MB 线性反汇编

## §1 0x40FFE548..0x40FFE5E0（∈ 0x40FFE3A8 message switch）

| 项 | 证据 |
|---|---|
| 入口 | 0x40FFE3C8 `cmp w0, 0x4190000; b.le 0x40FFE418` → 0x40FFE41C..424 `(w0-0x4150001)>7 → b.hi 0x40FFE548`；0x0411000A 不在两 jump table（0x4150001..8 / 0x4190001..A）→ 落 0x40FFE548；0x40FFE3A8 `sub sp,sp,#0xe0`，x19=x1 |
| 消息匹配闸 | 0x40FFE548 `mov w8,#0xa` + 0x40FFE54C `movk w8,#0x411,lsl#16` = 0x0411000A；0x40FFE550 `cmp w0,w8`；0x40FFE554 `b.ne 0x40FFECE8` → 0x40FFECE8..ED00 5 条 epilogue `ret` |
| 唯一正面闸 x0 | 0x40FFE590 `bl 0x40C7A9B8(x0=0x0A03F56D18, x1=x19, x2=0)` → 0x40FFE594 `cbz x0,0x40FFEA60`（x0==0 → w0=0xA,w1=0xE9B → b 0x40FFF114 日志/返回）。0x40C7A9B8=链表按 key 查节点（`ldr x19,[x0]`；返回 node/null） |
| 非闸（两臂同到 0x40FFE5A4） | 0x40FFE570 `bl 0x40D313C0(0x0A03F54708,0x11)`→w21；0x40FFE598 `tbz w21,#0,0x40FFE5A4`：bit0=1 走 0x40FFE5A0 `bl 0x40D31388` 解锁仍到 5A4（0x40D313C0/388 一对锁） |
| 到 0x40FFE5B0 | 0x40FFE5A4 `mov x0,x19`; 0x40FFE5A8 `bl 0x4100B538`（返回值不用，5AC 重装 x0=x19）; 0x40FFE5B0 `bl 0x4100C9E8`；窗口内条件支仅 554/594/598；0x40FFE3A8..0x40FFEF00 无别支目标 0x40FFE5B0 |
| 结论 | 匹配 0x0411000A 后到 0x40FFE5B0 的正面闸仅 1 条：0x40C7A9B8(0x0A03F56D18, x19, 0) != 0（x19 在该列表中）；w21 的 tbz 是假闸（两臂汇合），0x4100B538 是无条件 BL |

## §2 0x4100C9E8 全函数（0x4100C9E8..0x4100CDE8，256 ins / 0x400 B，48 BB，全可达）

- 入口: x19=x0；0x4100C9FC `ldr x8,[x19,#0xa58]`→S；0x4100CA00 `ldrb w9,[x8,#0x14]`；0x4100CA04 `cbz w9→0x4100CAB4`。
- 分派: S[0x14]!=0 → 0x4100CA08 `ldrb w8,[x8,#0x17]`；0x4100CA14 `cinc w9,w8,ne`（w8=1）⇒ S[0x17]==0→w9=1→**0x4100CA24 bit5 臂**；S[0x17]!=0→w9=2→0x4100CA20 `b.ne→0x4100CABC` **bit2 臂**。S[0x14]==0→0x4100CAB4 `ldrb w8,[x8,#0x15]`；0x4100CAB8 `cbz w8→0x4100CC34`；S[0x15]!=0→0x4100CABC。
- 双臂首闸同 0x4100C5C0(x19,0x80): bit5 0x4100CA2C→0x4100CA30 `tbz w0,#0→0x4100CC54`；bit2 0x4100CB44→0x4100CB48 `tbz w0,#0→0x4100CC1C`。⇒ 须 w0&1=1。0x4100C5C0: clz(0x80)⇒idx7，表 0x0A03F56E00[7]（0x4100C638 ldr x9,[x8,w22,sxtw#3]；0x4100C640 cbz x9）空→0x4100C680 str x19；0x4100C684 orr w9,w9,w20；0x4100C68C str w9,[x19,#0xa64]（|=0x80）→w20=1；已占→w20=0 ⇒ 一次性槽位申领，仅首申者过。
- bit5 臂: 0x4100CA48 ldrb w8,[0x0A03F54850]; cmp w8,#1; 0x4100CA50 `b.ne 0x4100CA74`（==1 才 0x4100CA54-70 memcpy 0x30 B @0x41248500；两臂同到 0x4100CA74）→0x4100CA80 x1=0x40FFC7FC; 0x4100CA84 add x0,sp,#0x18; **0x4100CA88 bl 0x40D75C0C**。后 0x4100CA8C `tbnz w0,#0→0x4100CC54`（w0&1=1 成功返回）；w0==0→9/0x27B2（0x4100CA90/94）→0x40F0E2D8→0x4100C698(x19,0x80)→0x4100CC54。
- bit2 臂 0x4100CABC: 0x4100CAC0 `ldrb w8,[x19,#0x1e]; cbz w8→0x4100CB3C`；非零再 3 可选门（0x4100CAD8 tbnz [0x0A03F568F0]&1；0x4100CAF8 bl 0x40D75D24=([0x0A03F568F4]>2)→0x4100CB08 tbz；0x4100CB28 cbz [0x0A03F54810]→0x4100CB38 blr x8(w0=0x411000B,x1=x19)）——各门跳 0x4100CB3C 汇合→0x4100CB44 bl 0x4100C5C0（同闸）→0x4100CB68 `b.ne 0x4100CB8C`（[0x0A03F54850]==1 才 memcpy）→0x4100CB9C add x0,sp,#0x18; **0x4100CBA0 bl 0x40D75B44**。后 0x4100CBA4 tbnz→0x4100CBC8；w0==0→9/0x27F1（0x4100CBB4/B8）→0x4100C698→0x4100CC54。
- 长回环（S[0x14]==0 且 S[0x15]==0→0x4100CC34）: 0x4100CC44 bl 0x40C7A69C(0x0A03F55AA0)=([0x0A03F55AA0+0x10]==0)→0x4100CC48 tbz→ret；0x4100CC4C w8=[x19+0x40]→0x4100CC50 cbz→0x4100CC68；0x4100CC70 b.ne 0x4100CD04 iff [x19]!=1；0x4100CC74 ldrb [S+0x1d5d]→0x4100CC80 cbz→0x4100CABC；!=0 走 0x4100CC84..（0x40C7CC14 绝对差、阈 0x18a88 → w9=1/2）→0x4100CCFC/0x4100CD98 cbnz→0x4100CA1C 回分派。0x4100CD04: [x19+0x4c]==2 & [0x0A03F5487C]!=0、[0x0A03F56DF8]→0x4100CD3C；0x4100CD78 cbz→0x4100CDC0 等。
- CFG 机械闸（单臂可到靶的块级条件支）: bit5（→0x4100CA88 块）13 条: 0x4100CA18 0x4100CA20 0x4100CA30 0x4100CAB8 0x4100CC48 0x4100CC50 0x4100CC80 0x4100CCFC 0x4100CD3C 0x4100CD78 0x4100CDB8 0x4100CDD4 0x4100CDE0；bit2（→0x4100CBA0 块）11 条 = 上列去 0x4100CA30/0x4100CAB8/0x4100CC80 加 0x4100CB48（共同 10）。总 32 条件支/48 BB；24 与 29 块可到两靶块；9 条直跳 0x4100CC54 早退。0x4100CA18（cinc 后 w9∈{1,2} 必不零）、0x4100CCFC（mov w9,#1 后 cbnz 必取）、0x4100CDB8（w9=2 后 cbnz 必取）是恒真伪闸。
- 早退: 0x4100CC54..0x4100CC64 单一 epilogue(ret)，上列 tbz/cbz 指向它 = 提前返回。

## §3 全图写 [0x0A035D2F20]（读点 0x40D75B78 / 0x40D75C40: `ldr w8,[x8]; cmp w8,#1; b.eq` 跳过）

- 构址: 全图 move-wide imm16=0x2F20 共 10 条 → 组成 0x0A035D2F20 的 5 条: 0x40D73D50(x26), 0x40D74720(x27), 0x40D74EA8(x8), 0x40D75B68(x8), 0x40D75C30(x8)。无 8B/4B 字面量、无 adrp 到该页、0x0A035D2EA0 六构址点邻域无 +0x80 → 无其它构址。
- 全写入（0x40D73B00..0x40D76000 常量传播）5 条:
| 写指令 | 值 | 所在 |
|---|---|---|
| 0x40D73D78 str w8,[x26] | 1 (0x40D73D6C mov w8,#1) | bit2 臂 0x40D73CF4 块头（0x40D73C88 tbnz w19,#2→） |
| 0x40D7402C str w10,[x26] | 2 (0x40D7401C mov w10,#2) | bit2 臂内 0x40D74000 块 |
| 0x40D74750 str w10,[x27] | 1 (0x40D74734 mov w10,#1) | bit5 臂 0x40D746C4 块头（0x40D73C8C tbnz w19,#5→） |
| 0x40D74B28 str w8,[x27] | 2 (0x40D74B24 mov w8,#2) | bit5 臂末（0x40D74B2C tbz 前） |
| 0x40D74EBC str wzr,[x8] | 0 | 0x40D74E88 块（0x40D74E74 b→） |
- 读: 仅 0x40D75B78 / 0x40D75C40 两处 `ldr w8,[x8]; cmp w8,#1; b.eq skip`（setter 0x40D75B44 / 0x40D75C0C）。⇒ 置 1 的 0x40D73D78 / 0x40D74750 令 setter 直接 skip；写 2 两点 ≠1 不触发 skip；0x40D74EBC 清 0。

- 复算: python .local/m4-5u/batch_m4_5u.py → .local/m4-5u/batch_m4_5u.out（0.938 s，71/71 CHECK ALL PASS）