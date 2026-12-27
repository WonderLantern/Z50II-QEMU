# Workpack M3-3q (DeepSeek) — 2 分钟微距反汇编：`0x08032c60..0x08032cb0` 与 `0x0803c100..0x0803c190`（共 224 字节）

> **原则**：**只用 1 个 Python 脚本反汇编总共 224 字节**（`0x08032c60..0x08032cb0` 和 `0x0803c100..0x0803c190`），严禁写多个 `pN.py`！预计 **2 分钟**交卷。**不跑 QEMU、不改 `qemu/`、不改 `project/roadmap.json`**。
> **工作区**：独立 worktree `../z502-c103-m3-3q`（分支 `m3/mcu-0x0803c176-mask`，基于最新 `main`）。

## 1. 精确现场（`M3-3p` 实测）

- `1.861638s` 与 `1.861710s`：`LR = 0x08032c75` 连续两次调用 `0x0804374c` 读 `GPIOC IDR = 0x1b12`（此时 `GPIOC MODER = 0x4444a1a4`，`PC6/PC7` 为 AF 模式 `10`，`PC9/PC11` 为输出 `01`）。
- `1.861908s`：`0x0803c176` 从 Flash `0x08050b3c` 读出 `6` 写入栈 → 成为 `9/2/1 status=6` → EG 报 `0x39` Err。

## 2. 唯一要回答的 3 个极简问题

1. **`0x08032c75`（`0x08032c60..0x08032cb0`）两次读 `GPIOC IDR` 时，实际检查的是哪两个 bit 掩码**（例如 `1<<6` / `1<<7` 还是别的位）？
2. **`0x0803c100..0x0803c190` 中，是什么精确条件导致它走向 `0x0803c176` 取出 `6`**？
3. **那两个 `GPIOC` 引脚读成什么物理电平组合（`0/0`、`0/1`、`1/0`、`1/1`）时，`0x0803c100..0x0803c190` 会走正常分支而不取出 `6`**？

## 3. 交付物（极简）

1. `docs/evidence/M3-3q-0x0803c176-mask.md`（≤ 40 行）。
2. `.local/specs/M3-3q-0x0803c176-spec.md`（无敏感词纯规格表，供 ChatGPT 改 3 行 C 代码直接修复）。
3. `workpacks/M3-3q-deepseek-deliverable.md`（≤ 15 行回执）。

## 4. 约束

- 禁止启动 QEMU、禁止修改 `qemu/` 或 `project/roadmap.json`。
- 完成后运行 `python tools/check_project.py` → PASS，在分支 `m3/mcu-0x0803c176-mask` 提交。
