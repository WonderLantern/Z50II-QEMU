# M4-1n DeepSeek 回执

分支 m4/bit92-and-pin1c · 基线 main bd541bf · worktree ../z502-c103-m4-1n · 纯静态，未启动 QEMU，未改 qemu/、tools/、project/roadmap.json。
产出：docs/evidence/M4-1n-bit92-and-pin1c.md（24 行）；.local/specs/M4-1n-bit92-and-pin1c-spec.md；.local/m4-1n/batch_m4_1n.py（单批）→ .local/m4-1n/batch_m4_1n.out（214 行，S1/S2 asserts OK）。

① 0x0A03F548B0：全图 mov/movk 构建 5 块，唯一写者 0x41002268（0x41002228 的 state 转移，表 0x0A02AE6204 7×9、跳表 0x0A02AE5FE8）；非自环进 state2 只 (1,1)，三个 w0=1 调用点 0x41004858/0x41004C4C/0x4100750C；x3 0x0A02AE6BF1="FrontEndService.c" → 是 FrontEndService 7 态状态机状态字。
② 0x40D73888(0x3e7)：字节状态表 getter，表 0x0A035B2E98（0x1fffc B，0x40D739A4 memcpy 初值，[0x3e7]=0）；写表唯一入口 0x40D73900 的 14 个直接分支 w0 全非 0x3e7 → 静态未发现置 1 的直接写者，11 个 0x3e7 读点全是 ==1 条件。
③ [0x2001B230+0x1C]：0x08032B48 movs r0,#0x68 → 0x80404D0 → 0x8021134 → 0x08032B52 str [r4,#0x1c]；0x2000E49C 对象 = id 0x68 / nameptr 0x2000F61A / GPIO 0x40021800 / mask 0x100 → PG8（GPIOG pin8）。
④ 结论：PG8 与 M3-4c SYSCFG_EXTICR3=6 一致；早期 M3-3a 的 PG7 误标更正，M3-4b 的 EXTICR3=0 是未配置快照。
验证：python tools/check_project.py → check_project: PASS；已提交分支 m4/bit92-and-pin1c。