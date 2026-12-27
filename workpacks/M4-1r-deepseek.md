# Workpack M4-1r · DeepSeek 极速窄域静态：谁调用 `0x40FFD048`（`clrA(92)`）？

## 1. 背景与唯一问题（1 分钟速查，严禁全图 80 MB 扫描！）

- `M4-1q` 活体实测已经证实：`FrontEndService` (`[0x0A03F548B0]`) 在冷启动时**已经顺利进入 `state 2`**，两次 `0x0A03F54758` 等待均返回 `1`（成功）！
- `M4-1l` 已定位 `clrA(92)` 在 **`0x40FFD048`**（前置 `0x40FFD018` 检查 `[0x0A03F548B0] == 2`，现已满足），但冷启动期间 `clrA(92)` 从未被调用。

**唯一问题**：在 `eg2295_0103d0.bi` 中，包含 `0x40FFD048` 的函数入口地址是什么？**是谁、在什么事件/消息/条件下调用这个函数的？**

## 2. 强约束（防止超时，必须遵守！）

- **严禁扫描整个 80 MB 镜像！** 只反汇编 `0x40FFC800..0x40FFD200`（找函数入口），并仅在 **`0x40FE0000..0x41020000`（256 KB 邻域）** 内搜索对该入口的 `BL`/`B` 直接引用，以及在 `.rodata`/表区搜索其 8 字节函数指针（用 `bytes.find` 毫秒级完成，严禁逐条 AArch64 解码全图！）。
- **单批脚本原则**：仅写 **1 个 Python 脚本**，运行时间必须 **< 5 秒**！
- **纯静态只读**：禁止启动 QEMU；禁止修改 `qemu/`、`tools/`、`project/roadmap.json`。
- **独立 worktree**：基于 `main` 最新提交创建 `../z502-c103-m4-1r`（分支 `m4/clr92-caller`）。

## 3. 交付物与验收

- `docs/evidence/M4-1r-clr92-caller.md`（≤ 40 行，明确给出函数入口、调用者/分发消息号与触发条件）
- `workpacks/M4-1r-deepseek-deliverable.md`（≤ 15 行回执）
- 运行 `python tools/check_project.py` → `check_project: PASS` 后提交分支并回报。
