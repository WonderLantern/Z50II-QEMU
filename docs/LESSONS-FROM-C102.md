<p align="right"><a href="LESSONS-FROM-C102.en.md">English</a> | <b>简体中文</b></p>

# 从 C1.02 QEMU 烂尾中提炼的 8 大教训与防复发守则

> 本文档总结 `z502-c102-qemu`（2026-11-04 ~ 2026-12-11，持续 38 天，最终正式验收停在 **20% / Stage B 0/5**）的核心失误。凡参与 `z502-c103-qemu` 的开发者与 AI 代理，在动代码前必须先核对本清单，禁止落入同一误区。

---

## 教训 1：手写伪 MCU 协议是无底洞 → 必须直接联仿真实 STM32F4 MCU

- **C1.02 误区**：没有挂载真实机身 MCU 镜像 `ex2295_*.bi`，而是用 `--subcpu-mcu-peer-diagnostic`、`--subcpu-mcu-post-power-replies-diagnostic` 等开关在主板 C 代码里手工猜测 256B 帧应答（`family 17/7/4/13`）、硬凑 `appc` 消息和 `GuiMsEv1` 状态字。结果排查了 76 轮运行，`GuiMsEv1` 始终不进拍摄分派态，`arming` 和 `frame-submit` 恒为 0。
- **C1.03 实证事实**：已核验 C1.03 的 `ex2295_010300.bi` 与 Z6III `ex2010_0200a0.bi` 同为 **STM32F4 Cortex-M4**（向量表前两字同为 `SP=0x20000c08`、`Reset=0x080002b5`）。同代 `z63-qemu` 和 `zf-qemu` 直接跑第 5 核 M4 后，开机握手、按键、拨盘、模式切换和实时取景自然跑通。
- **C1.03 强制方案**：M1 阶段直接移植 `nikon-z63-stm32.h` + `nikon-z63-mcu.h`，以 `-smp 4,maxcpus=5` 联仿真实 `ex2295_010300.bi`，**彻底禁止手写伪 MCU 应答机**。

## 教训 2：单文件 1.45 万行 + 双树割裂 → 必须模块化拆分并统一 Git 主干

- **C1.02 误区**：所有外设、DMA、NAND、GPIO、SPI、调试钩子全塞进 `hw/arm/nikon-z502-c102.c`（主仓 11,660 行，隔离树 `sessions/qemu-b1-pin35-36` 膨胀到 14,528 行），导致主仓 `probe_bootrom.py` 与主仓板源参数失配、合入阻力极大、任何小改动都要重编验证几百行上下文。
- **C1.03 强制方案**：全面采用 `zf-qemu` 的目录范式——公共 EXPEED 7 设备放独立头文件 `qemu/hw/arm/nikon-*.h`，Z50II C1.03 板级 `nikon-z502-c103.c` 尽量控制在 200 行以内；所有改动走标准 Git 分支/worktree，验收通过立即合并回 `main`，严禁长期养“隔离分叉树”。

## 教训 3：用 GDB 断点海排障导致 180 秒超时与时序失真 → 必须用 TCG 插件抓原厂日志

- **C1.02 误区**：在几十个高频地址上挂 GDB 断点并逐次单步，跑一次冷启动动辄 3 分钟，频繁触发 `resume-silent-on-continue` 超时、日志爆到 1.12 GB，且断点停顿本身破坏了 RTOS 定时器与中断顺序。
- **C1.03 强制方案**：在 M0 阶段就同步移植 `z63-qemu` 的 TCG 插件（`z63log`、`z63watch`、`z63ftrace`），非侵入式实时打印 RTOS 模块日志、Linux syslog 和 MCU 错误日志；GDB 仅用于极少数定点核对，禁止用 GDB 断点当主日志系统。

## 教训 4：跳过 Linux/显示/菜单直接硬顶快门链 → 必须按自然开机链顺序推进

