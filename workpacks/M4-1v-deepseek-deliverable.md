# M4-1v · 回执（DeepSeek 极速窄域）

- 工单：workpacks/M4-1v-deepseek.md · 分支 m4/caller-4100ca88-cba0 · worktree ../z502-c103-m4-1v · 基线 main f98b3a4。
- 单脚本 .local/m4-1v/batch_m4_1v.py → batch_m4_1v.out：**0.76 s <5 s，ASSERT OK**（S1..S9）；纯静态只读，仅 eg2295_0103d0.bi，4 KB + 20 KB 窄域，未启动 QEMU，未改 qemu/、tools/、project/roadmap.json。
- **Q1**：0x4100CA88/0x4100CBA0 同属一个函数，入口 **0x4100C9E8**；调用者全图唯二 **0x40FFC198** 与 **0x40FFE5B0**（0x40FFE3A8 内），调用点前均为 `bl 0x4100B538(同 obj)`，无字面指针引用。前置：S[0x14]/S[0x17]/S[0x15]/[x19+0x1E]/0x0A03F568F0 标志链 + **0x4100C5C0 一次性槽**（0x0A03F56E00 槽 7，占位返 0 即跳过）+ [0x0A035D2F20]!=1。
- **Q2**：[0x0A035D2F20] 写者（20 KB 内）：**写 1 = 0x40D73D78（bit2 处理块）与 0x40D74750（bit5 处理块）**，均在处理器 0x40D73BF8 内；**写 0 = 0x40D74EBC**（teardown 0x40D74D80，唯一调用者 0x4100188C）；另写 2 = 0x40D7402C/0x40D74B28（≠1 不触发延迟）。读端恰两 setter：0x40D75B78/0x40D75C40。
- 交付：docs/evidence/M4-1v-caller-4100ca88-cba0.md（29 行 ≤45）· check_project PASS · 分支已提交。
