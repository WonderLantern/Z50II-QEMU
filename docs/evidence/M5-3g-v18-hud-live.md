# M5-3h · v18 DISP HUD 实跑验收

基线 `949ea39`，分支 `m5/v18-hud-pass`。复用 WSL 下的 QEMU 10.2.4，机型 `nikon-z502-c103`。两种入口均退出 **0**，基准轮和覆盖轮各 **4/4** 个不同且有效的 DISP 帧。

## 复现

在 worktree 中配置已校验的 `.local/config.json` 和 `.local/build/qemu-system-aarch64`。`$Plugin` 和 `$NandSeed` 分别指向本地 v18 插件和 NAND 种子。`--zplugin` 生成的覆盖镜像可作为 `$OverlayEg` 复跑。

```powershell
wsl.exe --exec python3 tests/m5_v18_hud_live.py --zplugin $Plugin --nand-seed $NandSeed
wsl.exe --exec python3 tests/m5_v18_hud_live.py --overlay-eg $OverlayEg --nand-seed $NandSeed
$env:PYTHONUTF8 = '1'
python tools/check_project.py
```

冷启动后确认剩余张数已稳定。实测 DISP 周期的起始画面与第一次按键后的画面哈希相同。采集 `view15` 前先按一次 DISP，再按三次采集 `view16..view18`。每次释放后最多轮询 6 秒，新帧须连续两次哈希一致，且与此前所有已采集视图不同。同镜像对照的 QMP 按下至释放间隔为 193.8–245.8 ms。

每个冷启动轮使用独立 NAND 副本和新 FAT32 卡，启用 `battery-standin=on`。QMP 确认加载 5600×3728 RGGB14 彩条。

## 720×480 PPM SHA-256

两种入口加载同一覆盖镜像时，八张采集帧的哈希逐一相同。电池 ROI 为 `650,392,70,38`，共 2,660 像素。

| 视图 | 基准 SHA-256 | v18 覆盖 SHA-256 | ROI 变化像素 |
| --- | --- | --- | ---: |
| view15 | `209601295e5580f23f1409e40807295389b614b77b43108997ea04abe002f521` | `4183ede9fd37d9532796f7637231bf68a16ea42b16c44b71eb811cf92c55445b` | 834（31.35%） |
| view16 | `199c8f9f2a654213bfbfda9044bc35d69a30f64d40536a7e1a3e65c27cd8c9fb` | `199c8f9f2a654213bfbfda9044bc35d69a30f64d40536a7e1a3e65c27cd8c9fb` | 0 |
| view17 | `852ef8e814f8bf3f65ca4f5ba3ce7b468711e747f6f63d33ae185a528adc62a3` | `852ef8e814f8bf3f65ca4f5ba3ce7b468711e747f6f63d33ae185a528adc62a3` | 0 |
| view18 | `20b9f115bb1813d9d1113daa3167d3fec6f53e547d9404eaf162798625da1f84` | `f635486c1509010b9e749adf956991b61be7f839d6139020414b70982ba183b9` | 834（31.35%） |

## 验收结果

| 入口 | 脚本退出码 | 基准 / 覆盖四模审计 | `view15` ROI 审计 | `UNMODELLED` | `Z63_STOP` | 诊断行（基准 / 覆盖） |
| --- | ---: | --- | --- | --- | --- | --- |
| `--overlay-eg` | 0 | PASS / PASS | PASS | 0 / 0 | 0 / 0 | 12 / 12 |
| `--zplugin` | 0 | PASS / PASS | PASS | 0 / 0 | 0 / 0 | 12 / 15 |

四次冷启动均经 QMP 正常退出 0。`Z9_1508_GROUP ... (unmodeled output)` 单独计入诊断行。独立执行 `tools/m5_hud_audit.py` 复核两轮四模和起始 ROI，均退出 0。`test_m5_hud_audit.py` 通过 9 项，`check_project: PASS`。

本地证据在 `.local/m5-3h/hud-a445_14v/`（同镜像 `--overlay-eg`）和 `.local/m5-3h/hud-e6cjt5ul/`（`--zplugin`），含 PPM、QMP 时间线和审计 JSON。另用 M5-3g 预建覆盖镜像运行 `--overlay-eg` 也退出 0，八张帧的哈希与同镜像对照一致。
