# M7 Workpack（给 ChatGPT）：补全 `z502-c103-qemu` 的 H.265 录影 / ISP 缩放 / Wave5 编码管线（用于离线闭环 Z50II C1.03 3840×2560 Open Gate）

## 背景与目标
真机 Nikon Z50II C1.03 上反复按录制/重启测试效率太低且容易卡死。目前已刷好支持免拔卡 USB/PTP (`Z5P1`) 的 **`COMBO-v4.1.1-FXCore-OG-ZS2-Full.zplugin` (`loader_id = 0x5A500106`)**，且 **3840×2560 10-bit H.265 录制、容器尺寸 (`NCTG[0x0101]=0x0F00×0x0A00`) 与 0 错误解码已打通**（`DSC_7873.MOV` 639 帧 505.8 MB、`DSC_7876.MOV` 99 帧 80.9 MB）。

**唯一未解问题**：
1. 现有实测成片 `rows 0..2175`（`0x0880`）是真实 10-bit 画面，**`rows 2176..2559` 是未写入平值内存（`mean=53121.0, std=0.0`）**。
2. 尝试开启 `desc_bld`（`0x40CC5BC8`）、`og_size_6k` 全 3728 行（`0x410362FC`）等补丁时，真机出现按下卡死/黑屏或按停卡死，需要 **QEMU 完整跑通 H.265 4K 10-bit 录影 → 停录 → 回放闭环并暴露行计数/缓冲/寄存器不匹配断言**。

---

## 只读输入与仓库边界
- **QEMU 仓库**：`F:\qwen3.8\nikonea\z502-c103-qemu`
  - 已有基础（直接复用，不要重写）：`qemu/z502-he-still.patch` 中已存在 `wave5_model`、`wave5_irq_number`、`wave5_realized`、`capture_nv16_model`、`engine150c_bit6_model`、`video_header_stop_model`、`engine152c_stream_model`、`image_bank_model`、`video_raw_transport_model`。
- **原厂固件（只读，严禁修改）**：
  - `F:\qwen3.8\nikonea\firmware\Z50_2_0103\eg2295_0103d0.bi`（`BASE_VA = 0x40160000`, `DATA_BASE = 0x09FDFB2000`, SHA-256 `824b1cfbaca58e29351bf997eb385bc04eb84da8006074968dff5764dd7ef7a8`）
  - `F:\qwen3.8\nikonea\firmware\Z50_2_0103\ex2295_010300.bi`
- **当前已刷入真机并通过 M0–M5 全门禁的底座与补丁（只读参照）**：
  - 发布目录：`F:\qwen3.8\nikonea\z50ii_af_upgrade\local_releases\c103-v4.1.1-fxcore-og-zs2-20261228\`
    - `COMBO-v4.1.1-FXCore-OG-ZS2-Full.zplugin`（`8,681,248 B`, SHA-256 `0be655372a8e6d7d5df262267ac596633f3f9de26efcf56e13f8cb60499c7595`, `eg_sha256=f9a63bd63ff6b09c3e3f113bee0fc15e3e932a7e49e894ff69f0bdd5d1c1ad2e`）
    - `loader_manifest.json`（53 处钩子）
  - 最新 `WL.PATCH` 源码：`F:\qwen3.8\nikonea\z50ii_af_upgrade\sessions\c103-v4.1.1-fxcore-og-zs2-20261228\wl_patch_og_zs2.c`（`v11`, `out\WL_ZS2_V11.PATCH`, `23,512 B`, CRC32 `0xE52BB8D5`）
- **参考对照（只读）**：
  - `F:\qwen3.8\nikonea\z50ii_af_upgrade\sessions\c103-v5.0-fxcore-debug-20261228\ref_z52_fxcore\features\video\h265_opengate\{h265_opengate.c, h265_hooks.c}`
  - `F:\qwen3.8\nikonea\firmware\Z5_2_0120\eg2270_0120i0.bi`
  - `https://github.com/QHXWL/zf-mods/blob/main/docs/features/opengate-dx.zh-CN.md`（确认 Issue #8 底部 16 行重复问题）
