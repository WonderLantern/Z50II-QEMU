# M2-3e 剩余三套 WSL 测试适配

- 基线 `d8f6c64`，分支 `m2/adapt-remaining-3-tests`，独立 worktree `z502-c103-m2-3e`。
- 复用 M2-3d 在 `bd541bf` 构建的 QEMU 10.2.4。两提交的 `qemu/` 和 `tools/build.py` 一致。WSL 本地输入校验通过。
- 三套测试使用共享 DX Bayer 输入与 Err-free Live View 启动检查。每次冷启动使用独立 NAND 副本，SD 格式化使用空白 4 GiB 稀疏镜像。
- 默认执行使用 WSL Python 3，保留每套测试的退出状态。以下为默认实跑的结果。

| 套件 | 退出码 | 实测检查点 |
| --- | ---: | --- |
| `tests/inputs_z502.py` | 0 | DX 5600×3728 RGGB14 输入、冷启动直达 HUD、MENU 松键后原厂设置页均通过。 |
| `tests/m2_menu_regression.py` | 1 | 3/3 次冷启动与 DX 彩条、7/7 菜单页、USB 供电触控开关、i 菜单开关、4 种 DISP 显示及回环、眼感近远与 HUD 重绘均通过。退出设置菜单显示 Err。 |
| `tests/m3_lens_sd_lv.py` | 1 | 冷启动直达 DX HUD，彩条中心 SHA-256 前缀 `5b0681dbbaac`，4 种 DISP 显示通过。进入原厂格式化页，经过 No → Yes 并按 OK 后显示 Err。 |

- 菜单退出与格式化确认的默认 Err 画面 SHA-256 前缀分别为 `85570ad73e05`、`6ff249ce5219e`。
- 格式化 OK 后 SD 块写 trace 为 0，镜像分配 0 字节，LBA0 签名为 `0000`，FAT32/MBR 校验失败。镜头有效帧为 0，重启卡识别未执行。
- 只读 TCG 日志复测在菜单退出和格式化确认后的错误调用均记录到 `x0=0x34`。记录分别在 `.local/runs/m2-3e/menu-eg.log` 第 12722 行与 `format-eg.log` 第 37228 行。
- 串行确认轮退出码仍为 0/1/1，耗时分别为 25/135/38 秒。菜单轮另在切入详细 DISP 时出现 Err（PPM 前缀 `ca121ee7a8e6`），首轮该检查通过。SD 轮再次通过四种 DISP，并复现格式化 Err 与零块写入。日志位于 `.local/runs/m2-3e/sequential/`。
- 原始输出、退出状态与只读诊断日志在 `.local/runs/m2-3e/`。默认运行的 PPM、QEMU 日志和 SD 镜像位于各套件打印的本地证据目录。
- `python tools/check_project.py` 通过。163 个测试，1 个跳过。
