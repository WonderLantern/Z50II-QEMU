# M4-9a (Qwen4 GSQ · WSL 实跑收官)：独立 14-bit HE 像素解码 + 修复拍后关机 + 3×JPG/3×HE NEF 连拍关门

## 背景（基于 `main@002df79` 与已有工作树 `../z502-c103-m4-final`）
- 已有工作树：`F:\qwen3.8\nikonea\z502-c103-m4-final`（分支 `m4/he-nef-and-postshot-lv`，内含 HE 编码器移植与 WSL 构建缓存 `/home/a/.cache/z502-c103-qemu/3fa27d1fc6608c7a`）。
- 已达成：首张真实 `DSC_7826.JPG`（518,032 B MPF）+ `DSC_7826.NEF`（8,299,008 B 14-bit HE TicoRAW）已落盘导出并通过结构审计，拍后 Live View 正常恢复。
- 剩余 3 项收官目标即可 100% 关闭 M4：
  1. 编译独立 `he_nef_decode_cli` 并对 14-bit HE NEF 通过 `--require-nef-pixels` 真像素解码；
  2. 定位并修复第 1 张拍后 ~16 s 的 `Z63_POWER (pc=0x40c161e0)` 关机，跑通 **连续 3 张 RAW+JPEG**；
  3. 将构建缓存中的 2 处有效修改同步回 Git 补丁、清除临时调试 `fprintf`、通过 `audit_m4_final_patches.py --strict` 与全套回归。

## 执行步骤（严格在 `F:\qwen3.8\nikonea\z502-c103-m4-final` 中进行）

### Step 1：编译独立 HE 解码器并验证首张 `DSC_7826.NEF` 真像素解码
- 在 WSL 中执行：
  ```bash
  python3 ../z502-c103-qemu/tools/build_he_decoder.py \
    --he-public-dir ../ycx81-z8-qemu/qemu/nikon-he-public \
    --out .local/bin/he_nef_decode_cli
  ```
- 导出 `.local/runs/m4-final/tmpm3mxjln_/card.img`（或直接对已导出的 `DSC_7826.NEF`）运行：
  ```bash
  python3 ../z502-c103-qemu/tools/audit_media_c103.py <exported_dir> \
    --min-jpg 1 --min-nef 1 \
    --nef-decoder-exe .local/bin/he_nef_decode_cli --require-nef-pixels
  ```
- 确认 `DSC_7826.NEF` 的 14-bit 独立像素解码 **PASS**（退出码 0）。

### Step 2：1 行诊断定位拍后 16 s `pc=0x40c161e0` 现场并修复，跑通 3 连拍
- 在缓存 `/home/a/.cache/z502-c103-qemu/3fa27d1fc6608c7a/src/hw/arm/nikon-z63.c` 的 `z63_power_hold_dropped()` 中临时打印 `x30 (LR)`、`s->gpio_config[0][3]`、`s->extint.level[0]`、`s->extint.pending[0]`，增量 `ninja` 编译后跑一次 `tests/m4_he_still.py`；
- 依据实测 `LR` 与 `gpio_config[0][3]` 定位根因并做最小干净修复（**严禁 `guest_writes`、严禁屏蔽 `power-hold` 机制本身**）；
- 重跑 `tests/m4_he_still.py`，确认 **3 次快门释放全部落盘**（`DSC_7826..7828.JPG` + `DSC_7826..7828.NEF`），每次拍后 Live View 正常恢复、0 `Err`、0 `UNMODELLED`、0 `Z63_STOP`；
- 对 3 对导出照片运行 `audit_media_c103.py --min-jpg 3 --min-nef 3 --nef-decoder-exe .local/bin/he_nef_decode_cli --require-nef-pixels` 确认 **EXIT=0**。

### Step 3：补丁同步、干净重建与全量回归
- 将缓存中全部有效修复干净落盘到 `z502-c103-m4-final/qemu/` 对应补丁（包含 `z502-sd.patch` NoC group 12 8 对窗无 32-bit 回绕、`z502-sensorif-dump.patch` `pc==0x40c07cb4` 11 段 RAMDMP、以及 Step 2 根因修复），移除所有临时 `fprintf`（`Z502_HE_FAIL`/`Z502_151_REJECT`/`Z502_151_CTRL_REJECT`/`ZF_SD_G12`/临时诊断日志）与 `.local/_diag_*` 临时脚本；
- 运行 `python3 ../z502-c103-qemu/tools/audit_m4_final_patches.py --repo . --strict` 确认 **7/7 PASS**；
- 使用 `python3 tools/build.py` 从补丁干净重编 QEMU 10.2.4，复跑：
  - `tests/m4_he_still.py`（3×JPG + 3×HE NEF + 独立像素解码 PASS）
  - 5 组 WSL 回归：`smoke_z502.py --count`、`battery_z502.py`、`sensor_z502.py`、`sd_z502.py`、`m3_lens_sd_lv.py`
  - Windows `python tools/check_project.py` PASS
- 撰写 `docs/evidence/M4-final-3jpg-3he-nef.md`（≤ 60 行，记录 3 对文件字节数/SHA-256/像素解码与 5 组回归结果，零私密路径），在 `m4/he-nef-and-postshot-lv` 分支干净提交（不改 `project/roadmap.json` 与 `dashboard/index.html`）。
