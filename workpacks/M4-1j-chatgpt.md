# Workpack M4-1j · ChatGPT #1：活体 TCG 写监控抓出 EG `bit 92 (0x5c)` 与 `bit 123 (0x7b)` 写入者

## 1. 背景与目标（纯开源 QEMU TCG 只读诊断，不改 `qemu/`）

`M3-3z` 活体探针与 `M3-3z2` 静态字典联合锁定：
- M 档全按被 EG 拒绝的直接原因是 136-bit 禁止释放位图 `A`（词数组 `0x0A03CF112C..0x0A03CF113F`）与 `B`（`0x0A03CF1150..0x0A03CF1163`）在以下**仅有的 2 个位**存在交集：
  - **`bit 92 (0x5c)`**：`word 2 bit 28` = 地址 **`0x0A03CF1134`** 的 `0x10000000`
  - **`bit 123 (0x7b)`**：`word 3 bit 27` = 地址 **`0x0A03CF1138`** 的 `0x08000000`
- 由于这两位不是通过立即数传给 `setA`（`0x40FA35E4`）的，静态字典没有立即数交叉引用。

本工单目标：**通过极轻的只读 TCG 插件，在一次 M 档冷启动中直接抓出把 `bit 92` 和 `bit 123` 置 1 的精确 Guest PC 与调用栈（LR / 上级函数）！**

## 2. 执行步骤

1. 基于 `main` 最新提交创建独立 worktree `../z502-c103-m4-1j`（分支 `m4/bit92-123-writers`）。
2. **无需重编 QEMU**（复用现有最新 QEMU 10.2.4 二进制），编译一个极轻的只读 TCG 插件放在 `.local/m4-1j/`（不入 Git）：
   - **钩子 1**：监控 `0x40FA35E4`（`setA(w0=id)`）与 `0x40FA2B20`（`set_bit(x0=bitset, w1=id)`）入口——当 `id == 92 (0x5c)` 或 `id == 123 (0x7b)` 时，打印 `t, cpu, pc, id, LR (x30)` 以及回溯 3 层帧指针 `x29` 的返回地址。
   - **钩子 2（兜底）**：对写入地址 **`0x0A03CF1134`** 和 **`0x0A03CF1138`**（vaddr 或 paddr）挂 TCG 内存写回调（`QEMU_PLUGIN_MEM_W`）——只要写入值包含 `0x10000000`（`0x0A03CF1134`）或 `0x08000000`（`0x0A03CF1138`），立即打印 `t, cpu, pc, LR (x30), old_val, new_val`！
3. 跑一次 M 档冷启动（`mcu-mode-adc=1531,battery-standin=on,z9-capture=on,zf-sd-drive=sd0,lens=on` + 4 GiB FAT32 卡 + DX 彩条）到 HUD `[323]` 就绪后退出。
4. 对抓到的 `bit 92` 和 `bit 123` 各自最上层业务调用者 `LR`，简明对照 `eg2295_0103d0.bi` 上下文（调用点附近函数/日志字符串），明确写出这两位分别代表什么条件以及在仿真中需要满足什么条件才能清零。

## 3. 严禁触碰

- 禁止修改 `qemu/`、`tools/`、`tests/`、`z502_webui/`、`project/roadmap.json`、`dashboard/index.html`。
- 所有临时插件、日志仅放在 `.local/m4-1j/`（不入 Git）。

## 4. 交付物与验收

- 仅新增 `docs/evidence/M4-1j-bit92-123-writers.md`（≤ 55 行）：
  - §1 `bit 92 (0x5c)` 的精确写入 PC、LR 调用链与业务语义；
  - §2 `bit 123 (0x7b)` 的精确写入 PC、LR 调用链与业务语义；
  - §3 解除这两个位的最小动作建议。
- 运行 `python tools/check_project.py` → `check_project: PASS` 后提交分支并回报。
