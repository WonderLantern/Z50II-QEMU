# M5-3c · v18 四模电量 HUD 实测（拍照 LCD/EVF，录像映射缺口）

- 分支 `m5/v18-four-mode-hud-live`，基线 `main` `4630e0a`。新增 `tests/m5_v18_four_mode_live.py`、`tests/test_m5_v18_four_mode.py` 与本文件。
- 未改 `qemu/*.patch`、`tools/m5_*.py`、`z502_webui/`、`project/roadmap.json`、`dashboard/index.html`；零 guest 内存写。

## 1 眼感切换实测（stock vs V1.1，`--eg-patch .local/inputs/eg_v11.bi`）

| 模式 | View ID | 切换 | 扫描尺寸 | 电池 ROI (x,y,w,h) | stock→V1.1 差异 |
| --- | --- | --- | ---: | --- | --- |
| 拍照 LCD | 0x15 | eye=far（冷启动初始）| 720×480 | 650,392,69,38 | 834 / 2622 px（31.81%）|
| 拍照 EVF | 0x16 | eye-near=True（QMP qom-set）| 1024×768 | 658,397,56,27 | 834 / 1512 px（55.16%）|

- eye-near 后 `zf-panel-state`: unit=1 mode=1 lcd.blank=true evf.blank=false evf 1024×768；eye-far 后回 mode=0 lcd.blank=false。
- 两轮各 1 次冷启动；board_log_counts：UNMODELLED 0→0、Z63_STOP 0→0；Err 屏 0，禁止哈希未命中（含 `84adbe84e6da`/`1a5a1a84d29c`/`e1d3914e5da9`/`55c89db328d7`）。
- EVF 帧由 `qom-set /machine zf-panel-snapshot <prefix>` 的 `.lcd.ppm`/`.evf.ppm` 取得（默认 screendump 只覆盖 console 0）。
- 诊断行 stock 149 / patched 92（`Z9_1508_GROUP ... (unmodeled output)` 单独计）。

## 2 录像 LCD / 录像 EVF：硬件映射缺口（未实测像素）

- `qemu/hw/arm/nikon-z502-matrix.h` 的 `z502_matrix_names` 4×5 仅 11 格有名字；9 格 NULL：PF1×PF11、PF2×PF7..PF11、PF3×PF11、PF4×PF7、PF4×PF11。无 photo/video/lever 名。
- `qemu/hw/arm/nikon-z502-inputs.h` 仅 4 条镜像大小断言（mcu-image 0x80000 / loader 0x160000 / snor-user 0x2680000 / -bios 80017781），无输入映射。
- 候选 `PF2×PF9`（0-index row1 col2，`Z502_MATRIX_KEY(1,2)=0x80`，M1-4 §9 state index 4）：临时命名后注入，画面退 HUD，QEMU 停 `Z63 BLK-FAM unmodeled write addr=0x015432004 size=4 value=0x101 pc=0x040c26e08`（exit 3）。
- 结论：view17/view18 不可达；其余 7 个未命名格也非录像。合同测试 `tests/test_m5_v18_four_mode.py` 7 项锁住这些位。

## 3 battery-standin on / off（V1.1）

| 输入 | 0x0A03CAEE1C | 0x0A03CAEE94 | 0x0A03CAF3EC | HUD |
| --- | ---: | ---: | ---: | ---: |
| on | 100 | 8200 | 0x17a2 (6050) | 0% |
| off | 0 | 0 | 0x17a2 (6050) | 0% |

- on 的满电只在电池服务字段（100 / 8200 mV）；v18 只读 F3EC=6050 mV（LUT<6020）→ 0%。
- 同相位 HUD 电池 ROI 像素差 0（去边框列后，2622 px）；两种输入 HUD 像素一致。→ v18 HUD 不随 battery-standin 变。

## 4 复现与门禁

```powershell
wsl.exe --exec python3 tests/m5_v18_four_mode_live.py --eg-patch .local/inputs/eg_v11.bi --json-out .local/m5-3c/last-four-mode-audit.json
python -m unittest discover -s tests -p test_m5_v18_four_mode.py -v
python tools/check_project.py
python tools/audit_release_readiness.py --repo . --strict
```

- `m5_v18_four_mode_live.py` exit 0：pass true，still LCD / still EVF 的 ROI 差均 PASS，errors 空。
- `check_project: PASS`；`audit_release_readiness --strict: PASS`（5/5）。
