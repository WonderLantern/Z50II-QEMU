# M4-8f: 14-bit HE NEF 独立解码 CLI 与 `audit_media_c103.py` 审计对接

## 1. `audit_media_c103.py --nef-decoder-exe` 契约核对
- **调用格式**（`tools/audit_media_c103.py:656-680`）：`subprocess.run([exe, INPUT.NEF, OUTPUT.u16le], timeout=120)`。
- **输出与校验**：`OUTPUT.u16le` 为无头小端 `uint16_t` active Bayer 光栅（已按 TIFF Tag `50829` `ActiveArea` 裁剪，缺省为全画幅），精确字节数 `2 * active_w * active_h`；逐像素校验 `< 16384`（14-bit）；要求至少一个 Bayer 相位存在非均匀方差（全零或均匀图判 `degenerate` 失败；非零退出码或尺寸/值域异常判 `error` 失败）。

## 2. `nikon-he-public` 入口与 Z50II `5600×3728` `sig_bytes` 兼容性结论
- **解码入口**：`parse_picture_header()` + `is_supported_picture_header()` 定位 `precinct_offset` 后调用 `decode_nikon_he_image(precinct_data, size, w, h, iqx_iqp_lut(), out_bayer)`；`nikon_he_bayer.h:46-48` 定义 `kLutBitWidth = 14`、`kClipMax = 16383`，输出原生 14-bit RGGB。
- **Z50II `w=5600`（`half_pass_W=2800`）存在 off-by-1 缺陷**：
  - `nikon_he_subband_config.cpp:46-53` 对 5 级小波 LB 0/1/3 计算 `ng_5level = {22, 22, 44, 88, 175, 350}`，合计 `sum(ceil(ng/8)) = 3+3+6+11+22+44 = 89` 位 → 需 **`sig_bytes = 12` 字节**（LB 2/6 `ng_LL=700` 与 LB 4/5/7 `2×350` 均为 88 位 = 11 字节）。
  - `nikon_he_precinct_header.h:75-77` 的 `compute_f20(2800) = (2800 + 255) / 256 = 11` 字节（88 位），且 `nikon_he_precinct_header.cpp:96` 将全部 8 个 LB 均赋为 `out.f20`（11），导致 `nikon_he_precinct_decode.cpp:184` 在 LB 0 sb 5 触发 `sig_reader.underflow()` 失败且游标少跳 1 字节。
- **所需 1 处补丁**（上游 `nikon-he-public` 侧）：将 `nikon_he_precinct_header.cpp:96` 改为按各 LB 子带 `ceil(sum(ceil(ng/8))/8)` 计算 `out.lb_sig_bytes[lb]`（LB 0/1/3 为 `12`，LB 2/4/5/6/7 为 `11`，并与 `out.total_size` 核对）。

## 3. WSL 一行编译命令（零第三方依赖）
```bash
NIKON_HE_DIR=../ycx81-z8-qemu/qemu/nikon-he-public
g++ -std=c++17 -O2 -Wall -Wextra -I"$NIKON_HE_DIR" \
  tools/he_nef_decode_cli.cpp "$NIKON_HE_DIR"/nikon_he_*.cpp \
  -o /tmp/he_nef_decode_cli
```

## 4. `audit_media_c103.py` 接入与验证
```bash
python3 tools/audit_media_c103.py /path/to/DSC_7826.NEF \
  --nef-decoder-exe /tmp/he_nef_decode_cli --require-nef-pixels
```
- 新增文件：`tools/he_nef_decode_cli.cpp`、`tests/test_he_nef_decode_cli.py`、`docs/evidence/M4-8f-he-decode-audit.md`（未修改任何现有文件）。
- 契约单测：`python3 -m unittest discover -s tests -p test_he_nef_decode_cli.py -v`（10/10 PASS，零二进制入库）。
