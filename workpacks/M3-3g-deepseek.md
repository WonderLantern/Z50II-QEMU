# Workpack M3-3g (DeepSeek) — 5 分钟纯静态直溯：`0xA03CDC6C8` 写点、`0xA03CDB4F0` bit2 置位点与 EG 真实镜头 SIO 号

> **原则**：极短、纯静态反汇编（预计 3–5 分钟）。**不跑 QEMU、不改 `qemu/`、不改 `project/roadmap.json`**。
> **工作区**：独立 worktree `../z502-c103-m3-3g`（分支 `m3/err-writers-and-eg-lens-sio`，基于最新 `main`）。

## 1. 三个唯一精确问题（均有确定地址，零发散）

1. **谁把 `[0xA03CDC6C8]` 写成 `0x39`？**
   - 在 `eg2295_0103d0.bi` 中搜索所有写入 `0xA03CDC6C8`（或其所在结构体基址偏移）的指令；
   - 给出写入 `0x39` 的上游触发条件（例如是否来自 MCU 某个 SPI family/kind 帧的 status 字节，或是某硬件外设/超时回调）。
2. **谁置位事件标志 `0xA03CDB4F0` 的 `bit 2 (flags=4)`？**
   - `M3-3f` 已证实退菜单 `0x34` 是 `0x40F1A254` 调用 `0x40D30B7C(0xA03CDB4F0, 4, sp+0xc, 0xbb8)` 等待 `flags=4` 超时 3000ms；
   - 在 `eg2295_0103d0.bi` 中搜索所有以 `0xA03CDB4F0` 为参数调用 `set_flg`（与 `0x40D30B7C` 同组的置位函数）的位置，找出专门置位 `flags=4`（或含 bit2）的回调/处理函数，并说明它在等什么硬件事件（例如 MCU family-9 回复、EXT_INT 边沿、还是 Sensor/GFX 完成中断）！
3. **EG RTOS 侧真正的镜头串口 SIO 实例号**：
   - 重要更正：`M3-3d` 看到的 `SIO 5` 发出 `0x80` 的 PC 是 `0xffff00000045a15c`（属于 **CPU3 Linux 内核虚拟地址**，不是 EXPEED RTOS！），所以 `SIO 5` 极可能是 Linux 外设，导致把镜头切到 `SIO 5` 后仍为 0 有效帧。
   - 请在 `eg2295_0103d0.bi` 中对照 Z63 镜头 SIO 初始化函数 `0x4117ad38`（见 `nikon-z63-lens.h:90`），静态找出 C1.03 **EXPEED RTOS 侧镜头驱动**真正使用的 SIO 实例号（`0..9`）、`RDY`（是否 pin 41 / EXT_INT_10）与 `REQ`（是否 pin 58 / port4 bit11）。

## 2. 交付物（极简）

1. `docs/evidence/M3-3g-err-writers-lens-sio.md`（≤ 60 行）。
2. `.local/specs/M3-3g-err-writers-lens-sio-spec.md`（无敏感词纯规格表，供 ChatGPT 精准修复）。
3. `workpacks/M3-3g-deepseek-deliverable.md`（≤ 20 行回执）。

## 3. 约束

- 禁止启动 QEMU、禁止修改 `qemu/` 或 `project/roadmap.json`。
- 完成后运行 `python tools/check_project.py` → PASS，在分支 `m3/err-writers-and-eg-lens-sio` 提交。
