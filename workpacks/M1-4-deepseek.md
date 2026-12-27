# Z50II C1.03 QEMU 执行工单（DeepSeek）

> **角色边界**：你作为本次任务执行者，严格在以下有界范围内完成分析/开发与自测。严禁续写旧 C1.02 单文件 `nikon-z502-c102.c`，严禁手写伪 MCU 应答机，严禁提交任何二进制/固件文件。如遇未知硬件寄存器卡点，请明确列出地址/PC 并回报总控，由总控先通过 GitHub 检索确认后再继续。

## 工单元数据
- **任务编号**：`M1-4`（所属阶段 `M1`：真实 STM32F4 机身 MCU 联仿）
- **指定执行者**：`DEEPSEEK`
- **生成日期**：2026-12-23
- **当前状态**：`in_progress`

## 任务目标
验证 QMP 按键与半按/全按输入使相机自然进入拍摄就绪态

## 技术备注与复用锚点
已派发 DeepSeek：查清并消除开机错误页(请按快门释放按钮重置)+闭合I2C1/29开关映射与QMP按键消费

## 阶段验收门槛（DoD）
不依赖任何 guest_writes 或伪应答，ex2295_010300.bi 与 EXPEED 完成双向 256B 帧握手；QMP 按键/拨盘/模式盘/快门两段触点被原厂固件正确消费。

## 必读参考文件
- `AGENTS.md`（八条不可逾越红线）
- `docs/REUSE-MAP.md`（跨仓复用图谱）
- `config/upstreams.json`（含 `z63-qemu` 补丁 0058–0061 与 `z8-qemu` 最新更新）
- `config/firmware-c103.json`（C1.03 固件与 NOR 分区指纹）

## 补充输入规格
最新基线（main 已合入 M2-1 f4bcf1c 与 M1-3）：
- 冷启动已可稳定渲染 720x480 原厂界面，当前显示中文错误页「请按快门释放按钮重置」（0 unmodeled MMIO），日志见 SIO 5 等待对端时钟（PC 0xffff00000045a15c）；
- M1-3 已定位 66 行开关表（0x0804F630，29 行 enabled）、10 直连 GPIO、D1/D2 拨盘、9 段模式盘与 I2C1（0x40005400，4 个 device 对象），并发现 t=2.4s 时 4 个开关状态字全 0（全按下默认态）。

本工单目标（在独立 worktree/分支 m1/inputs-and-clear-err 中推进，勿与 M3-2/M3-1 冲突）：
1. 诊断开机错误页「请按快门释放按钮重置」的精确根因（三线并查）：
   (a) 检查 .local/inputs/snor_user.bin 是否含保存的故障记录（参考 ../z63-qemu/z63-tools/snor_user_clear_error.py 的 4d000000 04000000 项）；
   (b) 用 z63log-c103 抓开机错误码（参考 z63 caution 0xbe / 0x3a），核对是否与 SIO 5 或 MCU 4 个开关字全 0（快门/电源/按键默认按下）有关；
2. 补齐 I2C1 4 个从机地址与 29 个 state byte（0x20013E48..0x20013E8B）到实体按键名（至少覆盖 MENU、OK、上下左右、DISP、i、PLAY、DELETE、半按/全按）的映射，让空闲态开关读出正确释放态；
3. 跑通 QMP mcu-keys / mcu-pins 输入验证，确认消除错误页进入正常取景/菜单就绪态且按键被原厂固件真实消费。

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
