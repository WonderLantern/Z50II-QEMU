# M3-3d DeepSeek 交付回执（交总控验收）

- 工单 workpacks/M3-3d-deepseek.md · 2026-12-24 · 分支 m3/err-code-and-lens-sio · worktree ../z502-c103-m3-3d · 基线 main 059b55c
- 产出：docs/evidence/M3-3d-err-and-lens-sio.md（40 行）；.local/specs/M3-3d-err-and-lens-sio-spec.md；本回执
- 未改 qemu/、project/roadmap.json；未提交 .local/ 与二进制

## 核心结论
1. C1.03 camera-error 记录函数入口 0x40E9C9F8（z63 sub_40EB1414 同型；hook 点 0x40E9CA08；0x11c/0x2520/0x44 同形）
2. 通用入口 0x40F1B088（=z63 sub_40F35AD4）尾部 0x40F1B1B4 BL 0x40E9C9F8，调用者 PC（LR）=0x40F1B1B8
3. 冷启动 Err 实测 code=0x39（x1=1 x2=1 x3=0x43c6），上一级 0x40F12674 → LR 0x40F12678
4. 退出 MENU 实测 code=0x34，同一 0x40F1B1B8；上一级 0x40F1F920→0x40F1F8C8(x0=0)→表[0]=0x34，来自 0x40F1A26C
5. 清 Err（full→HUD）实测 code=0x0，from 0x40F13388（BL 0x40F13384）
6. 子系统 = CaptureSequenceService（0xA02AF2331 → "CaptureSequenceService.c"）；不是快门电机/位置传感器步进
7. 镜头 SIO：C1.03=5（0x0E700500）≠ Z63=3；RDY=pin41/port3 bit10/EXT_INT_10、REQ=pin58/port4 bit11 与 Z63 一致（0x4856BF8 行41/58）
8. QEMU 的 z63 lens 模型固定 Z63_LENS_SIO=3 → SIO5 无对端 → 有效镜头帧 0；为 z502 改 SIO5（RDY/REQ 不改）

## 验证
- WSL 30s 冷启动 z63log-c103 call=0x40e9c9f8:0x40f1b088 → call pc=0x40e9c9f8 x0=0x39 ... from=0x40f1b1b8
- HUD→MENU→MENU → call pc=0x40e9c9f8 x0=0x34 ... from=0x40f1b1b8；同 run x0=0x0 ... from=0x40f13388
- python tools/check_project.py → PASS

