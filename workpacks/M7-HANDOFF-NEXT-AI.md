# M7 交接单（续接 ChatGPT 未完部分）：Z50II C1.03 QEMU H.265 Open Gate (`3840×2560`)

## 一、项目与约束
- **QEMU 仓库**：`F:\qwen3.8\nikonea\z502-c103-qemu`（当前有未提交的 M7 改动，**严禁回滚**）
- **固件（只读）**：
  - `F:\qwen3.8\nikonea\firmware\Z50_2_0103\eg2295_0103d0.bi`（`BASE_VA=0x40160000`, SHA-256 `824b1cfbaca58e29351bf997eb385bc04eb84da8006074968dff5764dd7ef7a8`）
  - `F:\qwen3.8\nikonea\firmware\Z50_2_0103\ex2295_010300.bi`
- **真机已刷底座（`0x5A500106`，支持 `Z5P1` 免拔卡 USB）**：
  - 发布目录：`F:\qwen3.8\nikonea\z50ii_af_upgrade\local_releases\c103-v4.1.1-fxcore-og-zs2-20261228\`
  - `COMBO-v4.1.1-FXCore-OG-ZS2-Full.zplugin`（SHA-256 `0be655372a8e6d7d5df262267ac596633f3f9de26efcf56e13f8cb60499c7595`，`eg_sha256=f9a63bd63ff6b09c3e3f113bee0fc15e3e932a7e49e894ff69f0bdd5d1c1ad2e`）
  - 现行 `WL.PATCH` 源码：`F:\qwen3.8\nikonea\z50ii_af_upgrade\sessions\c103-v4.1.1-fxcore-og-zs2-20261228\wl_patch_og_zs2.c`（`v11`, CRC32 `0xE52BB8D5`）
- **原任务单**：`workpacks/M7-movie-h265-opengate-chatgpt.md`
- **已产出的详细诊断文档（必读）**：`docs/evidence/M7-movie-h265.md`
- **安全红线**：严禁修改原厂固件、历史 `local_releases/` 或 `G:\`；严禁调用 `ZFlashCli.exe`。

## 二、ChatGPT 已完成（不要重做）
1. **已构建/新增的代码与工具**（位于 `z502-c103-qemu`）：
   - `qemu/z502-movie.patch`、`qemu/hw/arm/nikon-z502-movie.h`、`qemu/m7-trace.c`（已编出 `.local/m7-build` 与 `.local/m7-trace.so`）
   - `tools/m7_wave5.c`（已编出 `.local/m7-wave5`，复用 `nikon-wave5-codec.h` + x265 无损 Main 10 + `NCTG[0x0101]`）
   - `tools/m7_replay.py`（隔离 Unicorn AArch64 回放 EG 原厂指令：`hv_reg` / `hv_bld` / `0x40C71CC8` / `0x40C74A10` / `og_size_6k` / `memcpy` / `CheckEncOpenParam` / `NCTG`）→ `.local/m7/replay.json`
   - `tools/m7_candidate.py`（生成离线 `WL52` ABI 3 **`v12`**，不改 `0x5A500106` 底座：`sha256=9a9cacf275e2265a8b464df26ad02bdfca7e11644bc3b5f426678dc89123227a`, 载荷 CRC32 `0xAC3E2003`）
   - `tests/m7_movie_live.py`、`tests/test_m7_movie_h265_og.py`、`tools/m7_evidence.py`
2. **既有回归全部保持 PASS**（`.local/m7-final-fx.log` / `.local/m7-final-media.log` / `.local/m7matrix.txt`）：
   - `wl_patch`（`v12`, `0x30EE`）、`empty+imenu`、`wl_skip`：**全部 `pass: True`、`unmodelled=0`、`z63_stop=0`、`z63_power=0`**
   - `single`（JPG + HE NEF）：`rc=0`
   - `c15`（`15+3`）：`rc=0`
3. **已从 C1.03 固件坐实的寄存器级结论**（见 `docs/evidence/M7-movie-h265.md`）：
   - `hv_reg`（`0x40CC60DC`）：通道 `0x1F2`，`0x40C71FEC` 写 **`0x15649244`**（注册窗口）
   - `hv_bld`（`0x40CC5568..5578`, `w2=0`）：通道 `0x1F4`，`0x40C72B44` 写 **`0x15661244`**（Y 窗口），`0x40C72E14` 写 **`0x15661644`**（UV 窗口）
   - `desc+0x3C` / `+0x40`：`0x40C72BA0` / `0x40C72BB4` 写 **`0x15661264`** 与 **`0x15661664`**（起录 `0x00100002` / `0x00080002`，停录 `0`）
   - 停录：`0x40E46678` 设 `w2=0` → `0x40E4667C` 调 `hv_bld`（`w3=2`）
   - `0x20FA` 为何欠填：`reg=0x0A000F00` 但 `bld` 仍是 Y `2176` / UV `1088`（差 `384`/`192` 行，吻合真机 `DSC_7873`/`DSC_7876` 的 `rows 2176..2559` 平值 `53121.0`）
   - `0x00EE` 停录问题：`v11` 护住了第二次 `bld`，但后续 `hv_reg` 仍可能因 `last_mode_was_og` 未清而重新激活 `session_active`；`v12` 已在 `hv_stop` 清除 `last_mode_was_og`
   - `0x07FA` 黑屏问题：早复制时 `sens_copy` 尚未激活，后续 tick 改 `REC6` 后副本仍是 `3184` 而 ISP 要 `3728`；且 `dims` 在 `t=3` 和 `t=6` 行为不同，`area=2` 不是充分条件

## 三、唯一剩余未完任务（按优先级接手）
1. **打通整机 QEMU 进入 Video LiveView 并触发 Wave5 录制**（当前 `.local/m7matrix.txt` 中 8 组 profile 全部 `BLOCKED: no confirmed Wave5 movie on guest SD`，`commands=0, writes=0, output_bytes=0`）：
   - **关键阻塞 1**：Z50II EX MCU 拍照/视频拨杆未打通（通用 `mcu-mode-lever` 对 Z50II 报 `requires a running native Zf MCU`；`PF2×PF9` 物理定义未证实；单独扫 GPIO 时 F5 后 LCD 全黑）。需静态反汇编 `ex2295_010300.bi` 找出**照片/视频拨杆真正的 EX MCU 引脚/I2C/ADC 通道**，并接入 `nikon-z502-c103`。
   - **关键阻塞 2**：核实 C1.03 `eg2295_0103d0.bi` 中 **Wave5 的真实 GIC INTID**（目前 QOM 中 `wave5` `irq_number=0`，未猜测）。
   - **关键阻塞 3**：整机跑通 `stock`（4K 29.97p 10-bit H.265 录 1s → 停录 → 导出 `DSC_*.MOV` → `ffprobe` 为 `3840×2160 Main 10`）及 `v11-0000` / `v11-00ea` / `v11-20fa` / `v10-00ee` / `v11-00ee` / `v11-07fa` / `v12` 对照。
2. **闭环真正的 3:2 全高（非纵向拉伸）候选补丁**：
   - `v12` 的 `0x30EE` 只把输出放大到 `3840×2560`（保留 `5568×3132` 输入，可能纵向拉伸，不能增加 3:2 视场）。
   - 目标是修复 **`0x17FE`（真 3:2 全高 `5568×3712 → 3840×2560`）** 中的早复制 `544` 行差、`dims` 过滤条件（区分 `t=3` / `t=6`）以及 `hv_bld` `+0x40`（对照 Zf Issue #8 底部 16 行），**确保只换 `WL.PATCH` 不重刷 `0x5A500106` 底座**。
3. **验证与交付**：
   - `python3 tools/m7_evidence.py` 返回 `0`；
   - M0–M5 回归（`fx` 三态、`single`、`c15`）保持全绿；
   - 更新 `docs/evidence/M7-movie-h265.md`（区分整机实测 vs 隔离回放 vs 合成样片，绝不夸大），清理临时 4 GB `card.img`。
   - 真机验收前不要叫用户反复按录制；整机 QEMU 闭环后再给 1 份最终 `WL.PATCH` + `OG.CFG` 供用户通过 USB（`z502_usb.py push`）一次性验收。