- **严禁**：修改原厂固件、修改历史 `local_releases/`、调用 `ZFlashCli.exe`、写入 `G:\`。

---

## 真机实测基线（必须作为 QEMU 回归断言依据）

### 1. `v11` 真机 `enable=0` 原厂 4K 29.97p 10-bit H.265 完整 `OG_FLIGHT`
```
mode_3_hits=16918   mode_6_hits=2532   mode_9_hits=0
resv50_calls=3      resv49_calls=3
desc_bld_calls=2    desc_reg_calls=3
size6k_calls=12994  size6k_last_w17=5568  size6k_last_h_in=3184  size6k_last_out_in=2160
plan_calls=10154    plan_last_t=3         plan_last_area=2
dims_calls=9164     sens_copy_calls=3     eb14_calls=1442        rate_calls=9
nctg_installed=1    nctg_calls=1          nctg_last_c4=0x08700f00
hv_stop_hits=1      enc_count=1
enc[0]: c=12 w=3840 h=2160 fps=30 rc=0 og=1
desc[0]: src=2 w=3840 h=2160 st=0x1400 3c=0 40=0  42=0x0000   # hv_reg
desc[1]: src=2 w=3840 h=2160 st=0x1400 3c=0 40=0  42=0x0000   # hv_reg
desc[2]: src=1 w=3840 h=2176 st=0x1400 3c=2 40=16 42=0x0000   # hv_bld (#1 start!)
desc[3]: src=1 w=3840 h=2160 st=0x1400 3c=0 40=0  42=0x0000   # hv_bld (#2 stop @ 0x40E4667C!)
desc[4]: src=2 w=3840 h=2160 st=0x1400 3c=0 40=0  42=0x0000   # hv_reg
```

### 2. 已实机验证的关键地址（C1.03）
- **`og_size_6k`**：`0x410362FC` (`b #0x41036578`, orig `0x1400009F`) — 与 Z5 II `0x4103D638` 一一对应。**`w16=3840` 为活跃寄存器**；且与 `1280×852` 分支共用。
- **`og_plan_0/1`**：`0x41034164` (`bl #0x41035DA8`), `0x41033C5C` (`b #0x41035DA8` 尾调用!)；`area==2`。
- **`og_dims_0..4`**：`0x410340BC/41BC/4244/42CC/4354` (`bl #0x41034124`)。
- **`og_sens_copy`**：`0x410816B4` (`bl #0x41248500` memcpy, `dst=0x0A04946C44`, `src=REC6+0x19C`, **`len=0x78`**)。
- **`REC6`**：`0x0A02980F40`（`BLOCK_OPEN=0x0A02BA3738` `[0x30b,0x200,0x700,0xc,0xc,0xc,0x11d,0]`, `BLOCK_STOCK=0x0A02BA3768` `[...,0x00d,0]`）。
- **`SENS_COPY1/2`**：`0x0A04946C28` / `0x0A04946C44`。
- **`.data` 6 个几何字**：`0x0A02BA3236` (`eb14.h`), `0x0A02BA3262` (`ead0.h`), `0x0A02BA328E` (`act.h`), `0x0A02BA37AA` (`crop_y`), `0x0A02BA37AE` (`crop_h`), `0x0A02BA379E` (`out_h`)。
- **`hv_bld` / `hv_reg`**：`0x40CC5BC8` / `0x40CC6358` → `0x40C71CC8`（`0x40C72038..0x40C72068` 将 `desc+0x3C` bits `[1:0]` 和 `desc+0x40` bits `[21:16]` 直接写入硬件寄存器 `x8+x22`）→ `0x40C74A10`。
- **`hv_stop`**：`0x40E46678`（紧接 `0x40E4667C: bl 0x40cc552c` 即 `hv_bld` #2）。
- **`Pool 0x49` / `0x50`**：`0x0A02B3CCE0` (`0x7F8000×42`, `334.7 MiB`), `0x0A02B3CE20` (`0x88D000×5`, `42.8 MiB`)。
- **`CheckEncOpenParam`**：`0x40C414B8`（允许 `[256..8192] × [128..8192]`）。
- **`NCTG[0x0101]`**：指针槽 `0x0A02983678` → `0x406DB0D8` (`a1+0xC4: 0x08700F00 -> 0x0A000F00`)。

### 3. `ZeroSwap-v2` (`0x5A500106`) + `v11` 真机完整对照矩阵
| `mask` | 变化项 | 真机结果 | 备注 |
| :--- | :--- | :--- | :--- |
| `0x0000` | `enable=0` 全透传 | **PASS** | 53 处跳板 100% 安全 |
| `0x00EA` | `resv50 + geom + rate + nctg + desc_reg` | **PASS** | `enc=3840×2560, nctg_fixes=1` |
| `0x20FA` | `0x00FA + og_size_6k 仅改 out_h=2560` | **PASS** (`DSC_7876.MOV`) | `size6k_fixes=12140, rec6_swaps=1458`，但 `rows 2176..2559` 仍平值 `53121.0` |
| `0x00EE` (`v10`) | `0x00EA + desc_bld`（保留 `+3c/+40`） | 能录，**按停卡死** | 疑 `hv_bld #2 (2160)` 停录路径被误改 |
| `0x00FA` (`v10`) | `0x00EA + plan_a 调 og_sync_rec6` | **按下卡死** | `v11` 已移除 `plan_a` 写入 |
| `0x01EA` (`v10`) | `0x00EA + og_size_6k 全 3728` | **按下卡死** | 无 `sens_copy/dims/REC6` |
| `0x07FA` (`v11`) | `0x00FA + og_size_6k(3728) + dims/ead0 + sens_copy` | **按下直接黑屏** | 未测 `desc_bld (h==0x0880 only)` |

---

