# M4-2a DeepSeek 交付回执（交总控验收）

- 工单：`workpacks/M4-2a-deepseek.md`（纯静态单点核对：C1.03 HE 编码器 TENC/TDEC MMIO 基址、INTID 与参考差异）
- 等级：diagnostic_only（STATIC_DERIVED）· 2026-12-23
- 分支 m4/tenc-he-spec · worktree ../z502-c103-m4-2a · 基线 main db6be1e
- 产出：docs/evidence/M4-2a-tenc-he.md（36 行）；.local/specs/M4-2a-tenc-he-spec.md；.local/m4-2a/verify_m4_2a.py

## 核心结论
1. TENC：描述符 0x0a02da0a98，id 0x1fb，W1 0x152c0000 / W2 0x15ac0000，init 0x40c30e50，handler 0x40c30ee0，INTID 0x10b。
2. TDEC：描述符 0x0a02da0a70，id 0x1fa，W1 0x15300000 / W2 0x15b00000，init 0x40c30664，handler 0x40c306f4，INTID 0x10c。
3. 4 基址/2 id/2 INTID 与 z63 头全同（Z6III/Zf 一致）；4 窗口各 0x1000。
4. 非完全同构：C1.03 TENC 多 9 个 offset（W1 0x400/0x414/0x554/0x558；W2 0x58/0x84/0x100/0x11c/0x120）；其余 99/99 + 15/15 同。
5. 幅面/位深/HE 档位：TENC/TDEC 块内无 5600×3728/14-bit 常量；0x548/0x54c 为调用方宽高字段，0x554 4-bit 为位深候选（未证）。
6. 工单所引 nikon-z9-tenc.h 不存在，实际参照为 z63 命名头（Z6III）；z50ii-c103.json 无 MMIO/INTID 符号。

## 验证
- python .local/m4-2a/verify_m4_2a.py → VERIFY PASS
- python tools/check_project.py → check_project: PASS
- 未启动 QEMU；未改 qemu/、project/roadmap.json；无固件字节入 Git。
