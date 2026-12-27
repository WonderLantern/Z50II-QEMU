# Workpack M4-2a (DeepSeek) — 单点静态核对：C1.03 HE 编码器（TENC/TDEC）MMIO 基址、中断号与参考差异

> **原则**：极短、纯静态单点核对（预计 3–5 分钟）。**不跑 QEMU、不改 `qemu/`、不展开其他模块**。
> **工作区**：独立 worktree `../z502-c103-m4-2a`（分支 `m4/tenc-he-spec`，基于最新 `main`）。

## 1. 唯一目标

对照 `../zf-qemu/qemu/hw/arm/nikon-z9-tenc.h`（及 `../zf-qemu/qemu/hw/arm/nikon-z9-tdec.h` 或 `../z8-qemu/qemu/hw/arm/` 中同名 HE/TicoRAW 头文件），在 C1.03 `eg2295_0103d0.bi`（并可交叉核对 `../z502-c102-qemu/plugins/z502-precapture-c103/symbols/z50ii-c103.json` 中已标定的 TENC/TDEC 符号）中静态确认：

1. **TENC / TDEC MMIO 基址**：确认 C1.03 访问的基址（是否仍为 `0x1fb...` 区间，列出准确基址与区间大小）。
2. **GIC 中断号（INTID）**：确认 C1.03 TENC / TDEC 注册的 INTID 是否与 Z6III / Zf 一致。
3. **关键编码参数寄存器**：核对幅面（`5600×3728`）、位深（14-bit）、HE / HE* 档位码流头或触发/完成位偏移，列出与 `nikon-z9-tenc.h` / `nikon-z9-tdec.h` 的相同点与任何差异点（如无差异直接写明「完全同构」）。

## 2. 交付物（极简）

1. `docs/evidence/M4-2a-tenc-he.md`（≤ 50 行，列基址、INTID、差异对照表）。
2. `.local/specs/M4-2a-tenc-he-spec.md`（无敏感词纯规格表，供后续 M4-2 接入验证）。
3. `workpacks/M4-2a-deepseek-deliverable.md`（≤ 20 行回执）。

## 3. 约束

- 禁止启动 QEMU、禁止修改 `qemu/` 或 `project/roadmap.json`。
- 完成后运行 `python tools/check_project.py` → PASS，在分支 `m4/tenc-he-spec` 提交。
