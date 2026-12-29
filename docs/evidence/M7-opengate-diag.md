# M7 Open Gate (`3840×2560`) `video_main` 拒收点诊断与归因

**结论（实测已坐实）：`video-main-output` 的 `"registered main table geometry or format mismatch"` 拒收并非 QEMU 对 `2560` 高度、`5120` 步长、`+0x218` 或 `reservation` 限制过严，而是 V11（`0x07FE`）与 V12（`0x30EE`）在切入 Open Gate 4K 录像时，虽然已将 `yuvcmp`（`0x15649xxx` / `0x15661xxx`）、`size_6k` 与 `Wave5` 全部切换至 `3840×2560`，但上游 `engine1542` 缩放器输出配置块（特别是 `block[18] = 0x15423300` 的 `height = +0x30`）与 `block[1] = 0x15421100` 的供应高度（`+0x50`）仍停留在 `2160`（`0x0870`），导致 `storage_h - height = 2560 - 2160 = 400 > 64`。**

> 本报告基于 `COMBO-v4.1.2-FXCore-OG-ZS2-Test-Full.zplugin`（SHA-256 `c1c37c68e824a875e76d744dcdc6346d1cdd077a94e918082fbc2adba83473cf`）与真实 STM32F4 MCU 整机 QEMU 实测；未修改 `z50ii_af_upgrade/` 下的历史发布包、原厂 `.bi` 或 `G:\`，也未覆盖 stock 验收二进制 `.local/m7-build/qemu-system-aarch64`（诊断构建独立输出于 `.local/m7-diag-build/`）。

## 1. 诊断改动与复现方式

### 1.1 `nikon-expeed-main-output.h` 只读诊断日志
在 WSL 缓存源码 `~/.cache/z502-c103-qemu/5c08f8827b2570df/src/hw/arm/nikon-expeed-main-output.h` 触发 `"registered main table geometry or format mismatch"` 的 `if (...)` 分支内添加只读 `fprintf(stderr, "M7_MAIN_MISMATCH ...")`（前 8 条、元组变化时及每 500 次采样打印，零状态改动、零 `guest_writes`），打印字段覆盖：`base`、`row`、`packed10`、`width`、`height`、`storage_h`、`declared_h`、`wh`、`uh`、`stride`、`reservation`、`r200/r600`、`r218/r21c/r220`、`r618/r61c/r620` 及 `b0c/b38/b3c`。增量编译 `qemu-system-aarch64`（`--enable-werror` 零告警，3/3 目标通过）并输出到 `.local/m7-diag-build/`。

### 1.2 `tests/m7_movie_live.py` 菜单定位通用化
- 放宽 `--stock-menu` 参数限制，不再要求 `--profile == "stock"`，支持所有 `--contact`（非 `--cold`/`--sweep`）profile 对照。
- 新增 `--package {v4.1.1,v4.1.2}`（支持 `COMBO-v4.1.2-FXCore-OG-ZS2-Test-Full.zplugin` 并校验 SHA-256）、`--profile v11-07fe`、`--binary` 与 `--out-dir`，并在 `.local/m7-trace.so` 缺失时安全跳过插件加载。
- 发现 `v4.1.2` 在视频拍摄菜单中插入了 4 个自定义行（`video_orientation`、`video_bitrate`、`gyro_gcsv`/`角速度数据`、`video_log`），且进入设定菜单时的高亮行与 `stock` 不同（`重设所有设定` vs `固件版本`）。因此将 `stock_movie_settings()` 改为：
  1. 校验设定菜单不变标题栏 `设定菜单`（bbox `(220,8,280,38)`，SHA-256 `47b2d49917dc0186d31c650650958afba5e04077f39968fa317280c9e485375b`）；
  2. 通过不变子菜单标题栏 SHA-256 自动扫描进入 `视频文件类型`（`c0d9de194d51c73d041f8f549dfe7a6cb2ba65ff6e5718dac1077523150ee122`）与 `画面尺寸/帧频`（`6123b971c98e7af85e0ec2069edb7ffe796d36d0b75fcee883a667e15111cb99`）；
  3. 未命中目标子菜单时点击右上角通用返回键 `tap(675, 28)` 退出（避免 `left` 在 `DSC` 文件命名键盘内被捕获）；
  4. 最终以 live-view HUD `video-hud`（bbox `(594,88,120,85)`，SHA-256 `cb902a33...`）确认 `2160p30 / H.265 10-bit / N-Log`。

复现命令（WSL）：
```sh
python3 -B tests/m7_movie_live.py --contact --stock-menu --package v4.1.2 \
  --profile v11-07fe --binary .local/m7-diag-build/qemu-system-aarch64 \
  --out-dir .local/m7-diag/v11-07fe
