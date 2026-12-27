# Z50II C1.03 QEMU 执行工单（DeepSeek）

> **角色边界**：你作为本次任务执行者，严格在以下有界范围内完成分析/开发与自测。严禁续写旧 C1.02 单文件 `nikon-z502-c102.c`，严禁手写伪 MCU 应答机，严禁提交任何二进制/固件文件。如遇未知硬件寄存器卡点，请明确列出地址/PC 并回报总控，由总控先通过 GitHub 检索确认后再继续。

## 工单元数据
- **任务编号**：`M1-3`（所属阶段 `M1`：真实 STM32F4 机身 MCU 联仿）
- **指定执行者**：`DEEPSEEK`
- **生成日期**：2026-12-23
- **当前状态**：`in_progress`

## 任务目标
核对 Z50II I2C 按键矩阵、模式盘、前后拨盘、快门触点与 RTC/IMU 映射

## 技术备注与复用锚点
已派发 DeepSeek：核对 Z50II I2C 按键矩阵、模式盘、前后拨盘、快门触点与 RTC/IMU 映射

## 阶段验收门槛（DoD）
不依赖任何 guest_writes 或伪应答，ex2295_010300.bi 与 EXPEED 完成双向 256B 帧握手；QMP 按键/拨盘/模式盘/快门两段触点被原厂固件正确消费。

## 必读参考文件
- `AGENTS.md`（八条不可逾越红线）
- `docs/REUSE-MAP.md`（跨仓复用图谱）
- `config/upstreams.json`（含 `z63-qemu` 补丁 0058–0061 与 `z8-qemu` 最新更新）
- `config/firmware-c103.json`（C1.03 固件与 NOR 分区指纹）

## 补充输入规格
最新基线已全部合入 main：
- M0 100% 完成（四核 RTOS + CPU3 Linux BusyBox + z63log-c103）；
- M1-1 & M1-2 100% 完成（真实 EX↔EG 双向 256B 握手在 mcu-spi-peer=1:0+4:1 下 3/3 全通，全部 6 条 mcu-wires 已闭合：B14=a3:2+E3=a3:3+D12=a4:3+G6=a4:7+F4=a3:12+D7=a3:7）。

本工单目标（M1-3）：
1. 静态+运行期核对 ex2295_010300.bi 的 I2C 按键扩展器 / GPIO 矩阵扫描表，整理 Z50II 实体按键（MENU、OK、上下左右、DISP、i、PLAY、DELETE、AF-ON、Fn1/Fn2、Picture Control、录影键）、前后拨盘、模式盘、照片/视频拨杆、快门半按/全按触点以及 RTC/IMU 映射；
2. 对照 ../zf-qemu/qemu/hw/arm/nikon-zf-matrix.h、nikon-z63-mcukeys.h 与 nikon-z63-imu.h，产出无敏感词纯规格表 .local/specs/M1-3-inputs-spec.md（供 ChatGPT 或本分支直接落地 C 映射）；
3. 如有需要可在独立分支测试 QMP mcu-keys / mcu-pins 输入，记录 z63log-c103 中按键事件被原厂固件消费的实证证据。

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
