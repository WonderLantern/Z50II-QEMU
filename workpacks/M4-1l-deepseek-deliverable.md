# M4-1l DeepSeek 回执

分支 m4/bit92-123-root · 基线 main d8c43f3 · worktree ../z502-c103-m4-1l · 纯静态，未启动 QEMU，未改 qemu/、tools/、project/roadmap.json。
产出：docs/evidence/M4-1l-bit92-123-root.md（25 行）；.local/specs/M4-1l-bit92-123-root-spec.md；.local/m4-1l/batch_m4_1l.py（单批）→ .local/m4-1l/batch_m4_1l.out（866 行）。

① bit 92：0x40FFC464 全 320 条；w0==2 支路 0x40FFC48C–0x40FFC530 → 0x40FFC4E0 bl 0x40EA17DC → [x0] 槽 w0=0x5c → setA(92)（无条件）。0x41037830 恒 1（0x4104C618 只落 0x140C 两字节）→ 0x3A3D 死路（更正 M4-1j）；0x40E91944 查 0x0400270A → t=1.126s 返 0 → 打 0x3A4B。
② bit 92 清零：0x40FFD06C / 0x40FFE064 两条（先 0x40FE16E4(0x0400270A,1) 置 1）→ facade [x0+8] 槽 → clrA(92)；另 0x41002774/0x41002AC4/0x41006E28 的 0x5c 是 setA(92)，非清。
③ bit 123：x20=0x0A03CD0B638（0x40F0ED64）。0x40F0F174 只经 w19=0x1000 → [x20] 状态 0 → 0x40F0ED98…0x40F0EE64 → 0x40F0F174（w19=0x800 不可达，更正 M4-1j）；[x20+0x3c]/[x20+4] → 2/3 → bl 0x40F1A144 → 0x40EA17DC [x0] 槽 → setA(0x7b)。
④ bit 123 清零：0x40F16E24（0x40F16340 switch w0=0x03030004）→ [x0+8] 槽 → clrA(123)。写者 0x40F042C8（0x400022B→[+0x3c]、0x4000012→[+4]）/0x40F17AE8 memcpy 0xe0；与 9/1/2/快门/镜头/SNOR_USER 无关。
验证：python tools/check_project.py → check_project: PASS；已提交分支 m4/bit92-123-root。