python3 -B tests/m7_movie_live.py --contact --stock-menu --package v4.1.2 \
  --profile v12-30ee --binary .local/m7-diag-build/qemu-system-aarch64 \
  --out-dir .local/m7-diag/v12-30ee
```

## 2. 实测诊断数据

### 2.1 `M7_MAIN_MISMATCH` 原始输出（两组 100% 一致）

- **`v11-07fe`**（共采样 30 条，唯一元组 1 个，`release` 累计 `rejects=11044`）：
  ```text
  M7_MAIN_MISMATCH base=0x15649000 row=0 packed10=1 width=3840 height=2160 storage_h=2560 declared_h=2560 wh=0x0a000f00 uh=0x05000f00 stride=5120(0x1400) reservation=13107200(0xc80000) r200=0x9 r600=0x9 r218=0xc80000 r21c=0x1400 r220=0x1400 r618=0x640000 r61c=0x1400 r620=0x1400 b0c=0x1000200 b38=0x1400 b3c=0x1400
  ```
- **`v12-30ee`**（共采样 27 条，唯一元组 1 个，`release` 累计 `rejects=9689`）：
  ```text
  M7_MAIN_MISMATCH base=0x15649000 row=0 packed10=1 width=3840 height=2160 storage_h=2560 declared_h=2560 wh=0x0a000f00 uh=0x05000f00 stride=5120(0x1400) reservation=13107200(0xc80000) r200=0x9 r600=0x9 r218=0xc80000 r21c=0x1400 r220=0x1400 r618=0x640000 r61c=0x1400 r620=0x1400 b0c=0x1000200 b38=0x1400 b3c=0x1400
  ```

### 2.2 全链路寄存器与状态对照（`press` 阶段）

| 字段 / 寄存器 | `stock`（参考 PASS） | `v11-07fe`（`0xE52BB8D5`） | `v12-30ee`（`0xAC3E2003`） | `3840×2560` 期望值 | 校验状态 |
|---|---|---|---|---|---|
| `engine1542[1]` `0x15421104` | `0x0a02` | `0x0202` | `0x0202` | `0x0a02`（就绪后） | 未进入 `0xa02` |
| `engine1542[1]` `0x1542114c/50` | `3840×2160` | **`3840×2160`** | **`3840×2160`** | **`3840×2560`** | 仍为 `2160`（`0x0870`） |
| `engine1542[6]` `0x1542230c` (`b0c`) | `0x01000200` | `0x01000200` | `0x01000200` | `0x01000200`（packed10） | PASS |
| `engine1542[6]` `0x15422338/3c` (`stride`) | `5120 (0x1400)` | `5120 (0x1400)` | `5120 (0x1400)` | `5120 (0x1400)` | PASS |
| `engine1542[15]` `0x15423018/1c` | `3840×2160` | `3840×2160` | `3840×2160` | `3840×2560`（输入） | 仍为 `2160` |
| `engine1542[16]` `0x15423118/1c` | `3840×2160` | `3840×2160` | `3840×2160` | `3840×2560`（输入） | 仍为 `2160` |
| `engine1542[17]` `0x15423218/1c` | `3840×2160` | `3840×2160` | `3840×2160` | `3840×2560`（输入） | 仍为 `2160` |
| `engine1542[18]` `0x15423318/1c` | `3840×2160` | **`3840×2160`** | **`3840×2160`** | **`3840×2560`** | 仍为 `2160`（`0x0870`） |
| `engine1542[18]` `0x1542332c/30` (`width`/`height`) | `3840×2160` | **`3840×2160`** | **`3840×2160`** | **`3840×2560`** | **FAIL（拒收直接原因）** |
| `yuvcmp` `0x15649200 / 0x15649600` (`r200/r600`) | `9 / 9` | `9 / 9` | `9 / 9` | `9 / 9` | PASS |
| `yuvcmp` `0x15649244 / 0x15649644` (`wh/uh`) | `0x08700f00 / 0x04380f00` | `0x0a000f00 / 0x05000f00` | `0x0a000f00 / 0x05000f00` | `0x0a000f00 / 0x05000f00` | PASS |
| `yuvcmp` `0x15649218 / 0x15649618` (`r218/r618`) | `0xa8c000 / 0x546000` | `0xc80000 / 0x640000` | `0xc80000 / 0x640000` | `0xc80000 / 0x640000` | PASS |
| `yuvcmp` `0x1564921c/20 / 0x1564961c/20` | `0x1400` | `0x1400` | `0x1400` | `0x1400` | PASS |
| `yuvcmp` `0x15661244 / 0x15661644` (`bld Y/UV`) | `0x08700f00 / 0x04380f00` | `0x0a000f00 / 0x05000f00` | `0x0a000f00 / 0x05000f00` | `0x0a000f00 / 0x05000f00` | PASS |
| `yuvcmp` `0x15661218 / 0x15661618` (`bld` 字节数) | `0xa8c000 / 0x546000` | `0xc80000 / 0x640000` | `0xc80000 / 0x640000` | `0xc80000 / 0x640000` | PASS |
| `storage_h` / `declared_h` | `2160 / 2160` | `2560 / 2560` | `2560 / 2560` | `2560 / 2560` | PASS（`storage_h - height = 400 > 64` 失败） |
| `video-main` (`frames/rejects/surf0`) | `406 / 0 / 3840×2160` | `223 / 6696 / 3840×2160` | `207 / 6458 / 3840×2160` | 期望递增出帧 | `surf0` 停留 `3840×2160` |
| `Wave5` (`cmd/rej/out/inst0/pic`) | `217 / 0 / 43635 / 3840×2160 / 103` | `9 / 0 / 89 / 3840×2560 / 0` | `9 / 0 / 89 / 3840×2560 / 0` | — | 序列头 89B，无裁切，`30000/1001` |
| `m7-trace.so` `size@` 分布 | `3840x2160` | `3840x2560: 299`, `3840x2160: 1` | `3840x2560: 287`, `3840x2160: 1` | — | `og_size_6k_before` 已生效 |
| `m7-trace.so` `rec6@` 分布 | `5600x3184` | `5600x3728: 49`, `5600x3184: 3` | `5600x3184: 43`（未改 REC6） | — | 符合 V11/V12 mask 设计 |

关键执行点命中：`v11-07fe` 为 `40c414b8=1, 40c71cc8=4, 40c72b44=1, 40c72e14=1, 40e46678=0, 40e54dd4=48`；`v12-30ee` 为 `40c414b8=1, 40c71cc8=5, 40c72b44=1, 40c72e14=1, 40e46678=0, 40e54dd4=45`。

## 3. 明确归因与缺失固件寄存器地址

### 3.1 直接归因：**V11 / V12 `WL.PATCH` 漏改上游缩放器主输出与供应高度寄存器**
逐项核对 `nikon-expeed-main-output.h`（第 134–169 行）：
- `width = 3840 <= 4096`、`storage_h = 2560 <= 4096`、`stride = 5120 <= 8192`、`reservation = 0xc80000 (13,107,200 B) <= 32 MiB`，全部**在模型允许范围内**；
- `wh = 0x0a000f00`、`uh = 0x05000f00`、`r200 = r600 = 9`、`r218 = 0xc80000`、`r618 = 0x640000`、`r21c = r220 = r61c = r620 = 0x1400`、`b0c = 0x1000200`，**全部与 `3840×2560 packed10` 完全一致**；
- **唯一触发拒收的子条件**是 `storage_h - height > 64`（`2560 - 2160 = 400 > 64`），其中 `height` 来自 `s->engine1542_config[18][0x30/4]`（即硬件寄存器 `0x15423330`）。
- 因此：**主因不是 QEMU `video-main-output` 模型对 `2560` 高度/步长/`+0x218`/`reservation` 过严，也不是 `WL.PATCH` 漏改 `yuvcmp` `+0x218`；真正漏改的是上游 `engine1542` 缩放器与供应高度。**

### 3.2 缺失的固件寄存器地址、原值与期望值（C1.03 `eg2295_0103d0.bi` 反汇编定位）

| 硬件寄存器 | 对应 QEMU 状态 | 实测原值 | 期望值 | 固件写入指令 / 函数链路（`eg2295_0103d0.bi`） |
|---|---|---|---|---|
| `0x15423330` | `engine1542_config[18][0x30/4]`（主输出缩放器 #3 输出高 `out_h`） | `2160` (`0x0870`) | **`2560` (`0x0a00`)** | `0x40c27784..0x40c2778c`（`[x0+0x30] <- [x1+0x22] & 0x3fff`）← `0x40c2682c`（`0x40c26844: bl #0x40c276c8`, `base = 0x15420000 + 0x3300`）← `0x40cb99ac`（调用点 `0x40cb9820`、`0x40cb9d2c`） |
| `0x1542331c` | `engine1542_config[18][0x1c/4]`（主输出缩放器 #3 输入高 `in_h`） | `2160` (`0x0870`) | **`2560` (`0x0a00`)** | `0x40c27748..0x40c27750`（`[x0+0x1c] <- [x1+0x16] & 0x3fff`），同上 `0x40c2682c` / `0x40cb99ac` |
| `0x1542301c` / `0x1542311c` / `0x1542321c` | `engine1542_config[15..17][0x1c/4]`（缩放器 #0..#2 输入高） | `2160` (`0x0870`) | **`2560` (`0x0a00`)** | 同函数 `0x40c276c8`（调用点 `0x40c26738`、`0x40c26788`、`0x40c267e0`） |
| `0x15421150` | `engine1542_config[1][0x50/4]`（4K supplier 高度） | `2160` (`0x0870`) | **`2560` (`0x0a00`)** | `0x40c25394..0x40c2539c`（`[x8+0x50] <- [x1+0x1a] & 0x7fff`，位于 `0x40c25364`，经 `0x40cb781c` 调用）与 `0x40c279d4..0x40c279dc`（`[x19+0x50] <- [x20+0x1a] & 0x3fff`，位于 `0x40c27894`） |

