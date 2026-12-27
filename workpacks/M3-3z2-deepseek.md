# Workpack M3-3z2 · DeepSeek 纯静态单点：EG `0x0A03CF1140` / `0x0A03CF1168` 禁止释放 Bitset 字典

## 1. 背景与唯一问题

`M3-3y` 已证实：M 档全按后，`0x40FA6F70` 通过 `0x40FA39A4` 读 `[0x0A03CF11D4]`（`0` 拒绝、`1` 放行另一分支），而 `[0x0A03CF11D4]` 由 **`0x40FA2CB8(0x0A03CF1140, 0x0A03CF1168)`** 逐字做按位与决定（两个 bitset 无交集才置 `1`，有交集则置 `0`）。

并行工单 `M3-3z` 正在活体采集 `0x0A03CF1140` 与 `0x0A03CF1168` 的实际非零交集 bit 编号。**本工单请用 1 个 Python 批处理脚本在 `eg2295_0103d0.bi` 中查清这两个 bitset 的结构与每个 bit 的写入者/语义**：

1. **反汇编 `0x40FA2CB8`**：确认 bitset 的精确字节长度（几个 u32 / 多少个 bit）。
2. **找出所有写入 `0x0A03CF1140`（bitset A，及其 `+0..+0x24` 范围）和 `0x0A03CF1168`（bitset B）的函数/调用点**：
   - 特别关注有没有通用的 `set_bit(id)` / `clear_bit(id)` 封装函数，以及它的所有调用者传入的 `id`（bit 编号）与调用上下文（例如附近日志字符串、错误码或模块名）。
3. **输出一张 `bit_id → 置位/清位函数地址 + 推测/日志语义` 对照表**，供拿到 `M3-3z` 实测非零 bit 后一秒查表定位是哪个子系统锁住了快门释放！

## 2. 强约束

- **单批脚本原则**：仅写 **1 个 Python 批处理脚本**（放 `.local/m3-3z2/`，禁止多脚本串行探索）。
- **纯静态只读**：禁止启动 QEMU；禁止修改 `qemu/`、`tools/`、`project/roadmap.json`。
- **独立 worktree**：基于 `main` 最新提交创建 `../z502-c103-m3-3z2`（分支 `m3/eg-bitset-map`）。
- **零泄密**：严禁把原始固件字节、密钥或私密路径写入 Git 跟踪文件。

## 3. 交付物与验收

- `docs/evidence/M3-3z2-bitset-map.md`（≤ 55 行，含 `0x40FA2CB8` 长度确认 + `set_bit/clear_bit` 封装地址 + bit 编号对照表）
- `workpacks/M3-3z2-deepseek-deliverable.md`（≤ 20 行回执）
- `.local/specs/M3-3z2-bitset-map-spec.md`（纯规格表，不入 Git）
- 运行 `python tools/check_project.py` → `check_project: PASS` 后提交分支并回报。
