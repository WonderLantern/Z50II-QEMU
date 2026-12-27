# Z50II C1.03 QEMU 执行工单（DeepSeek）

> **角色边界**：你作为本次任务执行者，严格在以下有界范围内完成分析/开发与自测。严禁续写旧 C1.02 单文件 `nikon-z502-c102.c`，严禁手写伪 MCU 应答机，严禁提交任何二进制/固件文件。如遇未知硬件寄存器卡点，请明确列出地址/PC 并回报总控，由总控先通过 GitHub 检索确认后再继续。

## 工单元数据
- **任务编号**：`M0-6`（所属阶段 `M0`：前期准备、建仓与纯净启动骨架）
- **指定执行者**：`DEEPSEEK`
- **生成日期**：2026-12-23
- **当前状态**：`in_progress`

## 任务目标
打通 C1.03 EG+Loader+SNOR_USER+NAND/Linux 四核冷启动并移植 z63log 插件

## 技术备注与复用锚点
已派发 DeepSeek：C1.03 四核+NAND/Linux 启动、z63log 移植，顺带运行期闭合 M1-1 剩余 2 条线

## 阶段验收门槛（DoD）
固件/NOR 校验切分工具通过；WSL 一键构建 nikon-z502-c103；4 核 RTOS+Linux 无未建模停机启动；z63log 可输出原厂日志。

## 必读参考文件
- `AGENTS.md`（八条不可逾越红线）
- `docs/REUSE-MAP.md`（跨仓复用图谱）
- `config/upstreams.json`（含 `z63-qemu` 补丁 0058–0061 与 `z8-qemu` 最新更新）
- `config/firmware-c103.json`（C1.03 固件与 NOR 分区指纹）

## 补充输入规格
前置条件已就绪：
- M0-5 已合入 main (6ae99e3)，WSL 构建产物在 .local/build/qemu-system-aarch64；
- 切分好的 loader 与 SNOR_USER 在 .local/inputs/；
- 参考工具：../z63-qemu/z63-tools/nand_provision.py、li_debug_console.py、plugins/z63log.c。

本次工单具体子目标（按序推进）：
1. 用 ../z63-qemu/z63-tools/nand_provision.py 思路为 C1.03 灌装 .local/inputs/nand.img（加载 li2295_0103d0.bi），跑通 4 核 A53 冷启动（CPU0-2 RTOS + CPU3 Linux 串口有输出），记录遇到的任何未建模 MMIO（遵循零猜测停机原则）；
2. 移植 z63log.c 为 C1.03 版本，定位并绑定 C1.03 EG/LI/EX 原厂日志函数地址，产出可复现的日志捕获命令；
3. 顺带在运行时确认 M1-1 留下的 2 个未闭环项（避免继续盲猜静态 BSS）：(a) capture-sync 2 条 MCU 端引脚（候选 F4 vs G8 与 D7）；(b) EG SIO 实例号确认 mcu-spi-peer（候选 1:0）。

## 防踩坑硬性护栏（源自 C1.02 复盘）
- **G1 (拒绝单文件大泥球)**: 严格按 zf-qemu / z63-qemu 拆分 qemu/hw/arm/nikon-z502-*.h，板级文件 <200 行
- **G2 (真 STM32F4 MCU 联仿)**: 直接挂载 ex2295_010300.bi (-smp 4,maxcpus=5) 跑真实 Cortex-M4 固件
- **G3 (TCG 插件日志替代 GDB 断点海)**: 优先移植 z63log / z63watch / z63ftrace 直接采集原厂日志与调用栈
- **G4 (未知 MMIO 零猜测停机)**: 未建模 MMIO 一律停机打印 PC；所有 DECLARED 替身必须标注固件地址依据
- **G5 (完整 128 MiB NOR 与真实 SNOR_USER)**: 直接从真机 nor-full-before.bin 只读切分完整 loader 与 0x2680000B SNOR_USER 到 .local/
- **G6 (单一数据源进度与零私密入库)**: project/roadmap.json 为唯一进度源；check_project.py 强制拦截二进制泄密与漂移

## 遇阻止损规则（先搜 GitHub）
若单点分析或调试卡住超过 1 轮，禁止硬猜或堆砌临时开关；请输出卡点地址/错误日志交回总控，由总控先运行 `python tools/github_search.py` 检索同代仓库与上游 QEMU。

## 交付清单（交回总控验收）
1. 修改/新增文件清单（或 `git diff`）；
2. 核心结论/规格表（<=15 行，如有供 ChatGPT 接力的纯规格请单独输出为无敏感词技术表）；
3. 本地验证/单测命令及真实输出；
4. 剩余风险与建议的下一步工单。
