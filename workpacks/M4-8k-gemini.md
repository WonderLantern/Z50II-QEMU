# M4-8k (Gemini · 纯 Python 构建辅助与单测)：`he_nef_decode_cli` 一键补丁编译脚本（适配 Z50II `w=5600`）

## 背景（基于 `main@eefedf5`）
- `M4-8f` 已交付 `tools/he_nef_decode_cli.cpp`，并发现 `../ycx81-z8-qemu/qemu/nikon-he-public/nikon_he_precinct_header.cpp:96` 对 Z50II `w=5600` 存在 `sig_bytes` off-by-1（LB 0/1/3 应为 12 字节而非 `compute_f20(2800)=11`）。
- 为不污染外部参考仓 `ycx81-z8-qemu`，需要一个干净的构建脚本在临时/本地 `.local/` 目录自动复制 `nikon-he-public`、原地修补 `lb_sig_bytes` 计算、并用 `g++ -std=c++17` 编译出可直接喂给 `tools/audit_media_c103.py --nef-decoder-exe` 的可执行文件。

## 任务目标（纯新建 2 个文件，直接落盘至 `F:\qwen3.8\nikonea\z502-c103-qemu\`，不改动现有文件、不运行本机 git/wsl）
1. `tools/build_he_decoder.py`：
   - 支持 `--he-public-dir <path>`（默认 `../ycx81-z8-qemu/qemu/nikon-he-public`）、`--out <exe_path>`（默认 `.local/bin/he_nef_decode_cli`）、`--cxx <compiler>`（默认 `g++`）、`--dry-run`、`--stage-only <dir>`。
   - 自动将 `nikon-he-public` 源码复制到临时/staging 目录，精准修补 `nikon_he_precinct_header.cpp` 中 `lb_sig_bytes`（按各 LB 子带 `ceil(sum(ceil(ng/8))/8)` 计算，确保 Z50II `w=5600` 时 LB 0/1/3 = 12、LB 2/4/5/6/7 = 11，且保持其他宽度如 Z8/Z6III/Zf 行为不变），并校验修补幂等性；
   - 构造并执行 `g++ -std=c++17 -O2 -Wall -Wextra` 编译命令（`--dry-run` 仅打印命令与校验结果不调用编译器）。
2. `tests/test_build_he_decoder.py`（基于 `tempfile.TemporaryDirectory()`，≥ 8 项单测，零二进制入库）：
   - 覆盖 staging 复制与 `nikon_he_precinct_header.cpp` 精准补丁应用（验证不修改源目录）、修补后对 `w=5600` 数学公式正确性、缺失源目录判负、未知格式文件判负、`--dry-run` 命令行拼装校验、以及幂等性校验。
3. 在沙盒运行 `python3 -m unittest discover -s tests -p test_build_he_decoder.py -v` 全绿后汇报结果。
