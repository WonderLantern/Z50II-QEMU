# M1-2 · Z50II C1.03 开机握手

## 结论与适用范围

在 QEMU 10.2.4 的 `nikon-z502-c103` 机型中，使用已校验的 C1.03 EX、EG、loader 和 SNOR_USER，显式指定 `mcu-spi-peer=1:0+4:1` 可观察到双向 256 字节开机帧。每次传输为 128 个 16 位字，握手请求和响应的正文均为 28 字节。此结论只适用于本次仿真配置。

| 方向 | 运行时观测 | 检查 |
| --- | --- | --- |
| EG → EX | serial 0 → SPI1，family 1、route 1、kind 1 | PB14 就绪，随后 PD12 应答 |
| EX → EG | SPI4 → serial 1，family 1、route 1、kind 2 | PE3 就绪，响应后 EXPEED port 4 bit 7 拉高 PG6 |

测试核对所有非空帧的长度、分片编号和校验和，要求观察到同一次启动内有序的请求、响应和 PG6 上升沿。只看到时钟信号、CPU 指令、单向传输或回放日志都不能通过。自动测试不接入 NAND 或卡镜像，不修改客户机内存。M0-6 的 Linux 冷启动与日志、M1-3/4 的按键和拨盘验收独立进行。

## 实现与证据

- 参考 WonderLantern/z63-qemu 的 `8ea5a0b` 补丁 0058（71031123，GPL-2.0-or-later），适配本地 Zf 参考树 `e673d38`。保留 50 MHz MCU 和定时器时钟、TIM10 比较中断的 1 ms 下限、快门捕获使能条件及 150c 帧结束逻辑。时钟参数来自模型，未在实机测量。
- 使用 QEMU 10.2.4 的 ARMv7M `SYSRESETREQ` 输出。NVIC 校验 AIRCR 的 VECTKEY 后，复位工作排到 M4 执行，重置 MCU 模型、NVIC、SysTick 与 M4 核，保留 SPI、TIM、USART 和 A53 侧状态。合成 Thumb 测试分别发送无效和有效请求，要求只有后者触发一次 CPU4 局部复位，且无整机 RESET 事件。该测试不参与帧握手判定。
- 默认连线仅限 [M1-1](M1-1-mcu-wires.md) 的四条核心线。SPI 配对和拍摄同步线均可覆盖，拍摄同步线未验证。未引入 0058 的合成保活帧或机型专用故障记录读取逻辑。宿主只记录传输元数据，未加入协议应答。
- `qemu/z502-top.patch` 单独列出早期启动所需的 TOP 配置字。C1.03 在 PC `0x411510fc`、`0x41151104` 读写 `0x0d150260`，在 `0x41151134/138/13c` 写入 `0x0d150158/15c/160`。沿用 Zf 和 ZR 参考代码的配置字存储行为，不生成完成或锁定状态。其他未建模访问仍输出 PC 并停机。并行 M0-6 分支如已处理这些字，合并时需核对重复项。

## 复现

在独立工作树根目录运行，使用本地 `.local/config.json` 及已切分输入。每次握手测试创建新的 QEMU 进程。

```powershell
python tools/verify_inputs.py --config .local/config.json
wsl.exe --exec python3 tools/build.py --source ../qemu-10.2.4 --subprojects <SUBPROJECTS_DIR> --jobs 12
wsl.exe --exec python3 tests/smoke_z502.py --count
wsl.exe --exec python3 tests/reset_z502.py
wsl.exe --exec python3 tests/handshake_z502.py --spi-peer '1:0+4:1' --seconds 3
# 反例，只接 SPI1。验收脚本预期返回 1。
wsl.exe --exec python3 tests/handshake_z502.py --spi-peer '1:0' --seconds 3
python tools/check_project.py
```

帧数量会随宿主调度变化。测试中的 TIM10 限频提示由运行期定时器输出，表示比较中断已按模型限制到每 1,000,000 ns 最多一次。

## 2026-12-23 验收记录

独立工作树基线 `f64e03d`，WSL Ubuntu，QEMU `3e0bcba1ca7d`，Zf `e673d38`。启用 TCG 插件及 `-Werror`。全量编译 1,996 步，编译器告警和错误均为零。下表中每次观测窗口均为 3 秒，计数包含开机请求和响应之后的其他有效传输。

| SPI 配对 | EG → EX 帧 | EX → EG 帧 | QEMU 退出码 | 测试退出码 |
|---|---:|---:|---:|---:|
| `1:0+4:1` 第一次 | 59 | 687 | 0 | 0 |
| `1:0+4:1` 第二次 | 59 | 666 | 0 | 0 |
| `1:0+4:1` 第三次 | 55 | 677 | 0 | 0 |
| `1:0` 单通道对照 | 4 | 0 | 0 | 1 |

关键输出摘录如下。输入校验、构建、冒烟、局部复位及项目自检均退出 0。

```text
Overall: PASS
[1996/1996] Linking target qemu-system-aarch64
QEMU emulator version 10.2.4
qemu-img version 10.2.4
nikon-z502-c103      Nikon Z50II C1.03 EXPEED 7 (experimental)
TCG instructions per CPU: {0: 168500, 1: 0, 2: 0, 3: 0, 4: 95899}
Ran 4 tests in 1.856s
OK
test_aircr (__main__.TestLocalReset.test_aircr) ... ok
QEMU exit=0, native 256-byte frames={'EG->EX': 59, 'EX->EG': 687}
PASS request 1:0 -> reply 4:1 -> PG6 high, PB14/PE3/PD12 observed
QEMU exit=0, native 256-byte frames={'EG->EX': 4, 'EX->EG': 0}
missing boot evidence: PG6, reply
check_project: PASS
```

短时 TCG 计数来自独立的 20 ms 冒烟测试。它不用于判断握手、Linux 引导或整机稳定性。合成复位测试只使用自建向量表和 Thumb 指令验证异常路径，握手测试始终加载原始 EX 文件。