- **C1.02 误区**：在 CPU3 Linux 尚未加载、显示管线与菜单（B-W3）为 0% 的情况下，试图用注入消息的方式直接触发 `ReleaseStateControl` 与 `frame-submit`，导致上游应用状态机（`appc`/`GuiMsEv1`）缺整层依赖，越补越歪。
- **C1.03 强制方案**：严格遵循被 `z63-qemu`/`zf-qemu` 验证过的依赖拓扑：`M0 启动(RTOS+Linux) → M1 真 MCU 联仿 → M2 显示与菜单 → M3 实时取景与 SD 卡 → M4 JPG/HE NEF 拍图 → M5 插件回归`。

## 教训 5：缺完整 NOR/SNOR_USER 导致反复猜校准参数 → 直接用 C1.03 真机全 NOR 切分

- **C1.02 误区**：早期仅靠 WPD 分段读回拼凑 NOR 片段（留有 9 处空洞），缺少完整的机身 `SNOR_USER` 校准/读出索引区，导致 `settings` 快照和传感器配置缺失，不得不在内存里硬塞 `gate-122-seed`。
- **C1.03 实证事实**：我们已拥有 C1.03 真机完整的 128 MiB NOR 备份（`nor-full-before.bin`），经实测验证：`0x0..0x160000` 为完整 `loader`，`0x160000..0x4daf975` 与 `eg2295_0103d0.bi` 逐字节一致，`0x5980000..0x8000000` 正好是完整的 `0x2680000` B（38.5 MiB）真机 `SNOR_USER`。
- **C1.03 强制方案**：通过 `tools/verify_inputs.py --extract-nor` 一次性只读提取到 `.local/inputs/`（被 `.gitignore` 忽略），彻底消除缺失校准体的盲区。

## 教训 6：堆叠 `diagnostic_only` 开关与 `guest_writes` 造成虚假进展 → 坚持零猜测停机原则

- **C1.02 误区**：累计新增超过 30 个彼此依赖/互斥的 `--*-diagnostic` 开关和 `guest_writes`，每次复跑都要背诵一长串参数模板；研发进度写到 55.8%，正式验收却始终是 20%。
- **C1.03 强制方案**：沿用 `z63-qemu` 铁律——**未建模 MMIO 一律停机并打印 PC，绝不返回凭空猜测的 0**；任何合理的功能替身（如合成镜头、合成电池）必须在源码标明 `DECLARED` 与对应固件地址依据，并控制在极少量清晰属性内。

## 教训 7：多份文档手写进度百分比 + 过度治理内耗 → 单一数据源 + 自动化看板

- **C1.02 误区**：`STATUS.md`、`HANDOFF-NEXT-AI.md`、`docs/plan.md`、各类 `FINDINGS.md` 与接力任务书反复同步长篇流水账，后期大量算力和上下文消耗在维护交接文档和双口径百分比，而不是解决技术卡点。
- **C1.03 强制方案**：`project/roadmap.json` 是唯一进度数据源；所有状态变更通过 `tools/dashboard.py set <id> <status>` 完成并自动生成可视化看板 `dashboard/index.html`；文档保持短小精悍，只记已验证事实与明确 DoD。

## 教训 8：忽视现成同代 SD 控制器资产，重复研究 `0x17820000`

- **C1.02 误区**：在阶段 C-4 长期争论 `0x17820000`/`0x17828200` 是 SDHCI 还是 UHS-II，最终 SD 模型代码仍为 0%。
- **C1.03 实证事实**：本地 `zf-qemu/qemu/hw/arm/nikon-zf-sd.h` 已经完整实现了 `0x17820000`、`0x17828000`、`0x17828200` 控制器、IOMMU 翻译与 FAT32 块后端。
- **C1.03 强制方案**：M3 直接复用 `nikon-zf-sd.h` 体系，仅按 Z50II 单 SD 槽和实际 INTID/EXS 卡检测（`0x17a00000`）做增量适配。