## 本次任务：需要 ChatGPT 在 `z502-c103-qemu` 里补全的 4 个模块

1. **Movie LiveView & 4K 10-bit H.265 传感器/ISP 行计数契约模型**
   - 建模 Z50II 拨杆切到 Video（`movie`）→ 4K 29.97p 10-bit H.265 录制开始（`movie` 键 `PB1`）→ 写卡 `DCIM/xxxNZ502/DSC_xxxx.MOV` → 停录 → 恢复 Video LiveView。
   - **必须建模真实的几何/行数一致性断言**（不要静默吞掉）：
     - 传感器读出高度 `REC6` / `SENS_COPY1/2`（`3184` vs `3728`）与 ISP scaler（`0x410362FC` 输出 struct `[x19]` 的 `sens_h`, `act_h`, `crop_y`, `mid_h`, `out_h`）不一致时，**准确打印 mismatch 原因并模拟挂起/黑屏/行欠填**（而不是假装成功！）；
     - 严格记录 `hw` 写入的 `0x40C71CC8`（`desc_bld` / `desc_reg` 的 `+0x20, +0x24, +0x28, +0x2C, +0x30, +0x3C, +0x40, +0x42`）对应地址 `0x15649xxx` 的寄存器快照，用于离线直接定位 **`hv_bld #1 (2176)` vs `hv_bld #2 (2160)`** 的真正作用以及 **Issue #8（底部 16 行）**！
2. **Wave5 H.265 编码器（`wave5_model`）最小功能闭环**
   - 接通 `CheckEncOpenParam (0x40C414B8)`、`0x40C71CC8`/`0x40C74A10` 的帧缓冲表面描述（**记录 luma/chroma 实际填充行数**，例如写入行数 `< coded_height` 时必须把未写尾行填成哨兵值 `53121` 或显式告警，以便复现 `DSC_7873`/`DSC_7876` 的 `rows 2176..2559` 缺陷！）。
   - 生成可被 `ffprobe`/`ffmpeg` 解析的最小合法 `.MOV`（含真实 `SPS/PPS`、`NCTG[0x0101]` 与逐行像素图案/行号条纹）。
   - 完整模拟 `hv_stop (0x40E46678)` → `hv_bld #2 (0x40E4667C)` 停录释放顺序，**必须能复现 `0x00EE` 停录卡死的硬件状态机条件**。
3. **异常与诊断日志（关键！）**
   - 在 QEMU `stderr`/JSON 报告中清晰打印每次录制的：
     - `REC6` 与 `SENS_COPY1/2` 高度、`BLOCK_OPEN/STOCK`；
     - `og_size_6k` 输出 `[x19]` 全字段；
     - `0x40C71CC8` 每次写入的 `desc` 完整快照与对应 `0x1564xxxx` 寄存器值；
     - 编码表面实际写入行数 vs 描述符高度 vs `CheckEncOpenParam` 宽高；
     - 若发生超/欠行、黑屏、停录未归位、Pool 越界，输出明确断言与触发 PC。
4. **交付自动化回归脚本**
   - `tests/test_m7_movie_h265_og.py`：
     - **(A) 原厂基线**：`eg2295_0103d0.bi` 4K 29.97p 10-bit H.265 录 1 秒 → 正常停录 → `ffprobe` 为 `3840×2160 hevc Main 10`，全 `2160` 行真实填充；
     - **(B) `ZeroSwap-v2` + `WL_ZS2_V11.PATCH` 对照**：分别跑 `mask=0x0000`、`0x00EA`、`0x20FA`、`0x00EE`、`0x07FA`，**验证 QEMU 能精准复现真机表现（`0x0000`/`0x00EA`/`0x20FA` PASS，`0x20FA` 尾行 `2176..2559` 欠填告警，`0x00EE`/`0x07FA` 给出精确根因报告）**；
     - **(C) 目标验证**：基于 QEMU 给出的根因，离线找出使 **`rows 0..2559` 全部真实写入 + 正常录停 + `NCTG=3840×2560` + 无 Issue #8 底部 16 行异常** 的最小 `WL.PATCH` 组合（优先不重刷底座 `0x5A500106`）。

---

## 验收标准（DoD）
1. 不破坏现有 M0–M5（单拍 JPG + HE NEF、C15 `15+3`、3 行 `i` 菜单、FXCore 三态）全部通过。
2. 原厂 `eg2295_0103d0.bi` 4K 29.97p 10-bit H.265 录制-停录-`ffprobe` 全通。
3. 清晰输出 `0x00EE` 停录卡死、`0x07FA` 按下黑屏及 `2176..2559` 未写入的 **寄存器级 / 行计数级精确根因**，并给出经过 QEMU 闭环的修复补丁方案与哈希。
4. 严禁修改原厂固件、历史 `local_releases/` 或 `G:\`，严禁调用 `ZFlashCli.exe`，测试后清理 `/tmp/z502-*` 临时 4 GB `card.img`。
