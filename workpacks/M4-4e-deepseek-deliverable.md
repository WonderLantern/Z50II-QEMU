# M4-4e · 回执（DeepSeek 纯静态窄域）

- 工单 workpacks/M4-4e-deepseek.md · 分支 m4/ce8470-state-machine-static · worktree ../z502-c103-m4-4e · 基线 main af1a1f6。
- 单脚本 .local/m4-4e/batch_m4_4e.py → .local/m4-4e/batch_m4_4e.out：1.080 s <5 s，43 CHECK ALL PASS；纯静态只读（未启 QEMU，未改 qemu/、tools/、tests/、project/roadmap.json）；只扫 0x40F70000..0x40FB0000 256 KB。
- **Q1**：0x0A03CE8470 是 EG RAM 独立软件状态机对象（16 word，state 0..5）。全图 30 个指针构造点全在窗内。只有 2 条 store 写 +0x10：0x40F9B394 str w20→4（state==3→4）与 0x40F9B6C4 str w19（0x40F9B61C(w0) 的 6 个调用点：0x40F82930→1、0x40F82AAC→2、0x40F82BAC→3、0x40F7D828→2、0x40F82D34→0、0x40F9E890→5）。
- **Q1 门**：0→1 回调 0x40F828CC 过 0x40F82538==1（首检 state==0）→0x40F8292C w0=1；1→2 0x40F82A6C(state==1)→0x40F82AA4 w0=2；2→3 0x40F82B7C(state==2)→0x40F6B898(9)→0x40F82BA8 w0=3→b 0x40F9B334；3→4 0x40F9B334(state==3 + 0x40F7CE80 + 0x40FA437C bit0 + 0x40FA1F14(0x12))→0x40F9B394。
- **Q2**：0x40F93D80 唯一引用 0x40F76A1C（0x40F7672C 块内）→0x40F771E4 bl 0x40FA12D8 回调注册；0x40F82B7C 唯一引用 0x40F82B40（fn 0x40F82B24）→bl 0x40FA12D8；上游 0x40F82B24←0x4039D760(0x4039D72C)←0x4046F290(0x4046EDFC fn)。
- **Q3**：0x40F75054 header 的 4 个 br x8 中只有 0x40F751AC 窗（w8=w0+0xFBD8FEFF; cmp #0xf; x9=0x0A02AE1100）匹配：w0=0x04270101..0x04270110，index0=0x44C8EDC0[43]=0x40F7672C。更正 M4-3h：43 项窗只到 [42]；[43] 属 0x40F751AC 窗首项 ⇒ 0x04270101⇒0x40F7672C（冷启 1 次）。
- 交付：docs/evidence/M4-4e-ce8470-state-machine.md（30 行 ≤45）· python tools/check_project.py PASS · 已提交。