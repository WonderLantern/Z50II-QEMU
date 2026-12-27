# M4-8h (Qwen4 GSQ · 纯静态 < 5 s)：穷举全部 `power-hold` 拉低点、`RAMDMP` 上层调用链与 `port 3 bit 6` 触发源

## 背景（基于 `main@fdbfeed`）
- `M4-8e` 已扫描出 `eg2295_0103d0.bi` 中全部 203 条 `BL 0x40c161a4`（其中 126 条 `w1=wzr`），并确认 `0x40c083d8` 属于紧急断电状态机 `0x40c08270`（判据为 port 3 bit 6 连续 10 次为 1）。
- 但 QEMU 实测中没有任何外设驱动 `EXT_INT_6` / `port 3 bit 6`，却仍在拍完第 1 张照片约 16 秒后稳定执行：`NOR +0x5980000` → `RAMDMP (0x40c07cb4)` → `NOR +0x5a00000` → `pc=0x40c161e0` 拉低 `port 3 bit 11`（`power-hold`）。
- 必须在纯静态 `< 5 s` 内彻底二选一钉死真实触发原因。

## 目标（纯静态，单脚本 `.local/m4-8h/batch_m4_8h.py` 耗时 < 5 s，严禁启动 QEMU）
1. **穷举全部拉低 `power-hold`（`port 3 bit 11` / 句柄 `0x2a`）的调用点**：
   - 在全部 126 条 `w1=wzr` 的 `BL 0x40c161a4` 调用点中，回溯每条 `BL` 前 12 条指令内 `x0` 的来源地址/全局指针，**完整列出所有传入 `0xa02c38438`（或其它 `0x2a` 句柄）的调用点**；
   - 同时扫描是否还有直接向 `0x0d15100c` 写 `0x08000000`（拉低 bit 11）的函数（例如 Z50II 版的 `sub_4019502C` 待机断电 / `sub_4009360C`）。
2. **反查 `0x40c07bc0`（RAMDMP）全部 6 个调用点（`0x40c07d44/7d9c/7e70/8080/80bc/814c`）的上层调用者**：
   - 明确哪一个上层函数按顺序触发「保存 NOR `+0x5980000` → `0x40c07bc0`（RAMDMP）→ 保存 `+0x5a00000` → 拉低 `power-hold`」，并写出该函数被调用的精确条件（是正常待机 `c3`、还是异常/看门狗、还是 `0x40c08270`）。
3. **核对 `0x0d15100c bit 6` 的初始值与 `0x40c163e8` 回调注册机制**：
   - 查明 `eg2295_0103d0.bi` 初始化 `0x0d15100c` 时的初始 32-bit 写入值（`bit 6` 是 0 还是 1？）；
   - 简短反汇编 `0x40c163e8`（≤ 40 条指令），明确 `{1, 0x40c08270}` 注册的是上升沿中断（EXT_INT_6）还是定时轮询回调。

## 硬约束
- 独立 worktree：`git worktree add ../z502-c103-m4-8h -b m4/power-hold-exact-trigger main`（基线 `main@fdbfeed`）
- 仅写单一脚本 `.local/m4-8h/batch_m4_8h.py`（耗时 < 5 s），不修改 `qemu/`、`tools/`、`tests/`、`project/roadmap.json`。
- 交付文件：
  - `docs/evidence/M4-8h-power-hold-exact-trigger.md`（≤ 55 行，表格化，最后给出明确的一句话 QEMU/测试侧修复建议）
  - `workpacks/M4-8h-qwen-deliverable.md`（≤ 15 行回执）
- 运行 `python tools/check_project.py` 确认 PASS 后提交分支。
