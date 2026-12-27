# M5-2a 回归规格：C1.03 V1.1 合体插件（v18 四模电量 HUD + C15/C30 RAW-only 预拍）

- 基线：`main`（`777932b`）· 分支 `m5/v11-audit-spec` · 适用目标：Nikon Z50II 固件 C1.03（EG `eg2295_0103d0.bi`）
- 合体布局：`v18` 电量 HUD 占 `0x401a0000..0x401a0e15`（9 NOR units），`V1.1` 预拍占 `0x401ac000..0x401ae000`（5 NOR units）；合计 13 NOR units，零字节重叠、零 hook 冲突。

## 1. v18 四模电量 HUD 验收矩阵

`v18` 原位替换 4 个显示视图中的电池图标 `item[2]`（`kind 4 -> kind 2` 文本控件），不侵占剩余张数或录像剩余时间区域。

| 显示模式 | View ID | Handler VA | Pack Record | 预期显示位置与验收点 |
| --- | --- | --- | --- | --- |
| 拍照 LCD | `0x15` | `0x4042409c` | `0x1f4a` | LCD `(1134,914,1226,954)` 原位显示 `XX%` / `---%` |
| 拍照 EVF | `0x16` | `0x40424294` | `0x1f4d` | EVF `(802,966,894,1006)` 正常挂载并显示百分比 |
| 录像 LCD | `0x17` | `0x40424498` | `0x1f4d` | LCD `(1134,914,1226,954)` 与录像剩余时间零重叠 |
| 录像 EVF | `0x18` | `0x4042469c` | `0x1f56` | EVF `(802,1114,894,1154)` 正常挂载并显示百分比 |

- **数据源与符号**：读取 `F3EC`（`0x0A03CAF3EC`，`u32` mV）；`0` 或 `> 9999` 渲染 `"---%"`（与 `battery-standin=on` 零载荷空电通道吻合）。
- **LUT 与防抖滤波**：EN-EL25a 11 点分段线性 LUT 位于 `0x401a0e00`（`6020..8150 mV`，每档 `10%`）；空闲 `TEXT_INIT` 槽 `0xC0` 存文本、`0xC1` 存 24 B 滤波态（`EMA >> 5`，连续 `6` 帧低于当前值才降 `1%`，`>= +8%` 持续 `32` 帧才回升；指针为空时安全退化为直查 LUT）。
- **状态色与 EVF 修复**：常规 `0x3a`、高亮 `0x1b`、充电 `0x35`、低压红字 `0x3e`（`v_raw < 6500 mV`）；复合容器视图表引用由 `0xA02834440`（长 8）移位至 `0xA02834444`（长 4），确保 `EVF_ROOT`（`0x403ff880`）在拍照与录像 EVF 均挂载 `item[2]`。

## 2. C15 / C30 RAW-only 预拍验证阶梯

`V1.1`（无表 5 钩子 A2：`mark` / `keep` / `re_store` / `fill0`/`fill1` / `release`）严格按 `HSFC_MODE`（`0x0a03ce7a48`）门控：仅 `6`（C15, 15 fps）与 `3`（C30, 30 fps）激活，复用 `Pool 0x3E`（`0x41019104`）与原厂 DCF/NEF 写卡管线；`4`（C120）、`5`（C60）及 S/CL/CH/H+/录像全部原样透传。

| 场景 (`--scenario`) | 触发序列 | 预期 NEF | 预期 JPG | 核心验收门槛 |
| --- | --- | --- | --- | --- |
| `1+1` | 半按缓冲 ≥1 帧 → 全按 1 帧 | `== 2` | `== 0` | 最小闭环：2 张有效 DX 14-bit NEF，序号连续，哈希互异 |
| `3+1` | 半按缓冲 ≥3 帧 → 全按 1 帧 | `== 4` | `== 0` | 浅阶梯：4 张有效 NEF，0 独立 JPG，序号连续无重帧 |
| `15+3` | C15 1s 预拍（15 帧）+ 释放后 3 帧 | `== 18` | `== 0` | 满 1s 阶梯：18 张有效 NEF，0 JPG，每帧独立非零码流 |

每张落盘 `.NEF` 须通过以下容器与元数据约束：
- 有效像素几何 `5600×3728`、`BitsPerSample = 14`、单通道 Bayer RAW IFD、`Compression = 0x8799`（TicoRAW HE，Nikon 模式 `13`/`14`），非零载荷。
- 至少包含合法内嵌 JPEG 预览（`subIFD0` / `subIFD2`），支持机身回放缩放与 ACR 兼容字段（`0xC7D5` `tag 0x000b` / `0x000d`）。
- 全批次严守 **RAW-only（0 张独立 JPG）**、无零字节或截断文件、文件名编号连续（`+1`）、全批次 SHA-256 严格去重。

## 3. 异常边界验收矩阵

| 场景 (`--scenario`) | 操作边界 | 预期落盘 | 必查不变量 |
| --- | --- | --- | --- |
| `cancel` | 半按进入预拍后松开取消（不全按） | `0 NEF, 0 JPG` | 零文件写入；`a2_release`（`0x40e6fd14`）经 `RING_FREE`（`0x4101f3e0`）单次释放 `R+0x540`，无双释放与 Pool 0x3E 泄漏 |
| `early-full` | 半按未满预设窗口即提前全按 | `>= 1 NEF, 0 JPG` | 仅落盘已缓冲帧 + 释放后帧；序号连续、无损坏/空帧、无重复 SHA-256 |
| `wrap` | 半按持续超过环形缓冲深度后全按 | `>= 2 NEF, 0 JPG`（可配 `--expected-nef`） | 仅保留最近 `N` 张预拍帧 + 释放后帧；旧帧干净淘汰，落盘序号严格连续且零重复/截断 |

## 4. 离线自动审计入口

使用 `tools/m5_plugin_audit.py` 对虚拟 SD 镜像（raw FAT32 / qcow2）或导出目录执行一键裁决（全部通过返回 `0`，任一违规返回非 `0`）：

```powershell
python tools/m5_plugin_audit.py --input <dir_or_sd_img> --scenario 15+3 --json-out audit-15plus3.json
python tools/m5_plugin_audit.py --input <dir_or_sd_img> --scenario cancel --json-out audit-cancel.json
python -m unittest discover -s tests -p test_m5_plugin_audit.py -v
```
