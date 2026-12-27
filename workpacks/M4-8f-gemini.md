# M4-8f (Gemini · 纯代码与契约单测)：独立 14-bit HE NEF 解码 CLI 封装与 `audit_media_c103.py` 像素审计对接

## 背景（基于 `main@432aee7`）
- M4 首张真实 14-bit HE NEF（`DSC_7826.NEF`，8,299,008 B = 470,528 B TIFF/3 预览 + 7,828,480 B HE TicoRAW，5600×3728）已通过 `tools/audit_media_c103.py` 的结构审计，但像素解码阶段因缺少独立解码可执行程序返回 `pixel_decode_status="unavailable"`。
- 参考目录 `F:\qwen3.8\nikonea\ycx81-z8-qemu\qemu\nikon-he-public\` 提供了零外部依赖的 C++17 独立 Nikon HE 解码库（`nikon_he_decode.h` / `nikon_he_decode.cpp` 等）。
- 注意 Z50II 的唯一宽度 `w=5600`（`cols=2800`）在 5 级小波 LB 0 上有 `89` 位 significance bits（12 字节），而 `(2800+255)/256 = 11` 字节（88 位）——必须核对 `nikon-he-public` 的 `nikon_he_subband_config.cpp` / `nikon_he_precinct_header.cpp` 是否已正确按 `ceil(sum(ceil(ng/8))/8)` 计算（避免 off-by-1）！

## 任务目标（纯源码/文档阅读 + 编写工具与零二进制单测，不运行本地 git/wsl）
1. **核对 `tools/audit_media_c103.py` 中 `--nef-decoder-exe` 的调用契约**（输入参数格式、期望 stdout/输出格式、退出码与像素统计校验）。
2. **核对 `F:\qwen3.8\nikonea\ycx81-z8-qemu\qemu\nikon-he-public\` 的解码入口与 `w=5600` 兼容性**：
   - 检查 `nikon_he_decode.h`、`nikon_he_subband_config.cpp`、`nikon_he_precinct_header.cpp` 对 `5600×3728` 14-bit HE 码流的处理，记录是否与编码端 `sig_bytes=12` 一致，或需要哪一行补丁。
3. **编写 3 个全新文件**（直接落盘至 `F:\qwen3.8\nikonea\z502-c103-qemu\` 对应路径，不改动现有文件）：
   - `tools/he_nef_decode_cli.cpp`：轻量级独立 C++17 CLI（零第三方依赖，仅依赖 `nikon-he-public/*.cpp`），读取 `.NEF` 文件，解析 TIFF/Exif/SubIFD 定位 `Compression=34713` 的 HE strip 偏移与长度，调用 `nikon_he_decode` 解码为 16-bit/14-bit Bayer RAW，并按 `tools/audit_media_c103.py` 的 `--nef-decoder-exe` 契约输出 PGM/PPM/JSON（严格匹配 `audit_media_c103.py` 现有解析逻辑）。
   - `tests/test_he_nef_decode_cli.py`：纯 Python 自包含单测（使用 `tempfile.TemporaryDirectory()`，零二进制入库），验证 `tools/he_nef_decode_cli.cpp` 的源码契约、编译命令构造以及与 `tools/audit_media_c103.py` `--nef-decoder-exe` 接口的 mock 端到端对接（正例：5600×3728 非零像素分布 PASS；负例：全零/截断/尺寸不符 FAIL）。
   - `docs/evidence/M4-8f-he-decode-audit.md`（≤ 45 行）：汇总 `nikon-he-public` 对 `5600×3728` 的 `sig_bytes` 核对结果、WSL 一行编译命令，以及 `audit_media_c103.py --nef-decoder-exe` 接入说明。

## 硬约束
- 不触碰 `qemu/`、`project/roadmap.json` 或任何现有文件；零固件字节、零私密路径、零二进制文件。
- 在沙盒中运行 `python3 -m unittest discover -s tests -p test_he_nef_decode_cli.py -v` 并贴出结果。
