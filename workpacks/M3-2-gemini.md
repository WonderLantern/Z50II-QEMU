# Z50II C1.03 QEMU 执行工单（客户端 Gemini）

> **角色边界**：你作为本次任务执行者，在独立 Git 分支/worktree 中完成模块移植、硬件寄存器核对与 WSL/QEMU 实测验证。严格遵守 `AGENTS.md` 八条红线（模块化拆分、未知 MMIO 零猜测停机、不提交二进制/私有数据）。如遇疑难先核对本地 `../zf-qemu` / `../z63-qemu` / `../z8-qemu` 参考仓，必要时回报总控执行 GitHub 检索。

## 工单元数据
- **任务编号**：`M3-2`（所属阶段 `M3`：DX 实时取景（Live View）与虚拟 SD 存储）
- **指定执行者**：`GEMINI`
- **生成日期**：2026-12-23
- **当前状态**：`in_progress`

## 任务目标
移植 nikon-zf-sd.h（0x17820000/0x17828200）适配 Z50II 单 SD 槽与 EXS 卡检测

## 技术备注与复用锚点
已派发客户端 Gemini：移植 nikon-zf-sd.h 单槽 SD 控制器(0x17820000/0x17828200)与 EXS 0x17a00000 卡检测

## 阶段验收门槛（DoD）
5600x3728 合成 Bayer 实时取景持续刷新（含 DISP/直方图）；合成 Z 镜头挂载正常；原厂菜单格式化 4 GiB 虚拟 SD 卡成功且重启可识别。

## 必读参考文件
- `AGENTS.md`（八条不可逾越红线）
- `docs/REUSE-MAP.md`（跨仓复用图谱）
- `config/upstreams.json`（含 `z63-qemu` 补丁 0058–0061 与 `z8-qemu` 最新更新）
- `config/firmware-c103.json`（C1.03 固件与 NOR 分区指纹）

## 补充输入规格
最新基线（main 已合入 M2-1 f4bcf1c，M0 100% 完成，M1-1/2/3 完成，M2-1 完成）：
- 本工单与 DeepSeek(M1-4 按键/错误页) 和 ChatGPT(M3-1 DX Bayer 生成器) 三线并行；请务必在独立 git worktree（如 ../z502-c103-m3-2，分支 m3/single-sd-slot）中开发，严禁修改 M1/M2 相关文件，避免冲突！

本工单目标（M3-2 单槽 SD 存储控制器）：
1. 静态核对 C1.03 eg2295_0103d0.bi 中 0x17820000 / 0x17828000 / 0x17828200 SD 控制器注册的中断号（对照 ../zf-qemu/qemu/hw/arm/nikon-zf-sd.h 的 ZF_SD_MAIN_IRQ=132, ZF_SD_SECOND_IRQ=135）以及 0x17a00000 / 0x17a00044 EXS 卡检测寄存器（参考 ../z8-qemu 最新提交 d50b07d 的 exs-trace 及 C1.02 笔记）；
2. 在模块化头文件/补丁中为 nikon-z502-c103 启用单槽 SD 卡支持（禁用 Zf 的第二卡槽，复用 nikon-zf-sd.h 的 IOMMU/ADMA/FAT32 块后端，确保支持独立 4 GiB FAT32 镜像或 qcow2 overlay）；
3. WSL 全量构建（tools/build.py --source ../qemu-10.2.4 --subprojects /home/a/z63-qemu-work/subprojects --jobs 12），编写/运行 SD 卡初始化与卡检测测试（验证挂载空 FAT32 卡镜像启动 0 unmodeled MMIO、卡检测位正确上报），跑通 check_project.py。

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
