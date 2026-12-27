# Workpack M3-3m (DeepSeek) — 5 分钟单脚本批量反汇编：`ex2295` 处理 `family=9 kind=2` 命令 `0xf1` vs `0x00`

> **原则**：**严禁每查 1 个地址写一个 `pN.py` 刷几十回合！** 请用 **1–2 个 Python 批量反汇编脚本** 一次性查完 5–10 个关联函数再汇总结论（预计 4–5 分钟）。**不跑 QEMU、不改 `qemu/`、不改 `project/roadmap.json`**。
> **工作区**：独立 worktree `../z502-c103-m3-3m`（分支 `m3/ex2295-fam9-cmd00`，基于最新 `main`）。

## 1. 精确锚点与唯一目标

`M3-3k` 实测证实：
- `ex2295_010300.bi` 在 `10.459s` 收到 `family=9, route=1, kind=2`（`payload[4]=0xf1`）时**立刻回复 `family=9, route=1, kind=3`**；
- 在 `25.181s` 收到 `family=9, route=1, kind=2`（`payload[4]=0x00`）时**未回复 `kind=3`**，导致 3000ms 超时 `0x34`；
- 在冷启动 `1.857s` 时 `ex2295` 主动发出 `family=9, route=2, kind=1` 触发 `0x39`。

请用批量脚本在 `ex2295_010300.bi` 中一次性定位并回答：
1. **搜索常量 `0xf1`**（以及 `family=9` 的命令分发器），找到区分 `0xf1` 与 `0x00` 的分支函数；
2. **`0x00` 分支在等什么精确硬件/事件条件**才发回 `kind=3`（例如：快门驱动前检查哪几个引脚/定时器/状态标志？为什么 `M3-3e` 显示 `TIM2/TIM3 CCR2` 全程为 0？）；
3. **冷启动发出 `family=9, route=2, kind=1`（`0x39`）的函数**在初始化时检查了哪一个引脚/外设导致发出错误码 `0x39`。

## 2. 交付物（极简）

1. `docs/evidence/M3-3m-ex2295-fam9.md`（≤ 55 行）。
2. `.local/specs/M3-3m-ex2295-fam9-spec.md`（无敏感词纯规格表）。
3. `workpacks/M3-3m-deepseek-deliverable.md`（≤ 20 行回执）。

## 3. 约束

- 禁止启动 QEMU、禁止修改 `qemu/` 或 `project/roadmap.json`。
- 完成后运行 `python tools/check_project.py` → PASS，在分支 `m3/ex2295-fam9-cmd00` 提交。
