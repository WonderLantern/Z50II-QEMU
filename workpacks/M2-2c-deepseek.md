# Workpack M2-2c (DeepSeek) — 单点静态核对：C1.03 触摸驱动 `0x40cc2918` 的 I2C `0x38` 寄存器协议

> **原则**：极短、纯静态单函数核对（预计 3–5 分钟）。**不跑 QEMU、不改 `qemu/`、不追踪其他模块**。
> **工作区**：独立 worktree `../z502-c103-m2-2c`（分支 `m2/touch-proto-spec`，基于最新 `main`）。

## 1. 唯一目标

基于 `M2-2b` 定位到的 C1.03 触摸屏驱动区间（`eg2295_0103d0.bi` 中 `0x40cc2400..0x40cc3c00`，含初始化 `0x40cc2918`、中断回调 `0x40cc29dc`、I2C 收发 `0x40cc3b2c`），仅静态回答以下 4 个问题：

1. **I2C 通道与地址**：`0x40c00468(0)` 对应的 I2C bank 编号（确认是否 `bank 0` `0x0e005000`），以及 7-bit 从机地址（确认是否为 `0x38`）。
2. **初始化寄存器序列**：驱动上电/启动扫描时依次读/写了哪些 1-byte 寄存器地址及期望返回值（例如芯片 ID、模式切换或 FocalTech `0xA4`/`0xA8` 等）。
3. **中断后读取触控点协议**：收到 `EXT_INT_14` 回调后，读哪个寄存器起始地址、读多少字节，以及如何解析「手指数量 / 按下-抬起状态 / X 坐标 / Y 坐标 / 手指 ID」（对照标准 FocalTech FT5x/FT6x `0x02` 点数 + `0x03..0x0E` 6B/点格式，或 Z63 `0x10`/`0x11` 格式）。
4. **控制引脚作用**：`M2-2b` 发现的 `0x1f (port3/bit0)` 与 `0x67 (port7/bit10)` 分别在什么时机拉高/拉低（如复位 `RST` / 电源 `PWR`）。

## 2. 交付物（极简）

1. `docs/evidence/M2-2c-touch-proto.md`（≤ 50 行，列寄存器表与解析公式）。
2. `.local/specs/M2-2c-touch-proto-spec.md`（无敏感词纯规格表，供 ChatGPT 实现 QEMU I2C 触控设备）。
3. `workpacks/M2-2c-deepseek-deliverable.md`（≤ 20 行回执）。

## 3. 约束

- 禁止启动 QEMU、禁止修改 `qemu/` 或 `project/roadmap.json`。
- 完成后运行 `python tools/check_project.py` → PASS，在分支 `m2/touch-proto-spec` 提交。
