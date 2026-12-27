# M4-1s · 消息 0x041E0001 的发送方（纯静态，窄域）

- 2026-12-24 · 分支 m4/msg-041e0001-sender · worktree ../z502-c103-m4-1s · 基线 main 5ffa053 · 纯静态（未启动 QEMU，未改 qemu/、tools/、project/roadmap.json）
- 输入 eg2295_0103d0.bi 80,017,781 B（base 0x40160000，sha256 824b1cfb…）· 单批脚本 .local/m4-1s/batch_m4_1s.py → .local/m4-1s/batch_m4_1s.out（0.63 s，<5 s；.local/m4-1s 仅含此 1 个脚本与其 .out）

## §1 发送方与发送点（已证实）

- 发送函数 = **0x40D73BF8**（事件处理器；入口 w19=w0、`tst w19,#0x3f`）：0x40D73C80/84 `mov w20,#1; movk w20,#0x41e,lsl#16` → w20=0x041E0001。
- 级联派发（各块执行完回链）：bit0（0x40D73C24..7C 初始化）→ bit2（0x40D73CF4）→ bit5（0x40D746C4）→ bit3（0x40D74B30）→ bit4（0x40D73C98）；回链点 0x40D746C0 `tbz bit5`、0x40D74B2C `tbz bit3`、0x40D74BF4 `tbnz bit4`。
- 发送点 A 0x40D74688（bit2 块内）：`mov w0,w20; mov x1,x24; ldr x8,[0x0A035D3078]; blr x8`；x24=0x0A035D32D8（0x40D73D80..8C 构造）。
- 发送点 B 0x40D74AEC（bit5 块内）：`mov w0,w20; mov x1,x23; ldr x8,[0x0A035D3078]; blr x8`；x23=0x0A035D32D8（0x40D7470C..1C 构造）。
- 两点发出同一 (w0=0x041E0001, x1=0x0A035D32D8) 经同一回调槽；bit3 路径 0x40D74BA0 `add w0,w20,#1` 经 [0x0A035D5260] 发 0x041E0002（x1=0x0A035D6B98）。

## §2 检索范围与结果（非“全形态排除”）

- 检索形态：① 4 字节小端字面量 `\x01\x00\x1e\x04`（全文件 bytes.find）；② 全图 numpy 32-bit 掩码 movz/movk imm16=0x41e、lsl#16（全图向量化；仅窄域 0x40E80000..0x41080000 会漏 0x40D73C84）。
- 结果：① 仅 2 处（0x41E71396 未对齐、0x42020C04 对齐，均非代码区，ldr-literal xref=0）；② 68 站点，恰 3 处构造 0x041E0001：1 发送（0x40D73C84 w20）+ 2 接收（0x40F77FFC w9、0x40FFCA70 w8，后随 cmp）；其余 65 站点构 0x041E0000/0x041E0002/0x041E00xx。
- 未覆盖：表驱动/索引取数、其它移位宽度、跨寄存器或算术/位运算动态拼值。

## §3 路由到 0x40FFC7FC（已证实）

- 回调槽 0x0A035D3078 由 0x40D75B44 写：0x40D75BC0 `str x8,[x9]`（x9=0x0A035D3070）、0x40D75BC4 `str x19,[x10]`（x10=0x0A035D3078，x19=x1）。
- 注册点 0x4100CBA0 `bl 0x40D75B44`，x1=0x40FFC7FC（0x4100CB8C/90）⇒ **[0x0A035D3078]=0x40FFC7FC**；0x40D73BF8 发出的 0x041E0001 直达 0x40FFC7FC。
- 接收 0x40FFCA6C..78 `cmp w0,#0x41E0001 → b.eq 0x40FFCFE0` → 0x40FFD048 clrA(92)（M4-1r 已证）。
- 旁注：0x40F77FFC → 另一分发器（0x40F781AC），与 clrA(92) 无关。

## §4 上游事件条件

- 已证实：0x40D73BF8 无直接 BL/B 调用者（全图向量化扫描 0 条）→ 经注册回调被调。
- 已证实：注册函数 0x40D73B74：`bl 0x40c01234(0x00010070)`→x3 handle；0x40D73BAC `bl 0x40c0020c(x0=0x0A035D2EA0, x1=0x40D73BF8, w2=0x3f, x3=handle)` ⇒ 0x40D73BF8 是对象 0x0A035D2EA0 的状态变化处理器（掩码 bit0..5）。
- 已证实：0x0A035D2EA0 字面引用全图扫描 6 处（0x40D73B88 注册、0x40D74D50、0x40D75B94/0x40D75C5C 槽写者、0x40D769D0、0x40D77070），全在同族服务 0x40D73xxx..0x40D77xxx，未见“事件发布者”。
- 静态候选：入参 w0 含 bit2(0x4) 或 bit5(0x20) 触发发送；bit3 发 0x041E0002。
- **未闭环**：置位对象 0x0A035D2EA0 bit2/bit5 的自然事件源（发布者以寄存器持有对象指针，字面扫描不可见）。

## §5 最小解锁路径

- 追踪/建模对象 0x0A035D2EA0 的自然事件源（哪路硬件/协议事件置位 bit2/bit5），在 QEMU 按自然源接线触发 0x40D73BF8；结合 M4-1r 已满足条件（FrontEndService state==2 且 0x40FE16E4 返回 0）→ 0x40FFD048 clrA(92) → bit92 清零 → M4 首张拍图。
- 不建议以直接调用固件函数或写寄存器作为验收。

## §6 复算

- `python .local/m4-1s/batch_m4_1s.py` → .local/m4-1s/batch_m4_1s.out（0.63 s，单脚本，S9 ASSERT OK）。
- 数据点：S1=2；S2=68；S3 exact=3（1 发送 + 2 接收）；S6 BL/B→0x40D73BF8=0、→0x40D75B44=[0x4100CBA0]、→0x40D75C0C=[0x4100CA88]、→0x40C0020C=103；S7 confirmed=6。