> 注意：`engine1542_bases` 映射（`nikon-z63-z9lab.c:14450`）中 `config[1]=0x15421100`、`config[6]=0x15422300`、`config[15..18]=0x15423000..0x15423300`。尽管 `OG_C103_OUT_H_VA`（`0x0A02BA379E`）与 `og_size_6k_before`（`0x410362FC`）已产出 `3840×2560`，但在 `v11-07fe` 和 `v12-30ee` 中均未同步到上述 `0x15423300` / `0x15421100` 寄存器。

### 3.3 附带发现：后续 QEMU 次级门控（将在修复 `0x15421150` 后触发）
在 `qemu/z502-movie-lut.patch`（`nikon-z63-z9lab.c` 约第 15034 行 `engine1543_video_ready()`）存在硬编码 16:9 / `2160p` 限制：
```c
!a[0x4c/4] || !a[0x50/4] || a[0x4c/4] > 4096 || a[0x50/4] > 2160 ||
((a[0x4c/4] | a[0x50/4]) & 1) || a[0x4c/4] * 9 != a[0x50/4] * 16 ||
```
在后续阶段将 `WL.PATCH` 的 `0x15421150` 修正为 `2560`（3:2，`3840×2 == 2560×3`）后，须同步在 `z502-movie-lut-model` 门控下放宽该检查以支持 `3840×2560` 3:2 输入。

