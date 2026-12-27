# Workpack M4-1h · ChatGPT #2：只读核查 `SNOR_USER` 拍摄前置记录与 PC5 关机 12 处 Sensor-IF 读取

## 1. 背景与目标（纯开源 QEMU 参考比对与只读诊断）

`M4-1f` 与 `M4-1g` 发现了两条值得立即核清的线索：
1. 参考仓 `../z63-qemu` README 在首拍前置条件中明确提到 `SNOR_USER` 的 sensor version 与 capture index 准备步骤；而我们目前使用的是直接从真机 NOR 切出的 `.local/inputs/snor_user.bin`，尚未核对 C1.03 的 `SNOR_USER` 是否缺少某项拍摄索引或需要与参考仓对齐。
2. `M4-1g` 在尝试用 `PC5` 正常关机以持久化菜单设置时，触发了 **12 条 `SENSOR-IF unmodeled read` 停机记录**（QEMU 退出 `3`），导致关机落盘/持久化未完成。

本工单目标（纯只读分析，不改 `qemu/`）：
1. 检阅本地参考仓 `../z63-qemu` 与 `../zf-qemu` 中关于 `SNOR_USER`（sensor version / capture index / `snor_user_*.py`）的脚本与文档，对比我们 `.local/inputs/snor_user.bin` 中对应结构的状态（如实说明是否已就绪还是缺项）。
2. 从 `M4-1g` 的关机诊断日志（或复现一次极短的冷启动 + `PC5` 关机）提取那 **12 条 `SENSOR-IF unmodeled read`** 的精确 MMIO 地址、读宽度与 guest PC，对比 `nikon-z63-sensor-if.h` / `z502-sensorif-dump.patch` 判断它们是否属于关机/待机序列寄存器。

## 2. 严禁触碰

- **严禁修改** `qemu/`、`tools/`、`tests/`、`z502_webui/`、`project/roadmap.json`、`dashboard/index.html`。
- 禁止把原始 `snor_user.bin` 字节、序列号或私密路径写入 Git。

## 3. 独立 Worktree 与交付物

- 基于 `main` 最新提交创建独立 worktree `../z502-c103-m4-1h`（分支 `m4/snor-and-shutdown-audit`）。
- 仅新增 `docs/evidence/M4-1h-snor-and-shutdown-audit.md`（≤ 55 行）：
  - §1 `z63-qemu` / `zf-qemu` `SNOR_USER` 首拍前置项与 C1.03 对照表；
  - §2 `PC5` 关机 12 条 `SENSOR-IF` 读取地址/宽度/PC 列表及处理建议。
- 运行 `python tools/check_project.py` → `check_project: PASS` 后提交并回报。
