# M3-3q DeepSeek 交付回执

- 工单 workpacks/M3-3q-deepseek.md · 2026-12-24 · 分支 m3/mcu-0x0803c176-mask · worktree ../z502-c103-m3-3q · 基线 main 6e55c68
- 产出：docs/evidence/M3-3q-0x0803c176-mask.md（33 行）；.local/specs/M3-3q-0x0803c176-spec.md（未入 Git）；本回执
- 仅 1 个 Python 脚本 .local/m3-3q/disasm_224.py 一次性反汇编 224 B；未启动 QEMU，未改 qemu/ 与 project/roadmap.json

## 三答
1. 0x08032c75 两次读 GPIOC IDR 的掩码：1<<9（0x200）与 1<<11（0x800），即 PC9 / PC11。
2. 0x0803c176 取 6 的精确条件：0x0803c150 的 r4 bit0==1 进块，且 0x0803c162 bl 0x803bed4 返回 0（0x0803c166 cbz 落到 0x0803c172）→ 0x0803c176 ldr [0x08050b3c]=6。0x803bed4(0)==0 ⇔ (0x8032c80(),0x8032c8c()) != (0,0)（0x8050bac[0:2]）。
3. 走正常分支（不取 6）的物理电平：PC9=1、PC11=1 双高（1/1）→ helper (0,0) → 0x803bed4 返 1 → 0x0803c166 不跳 → 0x0803c168。0/0、0/1、1/0 均取 6。

验证：python tools/check_project.py → PASS（见分支提交）。