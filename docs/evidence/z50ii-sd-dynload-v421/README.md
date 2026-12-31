# Nikon Z50II C1.03 · Two-Pass Streaming IPU Model Loader (`WL_SD_DYNLOAD`, v4.2.1)

本目录汇总 Nikon Z50II C1.03 低内存两阶段流式模型加载器（W2-C2）与组合包（W3-B v4.2.1）的纯自研源码、18 项 Unicorn 单元测试及 4 工况离线 QEMU 校验记录，供 `expeed7-models` 主体服务 RFC 低内存扩展讨论参考。

> **验证边界声明**：本目录全部测试结果均来自离线静态审计、Unicorn 单元测试与 QEMU 模拟校验，**尚未完成真机实测**。所有文件均为纯自研源码与脱敏报告，不含任何原厂固件字节、权重文件或本机私有路径。

## 关键机制摘要（对应 RFC 低内存扩展）

1. **写入目标与内存占用**
   - 第二遍（Pass 2）直接原地覆写当前常驻 IPU DRAM 模型槽位（`PCNNP_740` `1,165,636 B`、`PCNNP_744` `1,543,726 B`、`PCNNP_754` `1,540,550 B`），仅使用固定 `16 KiB` 流式 I/O 缓冲，无需 `~1.5 MB` 整包 staging buffer。
2. **IPU 独占窗口边界**
   - **Pass 1（纯校验）**：在独占 IPU 之前完成，校验 Z8M1 64 B 头魔数/版本/头 CRC32/严格长度与流式载荷 CRC32，失败时常驻 DRAM **0 字节写入**。
   - **Pass 2（流式写入）**：进入前必须由集成层持有覆盖整个写入及故障清零周期的 IPU 停机 / DMA 独占窗口，直至写完、CRC32/EOF 复核及 `dc civac + dsb sy` 完成才释放。默认入口 fail-closed（未显式武装独占门控时返回 `-19` 且 0 字节写入）。
3. **Pass 2 中途读错 / 拔卡防污染与恢复边界**
   - 若 `written > 0` 后发生短读、I/O 报错、EOF 异常或复算 CRC32 不一致，在仍持有独占窗口期间立即将已写区间清零并 `dc civac + dsb sy`，置 `slot_invalid = 1`、`status = INVALIDATED (6)`。
   - 热重入时保留受损槽的 `slot_invalid = 1` 与 `INVALIDATED` 状态，直至下一次完整有效的 Pass 2 重载成功才解除隔离。
   - **原厂恢复边界**：当前原地覆写受损后，运行时无法在不依赖存储卡的情况下原地恢复原厂 DRAM 副本；不依赖卡的兜底方式为**冷重启相机**（由原厂冷启流程从只读 NOR 重新 DMA 搬运回 DRAM）。

## 目录清单

| 文件 | 说明 |
|---|---|
| `sd_dynload_c103.h` / `sd_dynload_c103.c` | Clean-Room 两阶段流式加载器与机内 `arena_v35` 纯整数重定位引擎源码 |
| `arena_trampolines_c103.S` | 21 处 NOR 门控跳板纯自研 AArch64 汇编（无文件时 100% 原厂透传） |
| `ARENA_TRAMPOLINE_SPEC.md` | Z8M1 头部核对、两阶段零污染流式协议、门控与 21 跳板完整规范 |
| `test_sd_dynload_unicorn.py` | 18 项 Unicorn 单元测试脚本（覆盖 Pass 1 零写入、Pass 2 故障清零隔离、热重入持续隔离、fail-closed 门控与重定位校验） |
| `unicorn_sd_dynload_report.json` | 18/18 PASS 的 Unicorn 测试原始输出报告 |
| `W2C2_SUMMARY.md` | W2-C2 离线编译红线、Unicorn 与 preflight 验收汇总 |
| `W3B_QEMU_E2E_SUMMARY.md` | W3-B v4.2.1 生产组合包 4 工况串行 QEMU 验证汇总 |
| `qemu_e2e_v421_report.sanitized.json` | 4 工况串行 QEMU 验证脱敏报告（仅脱敏本机 `/tmp` 随机目录后缀，保留全部哈希与校验结论） |
