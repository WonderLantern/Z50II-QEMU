# M4-5q · 0x0A035D2EA0 事件 bit2/bit5 置位源 × 0x40D73BF8 块内分支闸 × 0x041E0002 发送位（纯静态）

- 2026-12-25 · 分支 m4/0a035d2ea0-bit2-bit5-static · worktree ../z502-c103-m4-5q · 基线 main fbf1d25 · 纯静态只读（未启 QEMU；未改 qemu/、tools/、tests/、project/roadmap.json）
- 输入 eg2295_0103d0.bi 80,017,781 B（base 0x40160000，sha256 824b1cfb…）· 单脚本 .local/m4-5q/batch_m4_5q.py → .local/m4-5q/batch_m4_5q.out（1.128 s < 5 s，76/76 CHECK ALL PASS）· 19 个 capstone 窗最大 0x418 B（总 0x19AC B），全图 numpy 位扫（BL 332812 条），无 80 MB 线性反汇编

## §1 谁对 0x0A035D2EA0 的 event group 置 bit2(0x4)/bit5(0x20)：全图恰 2 个 setter

| 项 | 证据（脚本断言） |
|---|---|
| event group 地址 | 0x40C0020C 内 0x40C00224 `add x0,x20,#0x38` → 0x40C00230 `bl 0x40D308E4` ⇒ **0x0A035D2EA0+0x38=0x0A035D2ED8**；0x40C002A0=`add x0,x0,#0x38; b 0x40D309B4`=置位（0x40D309CC `ldr w0,[x20]`→0x4017B79C/0x4017B5DC），0x40C002A8→0x40D309F0=清位。0x40D73B74: 0x40C01234(0x10070)→x3；0x40D73BA8 w2=0x3f、0x40D73BAC `bl 0x40C0020C(0x0A035D2EA0,0x40D73BF8,0x3f,handle)`；0x40D73BB0 0x0A035D2EF8→0x40D308E4(0x0A02AFC7E0) |
| 0x0A035D2EA0 构址 6 处 | 0x40D73B88 注册；0x40D74D50 bit0 setter 0x40D74D4C→w1=1@0x40D74D74；**0x40D75B94 bit2 setter 0x40D75B44→w1=4@0x40D75BBC→0x40D75BC8 bl 0x40C002A0**；**0x40D75C5C bit5 setter 0x40D75C0C→w1=0x20@0x40D75C84→0x40D75C90 bl 0x40C002A0**；0x40D769D0 bit3 setter 0x40D76954→w1=8@0x40D769F4；0x40D77070 state setter 0x40D77050→0x40D32328 非事件；无 u64 字面量、无 0x0A035D2ED8 直接构址 |
| setter 内部门 | 0x40D75B78/0x40D75C40 `ldr w8,[0x0A035D2F20]`（0x40D75B68/0x40D75C30 构）`cmp w8,#1; b.eq`→延迟返 0；0x40D75B84/0x40D75C4C `ldr x8,[x20]; cbz`→空参返 0；成功路 [0x0A035D3070]=[arg0]、[0x0A035D3078]=arg1（=0x40FFC7FC，0x4100CB8C/0x4100CA74 构）后 w0=1 |
| 调用者 | 0x40D75B44←BL 唯一 0x4100CBA0；0x40D75C0C←BL 唯一 0x4100CA88；同属 0x4100C9E8（`sub sp,#0x40`，x19=obj）｜0x4100C9E8 BL 恰 2：0x40FFC198 / 0x40FFE5B0（均前有 0x4100C5C0(x19,0x80)） |
| 触发源 | 0x40FFE5B0∈0x40FFE3A8 message switch：0x40FFE548/54C 构 0x0411000A→0x40FFE550 cmp w0 → 支路（FrontEnd 消息 0x0411000A，M4-1w 85 次）；0x40FFC198∈0x40FFA658（事件组 0x0A03F546B0 的 handler）bit14 支 0x40FFBAA0 `tbnz w19,#0xe`（M4-1w 0 次；bit14 由 0x40FFF88C/0x40FFF980 @0x04220005 置，M4-1z）。纯软件消息，无 GPIO/ISR/MCU 直连。 |

## §2 0x40D73BF8 的 bit2/bit5 块内分支（0 gate）

