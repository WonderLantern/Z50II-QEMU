# Workpack M3-3x · DeepSeek 纯静态双点收口：`DspDa` 归零硬件条件 + EG `0x40FA72F4` 全按门控

## 1. 背景与两个极窄静态问题

本工单把两个高度聚焦的最终静态问题打包在 **同一个 Python 批处理脚本**中一次性查清：

### 问题 A（破 `M2-3` 退 MENU + `M3-3` 原厂格式化 `0x34`）：`0x20019B74` 子任务为何未调用 `0x080326A0(0x504)`？
- `M3-3w` 已证实：第 1 次 `9/1/2` 把 `McMngFlg` (`[0x2001533d]`) 置 `2` 时，向 **`0x20019B74` 发事件 `0x10`**；而把 `state=2` 归 `0` 的 `bit 11` 回调是由 **`0x080326A0(0x504)`**（调用点 `0x08032478 / 0x08032754 / 0x0803276A / 0x08032822`）触发的。
- 请在 `ex2295_010300.bi` 中反汇编 `0x20019B74` 对应的任务（`0x080323B0..0x08032940` 区间），回答：
  1. 收到事件 `0x10` 后它做了什么？
  2. 走到上述 4 处 `bl 0x080326A0`（传 `r0=0x504`）需要满足什么精确硬件/外设/定时器/GPIO/协议条件？为什么在当前仿真中它一直未走到？

### 问题 B（破 `M4-1` 首拍阻塞）：EG `0x40FA72F4` 打印 `lvl=43 code=0xff b=0x6ac` 的直接门控条件是什么？
- `M4-1f` 实测：在 `M` 档 + 4 GiB FAT32 (`[323]`) 下按半按→全按，CPU1 应答 `EXT_INT_4/5` 后约 +19 ms 在 **`0x40FA72F4`** 打印 `lvl=43 code=0xff b=0x6ac`，随后 `a=0xcd01 code=0`，未发 capture-sync 也未发 D980 请求。
- 请在 `eg2295_0103d0.bi` 中反汇编包含 `0x40FA72F4` 的整个函数（向前追溯入口、向后至返回），列出到达 `0x40FA72F4` 之前的所有条件跳转及其检查的全局变量/状态字段（例如：快门类型/静音模式、无镜头释放、AF、capture index、还是 `McMngFlg` 状态）。

## 2. 强约束（必须遵守）

- **单批脚本原则**：最多写 **1 个 Python 批处理脚本**（放 `.local/m3-3x/`，禁止写多个 `p1.py..p20.py`）。
- **纯静态只读**：禁止启动 QEMU；禁止修改 `qemu/`、`tools/`、`project/roadmap.json`。
- **独立 worktree**：基于 `main` 最新提交创建 `../z502-c103-m3-3x`（分支 `m3/dspda-and-shutter-gate`）。
- **零泄密**：严禁把原始固件字节、密钥或私密路径写入 Git 跟踪文件。

## 3. 交付物与验收

- `docs/evidence/M3-3x-dspda-and-shutter-gate.md`（≤ 55 行，分 §1 `DspDa→0x080326A0(0x504)` 归零条件 与 §2 `0x40FA72F4` 全按门控条件）
- `workpacks/M3-3x-deepseek-deliverable.md`（≤ 20 行回执）
- `.local/specs/M3-3x-dspda-and-shutter-gate-spec.md`（纯规格表，不入 Git）
- 运行 `python tools/check_project.py` → `check_project: PASS` 后提交分支并回报。