## 4. 下一步建议（供阶段 1 后续步骤执行）
1. **不要直接放宽 `nikon-expeed-main-output.h` 掩盖 `storage_h - height = 400`**——该校验正确拦截了缩放器主输出仍停留在 `2160` 行的事实（也解释了为何真实固件下即使 YUVCMP/Wave5 声明 `3840×2560`，末尾行仍缺乏缩放器真实输出）。
2. 在离线候选（如 `.local/m7/diagnostic/` 的新 `WL.PATCH` 版本，严禁修改 `z50ii_af_upgrade/`）中核查并补全 `0x40cb99ac` / `0x40c2682c`（`0x1542331c`, `0x15423330`）与 `0x40cb781c` → `0x40c25364` / `0x40c27894`（`0x15421150`）的上游高度传递。
3. 同步在 `qemu/z502-movie-lut.patch` 中（仅限 `s->z502_movie_lut_model`）放宽 `engine1543_video_ready()` 的 `a[0x50/4] <= 2160` 与 `16:9` 硬编码，实测录制 `3840×2560` `.MOV` 并用 `ffprobe` + 底部 16 行亮度验真。
4. 临时诊断噪音清理（阶段 1 步骤 2）：已从 `~/.cache/z502-c103-qemu/5c08f8827b2570df/src/hw/arm/nikon-expeed-main-output.h` 移除临时 `M7_MAIN_MISMATCH` `fprintf` 日志，并删除 `.local/m7-diag/` 与 `.local/m7-diag-build/`；stock 验收二进制 `.local/m7-build/qemu-system-aarch64`（SHA-256 `2d80e512bbcf8a8b4998ff3b6f9cfa8f398f56a7186904abdd6b668519631f7b`）、`z50ii_af_upgrade/` 历史发布包、原厂 `.bi` 与 `G:\` 均保持原样未修改。
