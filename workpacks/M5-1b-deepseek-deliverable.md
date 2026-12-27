# M5-1b DeepSeek 交付回执（交总控验收）

- 工单：`workpacks/M5-1b-deepseek.md` · 等级：STATIC_DERIVED · diagnostic_only · 2026-12-24
- 分支 m5/battery-full-spec · worktree ../z502-c103-m5-1b · 基线 main 776f537
- 产出：docs/evidence/M5-1b-battery-full.md；.local/specs/M5-1b-battery-full-spec.md；.local/m5-1b/ 探针脚本
- 未启动 QEMU、未改 qemu/、未改 project/roadmap.json

## 核心结论
1. 112B SPI4 电池帧 → 0x40E84D08 的 0x430F0010 分支 → memcpy 0x94B → SOURCE 0x0A03CAEE4C → 0x40E85F48 构造器 → TARGET 0x0A03CAEDC0。
2. 0x0A03CAEE1C (+0x5C) 写点 0x40E861F4（源 SOURCE+0x69/0x71）；0x0A03CAF3EC 写点 0x40E87264/0x40E872BC/0x40E875AC（同构造器）。
3. 满电：level A(SOURCE+0x28/0x2C)=0→表B 100；pct SOURCE+0x69/0x71=100；valA SOURCE+0x40/0x44=100；电压候选 SOURCE+0x48→+0x38=8200；SOURCE+4=0→pwr_state1；level<5 正常。
4. 0x1508004c/0x15080058：0x40C07CB4 的 0x40C07BC0 RAM dump 快照拷贝循环只读 4B；非轮询位、非配置寄存器；读回 0；z63 头 0x15080000 窗口无此二偏移。

## 验证
- python tools/check_project.py → PASS
- 未启动 QEMU；未改 qemu/、project/roadmap.json；无固件字节入 Git
