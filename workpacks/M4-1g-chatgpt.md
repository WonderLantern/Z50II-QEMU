# Workpack M4-1g · ChatGPT #1：M 档 + 全电子静音模式首张 JPG 落盘实测

## 1. 工程目标（纯开源 QEMU 10.2.4 集成验证）

`M4-1e` 已正式为 `nikon-z502-c103` 开放 `-machine ...,mcu-mode-adc=1531`（M 档），`M4-1f` 对照 `../z63-qemu` 确认：在参考机型中首张静态图落盘要求启用全电子快门（避免机械快门/EFCS 停滞），且采用 `half (~3 s) → full (~1 s) → release (~30 s)` 节拍。

本工单目标：使用刚刚合入 `main` 的 `mcu-mode-adc=1531`，在 `nikon-z502-c103` 上实测开启「静音模式」（全电子快门）后的首次静态拍摄落盘！

## 2. 执行步骤

1. 基于 `main` 最新提交创建独立 worktree `../z502-c103-m4-1g`（分支 `m4/silent-still-probe`）。
2. 在 WSL 中用 `tools/build.py --source ../qemu-10.2.4 --subprojects /home/a/z63-qemu-work/subprojects --jobs 12` 构建包含 `M4-1e` 的 QEMU 10.2.4。
3. 使用新建的 4 GiB FAT32 稀疏卡 + 5600×3728 DX 彩条 + `battery-standin=on` + `z9-capture=on` + `mcu-mode-adc=1531`（先测试 `lens=off,D5=1`）：
   - 冷启动进入 **M 档 HUD (`[323]`)**；
   - 进入「设定菜单」开启「静音模式」（或在「照片拍摄菜单 / 自定义设定菜单 d6」切换全电子快门；若退出菜单遇到 `0x34` Err，记录并用 `full` 或重启确认设置是否已持久化到 NAND/SNOR，再观察静音图标是否出现在 HUD 上）；
   - 在 HUD 确认全电子/静音图标就绪后，按 **`half` 保持 3 s → `half+full` 保持 1 s → 释放并观察 30 s**；
   - 检查是否触发 capture-sync、D980 单帧请求、JPEG 编码与 SD 块写，并用 `tools/sd_export.py` 与 `tools/audit_media_c103.py` 导出审计。
   - **若首张 JPG 成功落盘**：立刻连续再拍 2 张（共 3 张）并验证拍后 HUD 恢复 + 3 张 `5600×3728` JPG 全部通过 `tools/audit_media_c103.py --min-jpg 3`！

## 3. 允许改动范围（与其他并行工单零重叠）

- 仅修改 `tests/m4_still_live_probe.py`（增加 `--silent-mode` / 长节拍参数支持）与新增 `docs/evidence/M4-1g-silent-still-probe.md`（≤ 60 行）。
- 禁止修改 `qemu/`、`tools/`、`z502_webui/`、`project/roadmap.json`、`dashboard/index.html`。
- 禁止使用 `guest_writes` 或提交任何二进制/截图到 Git（原始截图与日志保留在 `.local/runs/m4-1g/`）。

## 4. 验收与提交

- 如实报告结果（无论首张成功还是停在具体某一步，均记录精确计数器：D980 请求、JPEG 字节、SD 块写、导出 JPG/NEF 数、UNMODELLED/Z63_STOP 计数）。
- 运行 `python tools/check_project.py` → `check_project: PASS` 后提交分支并回报。
