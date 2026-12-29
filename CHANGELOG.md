# Changelog / 更新日志

All notable changes to **Nikon Z50II C1.03 QEMU (`z502-c103-qemu`)** are documented in this file.

---

## [2026-12-29] — M7-Phase2 Dual-Track Audio+Video `.MOV`, Open Gate `engine1542` Root-Cause & M6 Usability Polish

### Highlights / 核心亮点
- **Native Dual-Track 4K 29.97p 10-bit H.265 `.MOV` (`hvc1` + `soun`) & C15 Stability**
  - Completed gated `soun` audio track closure (`pcm_s24le`, 48 kHz, 2ch) via `nikon-z502-audio.h` & `z502-audio-hdmac.patch` (zero `guest_writes`, gated under `z502-movie-lut-model`), verified on continuous stock 4K 29.97p 10-bit H.265 recording (**216 frames / 7.207 s**, full dual-track `ffmpeg -xerror` decode pass).
  - Fixed intermittent QMP `BrokenPipeError` in `tests/m5_v11_precapture_live.py`, achieving **6/6 consecutive PASS** on C15 (`18 NEF / 0 JPG` stable).
- **Open Gate (`3840×2560`) `video_main` Root-Cause Diagnosis**
  - Published [docs/evidence/M7-opengate-diag.md](docs/evidence/M7-opengate-diag.md) pinning the exact `engine1542` upstream height registers (`0x15423330`, `0x1542331c`, `0x1542301c`–`0x1542321c`, `0x15421150`) and C1.03 firmware write chains (`0x40c276c8` / `0x40c25364` / `0x40c27894`), and generalized `tests/m7_movie_live.py` `--stock-menu` for `v11-*` / `v12-*` profile comparisons.
- **M6 Experience & Lifecycle Polish**
  - Added Windows one-liner WSL wrapper [`z502.ps1`](z502.ps1) (with unit tests `tests/test_z502_ps1.py`), automatically supplying `--lens --battery-standin --dx-pattern colorbars --qmp-socket /tmp/z502.sock`.
  - Added WebUI **Pause / Resume / Restart / Download PNG**, isolated per-session temp directories, and reliable QEMU cleanup on exit (`test_webui.py` 31 OK, `test_launch_z502.py` 19 OK, `check_project.py` 470 tests OK).

### 中文摘要
- **原厂 4K 29.97p 10-bit H.265 双轨录停（`hvc1 + soun`）与 C15 稳定性**：在 `z502-movie-lut-model` 门控与零 `guest_writes` 原则下补齐原生 `soun/lpcm`（`pcm_s24le` 48 kHz 2ch）音轨，实测连续录停 **216 帧 / 7.207 秒**双轨全帧解码通过；修复 C15 偶发 QMP `BrokenPipeError`，实现 6/6 连续稳定通过（`18 NEF / 0 JPG`）。
- **Open Gate `3840×2560` 精确寄存器归因**：沉淀 [M7-opengate-diag.md](docs/evidence/M7-opengate-diag.md)，锁定上游 `engine1542` 高度寄存器（`0x15423330` / `0x1542331c` / `0x1542301c`–`0x1542321c` / `0x15421150`）写入链，并通用化 `m7_movie_live.py` 菜单扫描以支持 `v11-*` / `v12-*` 对照。
- **M6 易用性与生命周期收尾**：新增根目录 Windows 一键脚本 [`z502.ps1`](z502.ps1)（含单测），补齐 WebUI 暂停/恢复/重启/下载 LCD PNG、独立临时会话目录与退出可靠进程回收（`check_project.py` 470 项全绿）。

---

## [2026-12-29] — M7 Native 4K 29.97p 10-bit H.265 Movie Recording & Open Gate Diagnostics