- 入口分派: 0x40D73C88 `tbnz w19,#2`→0x40D73CF4；0x40D73C8C `tbnz w19,#5`→0x40D746C4；0x40D73C90 `tbnz w19,#3`→0x40D74B30；0x40D73C18 `tst w19,#0x3f`、0x40D73C1C b.eq→0x40D73CD4。w20=0x041E0001 @0x40D73C80/84。发送 0x40D74688（mov w0,w20；mov x1,x24）与 0x40D74AEC（mov w0,w20；mov x1,x23），都 0x40D74690/0x40D74AF4 `ldr x8,[0x0A035D3078]`→0x40D74694/0x40D74AF8 blr x8
- CFG: 0x40D73CF4..0x40D74690 内 18 个条件支，18/18 两支均可到 0x40D74688（reach 651 节点）；0x40D746C4..0x40D74AF0 内 6 个，6/6 两支均可到 0x40D74AEC（reach 935）；0 个 gate；前向闭包无到 0x40D73CD4 或 ret 的预发送出口 ⇒ 块内无第二道门。
- bit2 18 支（地址=条件；条件为取『不跳过』一臂的判读）: 0x40D73DB8 b.ne [x23+0x4C]==2；0x40D73DC4 b.hi [x27]<=6；0x40D73FC4 b.ne [x23+0x4C]==2；0x40D73FE8 cbz [sp+0x4AC]；0x40D73FF4 b.ne [x23+0x4C]==2；0x40D740D0 b.ne [0x0A035D2F10]==2；0x40D740FC b.eq [x27+0x10]==-1；0x40D74288 b.ne [x26+0x10]==-1（0x40D74140 cmn 复用）；0x40D74294 b.ne [S+0x1ACC]==1；0x40D743EC cbz [S+0x1B30]；0x40D74484 b.ne [S+0x1B10]==0x10；0x40D74490 b.ne [S+0x1B2C]==1；0x40D74568 cbnz [x23+0x4C]；0x40D74578 cbz 0x40D784B0()==0；0x40D745D0 cbz [x23+0x1E]；0x40D745F0 b.ne [x23+0x4C]==2；0x40D745F8 cbz [x24+0x210]；0x40D74634 b.ne [S+0x1B2C]==1
- bit5 6 支: 0x40D747F4 b.ne [0x0A035D2F10]==2；0x40D74820 b.eq [x26+0x10]==-1；0x40D749AC b.ne [x25+0x10]==-1（0x40D74864 cmn 复用）；0x40D749B8 b.ne [S+0x1ACC]==1（b.ne→0x40D74BFC→0x40D74C00 b→0x40D749C0 回路仍到 send）；0x40D749FC cbz [S+0x1B30]；0x40D74A9C b.ne [S+0x1B2C]==1
- （S=[obj+0xA58]；bit2 块 S 指针 x23、bit5 块 x24。全部条件支两臂均汇合，仅选可选数据填充路径）

## §3 0x041E0002 的发送位 = bit3

- 0x40D73BF8 内提 w20 的指令仅 5 条: 0x40D73C80 mov w20,#1 → 0x40D73C84 movk w20,#0x41e,lsl#16（=0x041E0001）；0x40D74688 / 0x40D74AEC 的 mov w0,w20（bit2/bit5→0x041E0001）；0x40D74BA0 `add w0,w20,#1`（=0x041E0002）。
- 0x40D74BA0 ∈ bit3 块（0x40D73C90 tbnz w19,#3→0x40D74B30）: 0x40D74BA8 `ldr x8,[0x0A035D5260]`; 0x40D74BAC blr x8；槽 [0x0A035D5260] 由 bit3 setter 0x40D769D0 块写（0x40D769F0 str x21,[x8]）。
- ⇒ 0x041E0002 只由 bit3 发（M4-5m 42 次=w19 bit3）；bit2/bit5 的 0x041E0001 从未发出（0 次）。全图 movz/movk 构 0x041E0002 的 7 个序列点均非 0x40D74BA0（该点靠 add 得）。

- 复算: python .local/m4-5q/batch_m4_5q.py → .local/m4-5q/batch_m4_5q.out（1.128 s，76/76 CHECK ALL PASS）
