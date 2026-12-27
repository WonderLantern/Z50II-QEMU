# M4-1g · M 档静音首拍探针

**首拍验收受阻。** 两组都能在设定菜单切换静音 OFF → ON，退出时触发 `0x34`。重启恢复 M 档 `[323]`，HUD 的快门／静音指示位置仍为空白，拍摄序列未发出。

## 夹具与步骤

- 基线 `ead5a2b`，分支 `m4/silent-still-probe`。在独立 worktree 用工单的 `tools/build.py` 命令从源码构建 QEMU 10.2.4。ELF SHA-256 为 `7ec179426deacfd090a1ccb69cfd0a97b182537a232a53906fabbf6bbc2585c5`。
- 真 MCU，`mcu-mode-adc=1531` 经 QMP 回读确认，`battery-standin=on,z9-capture=on`，5600×3728 RGGB14 彩条。每组用新建的 4 GiB FAT32 稀疏卡与 M0-6 provisioned NAND 副本。先 `lens=off,D5=1`，再 `lens=on,D5=0`。
- 两组冷启动画面均为 M / F-- / [323]，完整截图 SHA-256 前缀 `173e049e796c`。菜单打开在「固件版本」，11 次向上到达「静音模式」。种子原为 ON，右键关闭取得 `a3a371950d0f`，再开启取得 `797e51ba5104`。
- 两次 MENU 退出后，Err 截图前缀 `baac671c7809`，只读 TCG 插件在两组各记录一次 `0x34`。菜单探查的 `full` 曾清错至 `0x0`，随后再次报 `0x34`。正式两组都用同一卡与 NAND 重启。
- 重启 HUD 截图与初始 HUD 一致，有镜头组继续采样 15 s。尼康显示图的 #10 位于触控图标上方，探针检查该位置及 DX HUD；左下角为 #5 测光。 [静音模式](https://onlinemanual.nikonimglib.com/z50II/en/09-06-49.html) · [照相机显示](https://onlinemanual.nikonimglib.com/z50II/en/15-02.html)
- 独立 OFF 对照在菜单切换后重启，检查菜单又读到种子的 ON，NAND 副本与种子字节一致。PC5 关机对照另外触发 12 条 SENSOR-IF `unmodeled read` 停机记录，QEMU 退出 3。用该次的 NAND 和卡重启也读到 ON，NAND 与种子字节一致。两条路径均未证实 OFF 已持久化。

## 计数与审计

| 实测计数 | 无镜头，启动／重启 | 镜头挂载，启动／重启 |
| --- | --- | --- |
| D980 单帧请求／完成帧 | 0／0（两次运行） | 0／0（两次运行） |
| JPEG 作业／编码字节 | 0／0（两次运行） | 0／0（两次运行） |
| SD 读块 | 8205／8205 | 8205／8205 |
| SD 写块 | 41／0 | 41／0 |
| 实际停机类 UNMODELLED／Z63_STOP | 0／0（两次运行） | 0／0（两次运行） |
| 导出 JPG／NEF | 0／0 | 0／0 |

启动阶段的 41 个写块发生在打开菜单前。每次 QEMU 有一条 PD7 接线声明。首拍条件未达成，未进入 capture-sync 或按键追踪窗口。两组正式测试的 QEMU 都用 QMP 正常退出；`sd_export` 退出 0，`audit_media --min-jpg 3` 退出 1，卡上无拍摄文件。

## 复现与文件

```bash
python3 tests/m4_still_live_probe.py --silent-mode --no-lens --boot-timeout 120 \
  --seed ../z502-c103-m4-1e/.local/m0-6/nand_prov.img \
  --error-log-plugin "$(realpath .local/runs/m4-1g/libz63log-c103.so)"
```

镜头挂载对照省略 `--no-lens`。静音档默认 `half 3 s → half+full 1 s → release 30 s`；只有首张真实 JPG 后才继续拍摄，三次都检查 HUD 恢复。宿主控制流用模拟文件列表验证了首张 JPG 门槛与三次节拍参数传递。

原始证据在 `.local/runs/m4-1g/`。无镜头 `still-gc3j2b4i/`，镜头挂载 `still-l6s2rsdy/`，菜单和关机诊断分别为 `menu-pilot/`、`power-cycle/`。项目检查启用 Python UTF-8 模式后通过，135 项、1 跳过。
