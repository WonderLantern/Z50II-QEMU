# Workpack M4-1n · DeepSeek 纯静态双点：`bit 92` 清零前提 (`0x0A03F548B0` / `0x3e7`) × `[0x2001B230+0x1C]` 引脚核死

## 1. 背景与两个极窄静态问题

请用 **1 个 Python 批处理脚本**在同一次运行中同时查清以下两点：

### 点 A（`eg2295_0103d0.bi`）：`bit 92 (0x5c)` 两条清零路径的触发源头
- `M4-1l` 已证实全图只有两条 `clrA(92)` 路径：
  1. `0x40FFD048`：前置检查 `0x40FFD018` **`[0x0A03F548B0] == 2`**（`x3=0x0A02AE6BF1, w4=0xAC5`）
  2. `0x40FFE04C`：前置检查 `0x40FFE020` **`0x40D73888(0x3e7) == 1`**（`w4=0x857`）
- 请查清：
  1. 所有写入 **`0x0A03F548B0`** 的函数与条件（谁把它写成 `2`？它代表哪个子系统/硬件/初始化阶段？）；
  2. **`0x40D73888(0x3e7)`** 读取的是哪张表/状态项，谁把它置为 `1`（结合附近的字符串/模块名，例如 `0x0A02AE6BF1` 处源文件名或日志字符串）！

### 点 B（`ex2295_010300.bi`）：100% 核死 `[0x2001B230+0x1C]` 的精确引脚名与 `GPIOx + mask`
- `M3-4a` 证实 `0x080331C8` 用 `[0x2001B230+0x1C]` 配置 `EXTI line 8`（`0x100`）；`M3-4b` 实测 `SYSCFG_EXTICR3 = 0x00000000`（`PA8`）；而早期 `M3-3a` 曾将其标为 `PG7`。
- 请直接静态追踪 `0x08032B52` 写入 `[0x2001B230+0x1C]` 的 pin id → 在 `ex-static-init-2000d000.bin`（或 `ex2295_010300.bi` 静态初始化表）解出该 16 B pin 对象的精确 `(id, name_str, GPIO_base, mask)`，一次性消除 `PA8` vs `PG7` vs `PG8` 的全部歧义！

## 2. 强约束

- **单批脚本原则**：仅写 **1 个 Python 批处理脚本**（放 `.local/m4-1n/`，禁止多脚本串行探索）。
- **纯静态只读**：禁止启动 QEMU；禁止修改 `qemu/`、`tools/`、`project/roadmap.json`。
- **独立 worktree**：基于 `main` 最新提交创建 `../z502-c103-m4-1n`（分支 `m4/bit92-and-pin1c`）。
- **零泄密**：严禁把原始固件字节、密钥或私密路径写入 Git 跟踪文件。

## 3. 交付物与验收

- `docs/evidence/M4-1n-bit92-and-pin1c.md`（≤ 55 行，分 §1 `bit 92` 两条清零源头 与 §2 `[0x2001B230+0x1C]` 精确引脚）
- `workpacks/M4-1n-deepseek-deliverable.md`（≤ 20 行回执）
- `.local/specs/M4-1n-bit92-and-pin1c-spec.md`（纯规格表，不入 Git）
- 运行 `python tools/check_project.py` → `check_project: PASS` 后提交分支并回报。
