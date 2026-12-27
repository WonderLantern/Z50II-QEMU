# Workpack M4-1o · DeepSeek 纯静态单点：`FrontEndService` (`0x41002228`) `state 0→1→2` 触发条件

## 1. 背景与唯一问题

`M4-1n` 静态证实：EG 锁定首拍的 `bit 92 (0x5c)` 唯一现实清零路径是 **`FrontEndService.c`** 的 7 态机 `[0x0A03F548B0]` 经 `0x41002228(w0=event)` 完成 `state 0 → state 1 (event 0) → state 2 (event 1)`，从而使 `0x40FFD018` (`cmp #2`) 通过并调用 `0x40FFD048 → clrA(92)`。
- `event 0 (0→1)` 调用点：`0x41001F64`, `0x41006348`, `0x410070E0`, `0x41007CB0`
- `event 1 (1→2)` 调用点：`0x41004858`（函数 `0x410046F4`）, `0x41004C4C`（函数 `0x410048F4`）, `0x4100750C`（函数 `0x41006D50`）

请用 **1 个 Python 批处理脚本**在 `eg2295_0103d0.bi` 中查清：
1. 上述 3 个触发 `event 1 (1→2)` 的函数（`0x410046F4`、`0x410048F4`、`0x41006D50`）各自是在什么消息/回调/条件下被调用的？
2. 4 个触发 `event 0 (0→1)` 的调用点（`0x41001F64` / `0x41006348` / `0x410070E0` / `0x41007CB0`）各自依赖什么外部或内部条件（例如传感器上电、镜头通信、`CaptureSequence` 同步、还是某个 MMIO/事件位）？
3. 明确回答：**在当前 Z50II QEMU 仿真环境中，要让 `FrontEndService` 从 `state 0` 走到 `state 2` 清掉 `bit 92`，缺少哪一个具体的硬件或协议响应？**

## 2. 强约束

- **单批脚本原则**：仅写 **1 个 Python 批处理脚本**（放 `.local/m4-1o/`，禁止多脚本串行探索）。
- **纯静态只读**：禁止启动 QEMU；禁止修改 `qemu/`、`tools/`、`project/roadmap.json`。
- **独立 worktree**：基于 `main` 最新提交创建 `../z502-c103-m4-1o`（分支 `m4/frontend-state2`）。
- **零泄密**：严禁把原始固件字节、密钥或私密路径写入 Git 跟踪文件。

## 3. 交付物与验收

- `docs/evidence/M4-1o-frontend-state2.md`（≤ 55 行，清晰列出 `0→1` 与 `1→2` 的精确触发消息/事件/硬件条件）
- `workpacks/M4-1o-deepseek-deliverable.md`（≤ 20 行回执）
- `.local/specs/M4-1o-frontend-state2-spec.md`（纯规格表，不入 Git）
- 运行 `python tools/check_project.py` → `check_project: PASS` 后提交分支并回报。
