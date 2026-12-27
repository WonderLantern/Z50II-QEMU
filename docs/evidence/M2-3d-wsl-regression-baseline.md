# M2-3d WSL 全套回归基线

- 2026-12-24 · 基线 `bd541bf` · 分支 `m2/wsl-regression-baseline`。
- 独立 worktree 使用本地 C1.03 输入和 M0-6 NAND 种子副本。WSL 输入校验通过。
- WSL 使用 `tools/build.py --source ../qemu-10.2.4 --subprojects <SUBPROJECTS_DIR> --jobs 12` 完整构建 QEMU 10.2.4，退出码 0。
- `tools/run_smoke_suite.py --wsl-full` 首轮退出码 1，11/15 通过（73.3%），4 项失败，0 项跳过。
- 电池单项修复并复跑后，按每项最近一次结果计为 12/15（80.0%）。

| 套件 | 首轮结果 | 退出码 | 秒 | 实测摘要 |
| --- | --- | ---: | ---: | --- |
| `smoke_z502.py --count` | PASS | 0 | 3.672 | 5 项通过，TCG 记录到 EG 和 MCU 指令执行 |
| `sd_z502.py` | PASS | 0 | 3.517 | 单 SD 槽，挂载 4 GiB 稀疏卡并短时启动 |
| `sensor_z502.py` | PASS | 0 | 2.116 | DX sensor 回归 |
| `tenc_z502.py` | PASS | 0 | 2.752 | TENC 偏移、共享完成状态及未知偏移保护 |
| `reset_z502.py` | PASS | 0 | 1.356 | AIRCR 复位 |
| `still_z502.py` | PASS | 0 | 23.992 | still 补丁栈、机型配置及恢复事件合约 |
| `inputs_z502.py` | FAIL | 1 | 46.577 | 等待历史 Err 画面超时，只见 `3d93d9687189`、`66013e80092d` |
| `touch_eye_z502.py` | PASS | 0 | 7.795 | Err-free DX HUD、触摸及眼感近远通过 |
| `battery_z502.py` | FAIL | 1 | 13.778 | 实时电池 off/on 通过，QTest 旧负向探针 `0x15080130` 已纳入快照 |
| `mode_dial_z502.py` | PASS | 0 | 10.018 | 六项通过，含冷启动 M 档 HUD |
| `m5_hud_z502.py` | PASS | 0 | 6.385 | Err-free 720×480 HUD 审计及电池显示通过 |
| `m2_menu_regression.py` | FAIL | 1 | 323.859 | 3 次冷启动和 4 个菜单/控件场景均在旧 Err 检查点超时，后续断言未执行 |
| `m3_lens_sd_lv.py` | FAIL | 1 | 56.999 | 启动画面检查超时，镜头有效帧 0，卡分配 0 字节且缺 FAT32/MBR，未进入格式化或重启验收 |
| `webui_z502_e2e.py` | PASS | 0 | 14.018 | Err-free DX HUD、原生设置菜单、HTTP 触摸与眼感通过 |
| `shutdown_z502.py` | PASS | 0 | 29.213 | 29 个快照读与写入保护通过。PC5 后仍有 10 个未建模读取，QEMU 退出 3，未到达 RNG |

电池负向探针改用 `0x150801f0`，沿用同一停机断言。单项复跑退出 0，耗时 12.687 秒。电池、触摸眼感、M5 HUD、WebUI 四套 Err-free 测试均有通过记录。

`handshake_z502.py --spi-peer '1:0+4:1' --seconds 3` 单独实跑退出 0，耗时 3.862 秒。记录 EG→EX 66 帧、EX→EG 42 帧，符合开机请求及响应检查。该脚本未注册在 `--wsl-full`，上表通过率只计 15 个注册套件。

完整构建、首轮 JSON/Markdown、失败日志及单项复跑记录位于 `.local/runs/m2-3d/`。`still_z502.py` 的通过范围是测试所列合约。菜单退出 `0x34` 在本轮未走到对应检查点。
