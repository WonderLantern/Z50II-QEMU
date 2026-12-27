# Workpack M3-3z · ChatGPT #1：单次活体 TCG 探针同时采 `DspDa/0x0803C12C` 与 EG `0x0A03CF1140/68` Bitset

## 1. 背景与目标（纯开源 QEMU TCG 只读观测，不改 `qemu/`）

`M3-3y` 把当前仅剩的两条阻塞链缩到了两个精确的运行期状态值：
1. **MCU 侧 `0x34`（退 MENU / 原厂 SD 格式化）**：`DspDa`（`0x080326C0`，state `[0x20019B5E]`）需要依次收到 `bit1 (0x2)` → `bit12 (0x1000)` → `bit16 (0x10000)` 才会调 `0x080326A0(0x03050001)` 归零 `McMngFlg`；其中 `bit1/bit16` 来自快门状态机 `0x0803C12C`（事件对象 `0x2001BA30`，state `[0x2001BA08]`）。
2. **EG 侧 `M4-1` 首拍阻塞**：`M` 档全按后，`0x40FA6F70` 读取 `[0x0A03CF11D4]`（`0` 走拒绝、`1` 走另一分支），而 `[0x0A03CF11D4]` 由 `0x40FA2CB8(0x0A03CF1140, 0x0A03CF1168)` 两个 bitset 是否有交集决定（无交集才置 `1`）。

本工单在**同一次 M 档冷启动**中同时采出这两组活体运行值，一次性锁定根因！

## 2. 执行步骤

1. 基于 `main` 最新提交创建独立 worktree `../z502-c103-m3-3z`（分支 `m3/live-bitsets-and-dspda`）。
2. **无需重编 QEMU**（复用现有最新 QEMU 10.2.4 构建），编译一个极轻的只读 TCG 插件放到 `.local/m3-3z/`（不入 Git）：
   - **MCU 钩子（vCPU 4）**：在 `0x080326C0`（`DspDa` 入口，打印 `r0/r4` 事件位 + 读 `[0x20019B5E]` state）和 `0x0803C12C`（快门状态机入口，打印 `r0/r4` 事件位 + 读 `[0x2001BA08]` state）各记录前 30 次命中（带时间与 PC），同时在 `0x0803277C`（`[0x2001B228]` 回调）和 `0x08033924`（`McMngFlg`）记录前 20 次命中。
   - **EG 观测（vCPU 0–3）**：冷启动使用 `-machine ...,mcu-mode-adc=1531,battery-standin=on,z9-capture=on,zf-sd-drive=sd0` + 4 GiB FAT32 卡 + DX 彩条进入 **M 档 HUD (`[323]`)** 后，在半按前、半按中、全按中三个时间点（可通过 QMP `human-monitor-command` `xp` 或 TCG 读物理/虚拟内存）读取并转储：
     - `0x0A03CF1140` 起 40 字节（10 个 u32）
     - `0x0A03CF1168` 起 40 字节（10 个 u32）
     - `[0x0A03CF11D4]`（1 字节）及 `[0x0A03CF13E0]`（u32 主状态）
   - 计算 `bitset_A & bitset_B`（按 u32 逐字按位与），精确列出**所有非零交集的 `(word_idx, bit_idx, global_bit)`**！

## 3. 严禁触碰

- 禁止修改 `qemu/`、`tools/`、`tests/`、`z502_webui/`、`project/roadmap.json`、`dashboard/index.html`。
- 所有临时插件、日志仅保存在 `.local/m3-3z/`（不入 Git）。

## 4. 交付物与验收

- 仅新增 `docs/evidence/M3-3z-live-bitsets-and-dspda.md`（≤ 55 行）：
  - §1 MCU `DspDa` (`0x080326C0`) 与 `0x0803C12C` 实测命中事件表（明确指出缺哪一个事件位）；
  - §2 EG `0x0A03CF1140` / `0x0A03CF1168` 三个时间点的十六进制值与精确非零交集 bit 列表。
- 运行 `python tools/check_project.py` → `check_project: PASS` 后提交分支并回报。
