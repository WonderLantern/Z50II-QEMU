# Workpack M4-1u · ChatGPT #2：活体追踪 `0x40D73BF8`（`0x0A035D2EA0`）事件位与原厂格式化卡 M 档试拍

## 1. 背景与目标（纯开源 QEMU TCG 只读诊断，不改 `qemu/`）

两项最新成果已合入 `main`：
- `G8=a3:12+D5=a3:7` 默认接线已自动将 EG `bit 123` 清零（`[0x0A03CF1138] = 0x00000000`）；
- `M3-4h` 修正 Z50II 中心 `OK` 键（`PF3 × PF11`）后，原厂菜单格式化 4 GiB 空白卡已成功写出带卷标 `NIKON Z50_2` 的真实 FAT32 卡！
- 全系统 136-bit 禁止释放位图**仅剩最后 1 个 `bit 92`**，而 `M4-1s` 证实清零它的消息 `0x041E0001` 由 `0x40D73BF8`（对象 `0x0A035D2EA0` 处理器）在收到 `bit2 (0x4)` 或 `bit5 (0x20)` 时发出。

本工单在最新 `main` 上做一次精准活体核查，与并行静态工单 `M4-1t` 交叉印证：
1. 基于 `main` 最新提交创建独立 worktree `../z502-c103-m4-1u`（分支 `m4/trace-40d73bf8-live`）。
2. 复用最新 QEMU 10.2.4 构建（含 `D5=a3:7` 和新 `OK` 键），挂极轻只读 TCG 钩子，使用**原厂格式化生成（或同规格 FAT32 `NIKON Z50_2`）的 4 GiB 卡** + `mcu-mode-adc=1531` + `battery-standin=on` + `z9-capture=on` + DX 彩条冷启动到 M 档 HUD：
   - 记录 `0x40D73BF8` 的全部命中（`t, cpu, w0=event_mask`）以及 `0x40D74688` / `0x40D74AEC`（发 `0x041E0001`）与 `0x40FFD048`（`clrA(92)`）是否命中；
   - 在 HUD 就绪后读取 `[0x0A03CF1134]`（`bit 92`）、`[0x0A03CF1138]`（`bit 123`）、`[0x0A03CF11D4]` 与 `[0x0A035D2EA0]` 首 32 字节；
   - 执行一次 `half (1 s) → half+full (0.5 s) → release (5 s)`，观察 `0x40D73BF8` 是否有新事件命中以及全按后状态变化。

## 2. 严禁触碰

- 禁止修改 `qemu/`、`tools/`、`tests/`、`project/roadmap.json`、`dashboard/index.html`。
- 所有临时插件、脚本与日志仅放 `.local/m4-1u/`（不入 Git）。

## 3. 交付物与验收

- 仅新增 `docs/evidence/M4-1u-trace-40d73bf8-live.md`（≤ 50 行，含 `0x40D73BF8` 命中事件表、`0x0A035D2EA0` 快照、`bit 92/123` 与试拍观察）。
- 运行 `python tools/check_project.py` → `check_project: PASS` 后提交分支并回报。