### Highlights / 核心亮点
- **Native Stock 4K 29.97p 10-bit H.265 `.MOV` Recording Closure (M7)**
  - Statically verified the Z50II photo/video lever (`PF4 × PF7`, matrix row 3 / col 0, SPI body report offset `0x53`) and WAVE521C GIC interrupt (`INTID 120` / `SPI 88`, ISR `0x40c351e0`) against stock C1.03 firmware (`ex2295_010300.bi` & `eg2295_0103d0.bi`).
  - Added modular movie/LUT/audio QEMU models (`nikon-z502-movie.h`, `nikon-z502-movie-lut.h`, `nikon-z502-audio.h` and patches `z502-movie.patch`, `z502-movie-lut.patch`, `z502-audio-hdmac.patch`) with **zero `guest_writes`** and explicit QOM gating (`z502-movie-lut-model`, default off) to preserve still/C15 paths.
  - Closed end-to-end native recording under stock C1.03 EG + real STM32F4 EX (`-smp 4,maxcpus=5`, `mcu-peer=off`, `gfx-skip-unmodelled=false`): menu selection to `3840×2160 30p H.265 10-bit N-Log`, record start/stop, and SD export of `DSC_7826.MOV` (`174,451 B`, `compatible_brands=qt niko`, HEVC Main 10 `hvc1`, `3840×2160`, `yuv420p10le`, `30000/1001`, `102 frames`, `3.4034 s`), independently verified via `ffprobe` and full-frame `ffmpeg -xerror` decode with zero faults.
  - Added offline Open Gate descriptor/MMIO replay & diagnostic tooling (`tools/m7_replay.py`, `tools/m7_candidate.py`, `tools/m7_evidence.py`, `tools/m7_wave5.c`, `tests/m7_movie_live.py`, `tests/test_m7_movie_h265_og.py`) and full evidence report ([docs/evidence/M7-movie-h265.md](docs/evidence/M7-movie-h265.md)).
- **Known Limitations (Documented Honestly)**
  - Current stock `.MOV` contains 1 video stream (`nb_streams=1`, no `soun` audio track yet); long-recording audio/video clock coupling and real-camera Open Gate candidates remain tracked as follow-up work.

### 中文摘要
- **原厂 4K 29.97p 10-bit H.265 整机录停闭环（M7）**：
  - 通过静态反汇编实证 Z50II 拍照/视频拨杆（`PF4 × PF7`）与 Wave5 真实 GIC 中断（`INTID 120` / `SPI 88`），以模块化方式新增视频管线、154C LUT（`z502-movie-lut-model` 默认关闭隔离拍照路径）与音频 HDMAC 补丁，**全程零 `guest_writes`**。
  - 实机同源固件（EX + EG）在整机 QEMU 中完成菜单切换至 `3840×2160 30p H.265 10-bit N-Log`、按键起录与停录，并从虚拟 SD 卡导出 `DSC_7826.MOV`（`174,451 B`、HEVC Main 10、`3840×2160`、`yuv420p10le`、`30000/1001`、`102` 帧 / `3.40s`），经 `ffprobe` 与 `ffmpeg -xerror` 全帧解码校验通过，且 M0–M5（single / C15 / FX 三态）回归与严格发布审计全绿。
  - 新增 M7 整机探针、证据验收脚本与离线 Open Gate 回放验算工具（[docs/evidence/M7-movie-h265.md](docs/evidence/M7-movie-h265.md)）。
  - **已知限制**：当前成片为单视频轨（`nb_streams=1`，暂未封装 `soun` 音轨），长录双轨时钟耦合与真机 Open Gate 候选留作后续演进。

---

## [2026-12-28] — WebUI Camera Controls Fix & Plugin Engineering Standards

- **WebUI Camera Controls & Mode Dial Fix**
  - Fixed `Camera.mode()` and `tools/camera_macro.py` passing `str(adc)` to QOM string property `mcu-mode-adc`.
  - Tuned MCU key press hold timing (`0.35s` for standard keys, `0.55s` for `MENU`) to match STM32F4 matrix scan + debounce under TCG; documented required interactive WebUI launch flags (`--dx-pattern colorbars`, `--battery-standin`, WSL `/tmp` QMP socket) in [docs/USER-GUIDE.md](docs/USER-GUIDE.md) and [docs/PLUGIN-DEV-STANDARDS.md](docs/PLUGIN-DEV-STANDARDS.md).
- **Plugin Tooling & Standards Solidified**
  - Added 64 KiB NOR unit footprint reporting and `--max-nor-units` gate in `tools/zplugin_to_patchmap.py`.
  - Added `i-menu-roundtrip` macro preset in `tools/camera_macro.py` and published [docs/PLUGIN-DEV-STANDARDS.md](docs/PLUGIN-DEV-STANDARDS.md).

---

## [2026-12-26] — Core Milestones M0–M5 100% Complete

- Closed M0 (Bring-Up), M1 (Real STM32F4 MCU Co-Sim), M2 (LCD/EVF/Touch/Menu), M3 (DX Live View & SD Card), M4 (3× Stock MPF JPEG + 14-bit HE NEF + Post-Shot LV Recovery), and M5 (Stock C15/C30 + V1.1 Combo Plugin E2E Acceptance + v18 Battery HUD).
