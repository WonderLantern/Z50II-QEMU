# M4-8i (Qwen4 GSQ · 纯静态 < 3 s)：穷举全部 `0x40c00370(0x2a)` 句柄持有者，定位 `pc=0x40c161e0` 真正上层调用者

## 背景（基于 `main@eefedf5`）
- `M4-8h` 证明：在 126 条 `w1=wzr` 的 `BL 0x40c161a4` 中，只有 `0x40c083d8` 传入了 `0xa02c38438`。
- 但 QEMU 的 `nikon-z63-extint.h` 中 `EXT_INT_6` 的 `level` 复位为 `0` 且无任何代码调用 `z63_extint_set(..., 6, true)`，因此 `0x40c08270` 不可能被 `EXT_INT_6` 触发。
- 由此推断：`eg2295_0103d0.bi` 中**必然存在另一处**调用 `0x40c00370`（或同族 pin-open）打开资源 **`0x2a`（port 3 bit 11，power-hold）** 并把句柄存到另一个全局槽或结构体中，最终通过 `0x40c161a4(handle, 0)`（即 `pc=0x40c161e0`）拉低 `power-hold`！

## 目标（纯静态，单脚本 `.local/m4-8i/batch_m4_8i.py` 耗时 < 3 s，严禁启动 QEMU）
1. **枚举 `eg2295_0103d0.bi` 中全部调用 `0x40c00370` 且入参 `w0 == 0x2a` 的位置**（以及任何直接引用 pin 表 idx42 / `{0x2a, port3, bit11}` 的位置）：
   - 列出每一个持有 `0x2a` 句柄的全局地址 / 结构体偏移；
   - 追踪每一个该句柄最终被传入 `0x40c161a4(handle, 0)` 的具体调用地址和所属函数！
2. **明确指出真正执行「存 NOR `+0x5980000` → `RAMDMP (0x40c07bc0)` → 存 `+0x5a00000` → `0x40c161a4(0x2a, 0)`」的函数及其触发条件**（例如：待机超时 `c3`、电池电量阈值、热保护、还是错误状态）。

## 硬约束
- 独立 worktree：`git worktree add ../z502-c103-m4-8i -b m4/power-hold-all-0x2a-holders main`（基线 `main@eefedf5`）
- 仅写单一脚本 `.local/m4-8i/batch_m4_8i.py`（< 3 s），不修改 `qemu/`、`tools/`、`tests/`、`project/roadmap.json`。
- 交付：`docs/evidence/M4-8i-power-hold-0x2a-holders.md`（≤ 50 行）与 `workpacks/M4-8i-qwen-deliverable.md`（≤ 15 行）。
- 运行 `python tools/check_project.py` PASS 后提交分支。
