# M3-3n DeepSeek 交付回执

- 工单 workpacks/M3-3n-deepseek.md · 2026-12-24 · 分支 m3/mcu-0x803bb65-root · worktree ../z502-c103-m3-3n · 基线 main 92a99c4
- 产出：docs/evidence/M3-3n-mcu-0x803bb65.md（36 行）；.local/specs/M3-3n-mcu-0x803bb65-spec.md（未入 Git）；本回执
- 未启动 QEMU，未改 qemu/ 与 project/roadmap.json；已按指示暂停 M3-3m（未提交）

## 核心结论
1. 0x803bb65 的日志不是引脚/TIM 检查：0x803bb38 在 0x803bb4a 调 0x804c8c0 做 memcmp，把入参块（r4）头 4 字节与 [0x803bdc8]=0x43415043（"CPAC"）比；相等才 cbz 到 0x803bb66 成功拷贝。
2. 不相等 → 0x803bb50 拷 0x8050b40 的 0x60 B 默认模板 + 0x8021448(0x2712=10002, 0) → LR=0x803bb65；随后 1.950067 s 发 9/2/1 载荷 01 00 00 00 06（status=6）→ EG 0x39。
3. QEMU STM32 侧条件：令 r4 指向的 4 字节 == 0x43415043（43 50 41 43）→ 走 0x803bb66 成功路 → 无 0x2712 日志 → 才可能 status=0。判据不读任何 GPIO/TIM，PC9/PC11 无关。

## 验证
- python tools/check_project.py → PASS（见提交）。
