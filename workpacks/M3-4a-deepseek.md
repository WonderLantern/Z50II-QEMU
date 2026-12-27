# Workpack M3-4a · DeepSeek 纯静态单点：`0x08033CEC` 回调触发条件 × `0x40F871D8` (`bit 92`) 语义

## 1. 背景与两个极窄的最终静态问题

`M3-3z` 活体探针已给出铁证：
1. **MCU `0x34` 阻塞（退 MENU / 原厂格式化 SD）**：`DspDa`（`0x080326C0`）已顺利走到 `state=4`，**唯一缺失的是 `bit12 (0x1000)`**；而 `bit12` 仅由 `McMngFlg` 的 `bit9 (0x200)` 分支发出，且 `M3-3z` 证实 `McMngFlg` 从未收到 `bit9`。`M3-3w` 已定位 `bit9` 的唯一发送者是回调 **`0x08033CEC`**（由 `0x080340C2 → 0x08032F88(0x08033CED) → 0x080331C8` 挂载）。
2. **EG `bit 92 (0x5c)` 语义**：`M3-3z` 实测锁定 M 档全按拒绝仅因 `bit 92 (0x5c)` 和 `bit 123 (0x7b)` 两个交集位；`M3-3z2` 发现 `0x40F87728`（函数 `0x40F871D8`）调用 `testA(0x5c)`。

请用 **1 个 Python 批处理脚本**在同一次运行中查清：

### 点 A（`ex2295_010300.bi`）：`0x08032F88 → 0x080331C8` 如何触发 `0x08033CEC`？
1. 完整反汇编 `0x08032F88` 和 `0x080331C8`（及它写入的回调指针槽）。
2. 找出所有读取并调用该回调槽的函数或中断服务例程（ISR）。
3. 明确指出触发调用 `0x08033CEC` 所需的**精确 STM32 硬件/外设条件**（GPIO / EXTI / TIM / ADC / DMA / SPI 还是某条 EG→EX 帧），以及 `0x08033CEC` 内调用的 `0x08042368` / `0x08032D10` 是读哪个硬件寄存器。

### 点 B（`eg2295_0103d0.bi`）：`0x40F871D8`（含 `0x40F87728 testA(0x5c)`）语义
- 反汇编 `0x40F87728` 前后各 40 条指令（及附近的日志字符串/错误码/模块名），说明 `bit 92 (0x5c)` 对应的业务/硬件条件。

## 2. 强约束

- **单批脚本原则**：仅写 **1 个 Python 批处理脚本**（放 `.local/m3-4a/`，禁止多脚本串行探索）。
- **纯静态只读**：禁止启动 QEMU；禁止修改 `qemu/`、`tools/`、`project/roadmap.json`。
- **独立 worktree**：基于 `main` 最新提交创建 `../z502-c103-m3-4a`（分支 `m3/cb-08033cec-static`）。
- **零泄密**：严禁把原始固件字节、密钥或私密路径写入 Git 跟踪文件。

## 3. 交付物与验收

- `docs/evidence/M3-4a-cb-08033cec.md`（≤ 55 行，分 §1 `0x08033CEC` 触发链与硬件条件 与 §2 `0x40F87728 / bit 92` 语义）
- `workpacks/M3-4a-deepseek-deliverable.md`（≤ 20 行回执）
- `.local/specs/M3-4a-cb-08033cec-spec.md`（纯规格表，不入 Git，供 ChatGPT 接力改 QEMU）
- 运行 `python tools/check_project.py` → `check_project: PASS` 后提交分支并回报。
