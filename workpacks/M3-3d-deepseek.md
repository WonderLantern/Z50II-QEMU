# Workpack M3-3d (DeepSeek) — 靶向一枪破案：C1.03 真实 Err 错误码来源 + 镜头 SIO 实例号核对

> **原则**：精准定位两个决定 M2-3 / M3-3 能否一次性翻绿的核心真相，**不改 `qemu/` 源码、不改 `project/roadmap.json`**。
> **工作区**：独立 worktree `../z502-c103-m3-3d`（分支 `m3/err-code-and-lens-sio`，基于最新 `main`）。

## 1. 两个唯一目标

### 目标 A：读出 C1.03 弹出「请按快门释放按钮重置」（Err）的精确原厂错误码与触发源
- 现象：目前冷启动、退出 MENU、按第二次 DISP、点「格式化存储卡 → 是」都会弹出原厂 Err，且 `M3-3c` 实测来宾压根未触发快门步进。
- 请在 `eg2295_0103d0.bi`（并可配合 1 次短时 `tools/z63log-c103.c` 插件捕获或内存 peek）中定位：
  1. C1.03 记录/派发 camera-error（对应 Z63 `Err` 服务 / `camera_error` 函数，参考 `../z63-qemu/z63-tools/plugins/z63log.c` 的 error hook 位置）的函数地址；
  2. 实测开机与退出菜单时写入的**精确错误码（如 `0x35` / `0x3a` / `0x??`）及调用者 PC**，明确指出到底是哪一个硬件/子系统在报 Err！

### 目标 B：核对 C1.03 镜头通信串口（SIO 实例号）与 RDY/REQ 引脚
- 现象：`M3-3c` 在 `D5=0` 时已证实镜头成功上电，但有效镜头帧为 0；同时冷启动 stderr 反复出现 `Z63_SIO: instance 5 has TX words and no peer to clock`（PC `0xffff00000045a15c`）。
- 对照 `../zf-qemu/qemu/hw/arm/nikon-z63-lens.h:89-96`（Z63 为 `SIO=3`、`RDY=pin 41/EXT_INT_10`、`REQ=pin 58/port4 bit11`），静态核对 C1.03 镜头通信使用的是哪一个 SIO 实例号（是不是 `SIO 5` 或仍为 `SIO 3`？），以及 `RDY` / `REQ` 引脚编号是否与 Z63 一致。

## 2. 交付物

1. `docs/evidence/M3-3d-err-and-lens-sio.md`（≤ 60 行，给出确凿错误码、触发源与镜头 SIO/RDY/REQ 对照表）。
2. `.local/specs/M3-3d-err-and-lens-sio-spec.md`（无敏感词纯规格表，供 ChatGPT 精准修复）。
3. `workpacks/M3-3d-deepseek-deliverable.md`（≤ 25 行回执）。

## 3. 约束

- 禁止修改 `qemu/` 或 `project/roadmap.json`。
- 禁止提交 `.local/` 文件或二进制日志。
- 完成后运行 `python tools/check_project.py` → PASS，在分支 `m3/err-code-and-lens-sio` 提交。
