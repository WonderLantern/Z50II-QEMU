# Z50II C1.03 QEMU 执行工单（客户端 Gemini）

> **角色边界**：你作为本次任务执行者，在独立 Git 分支/worktree 中完成模块移植、硬件寄存器核对与 WSL/QEMU 实测验证。严格遵守 `AGENTS.md` 八条红线（模块化拆分、未知 MMIO 零猜测停机、不提交二进制/私有数据）。如遇疑难先核对本地 `../zf-qemu` / `../z63-qemu` / `../z8-qemu` 参考仓，必要时回报总控执行 GitHub 检索。

## 工单元数据
- **任务编号**：`M3-1`（所属阶段 `M3`：DX 实时取景（Live View）与虚拟 SD 存储）
- **指定执行者**：`GEMINI`
- **生成日期**：2026-12-23
- **当前状态**：`in_progress`

## 任务目标
移植合成 DX (5600x3728 14-bit RGGB) Bayer 生成器与实时取景帧完成链

## 技术备注与复用锚点
DX 5600×3728 14-bit RGGB 生成器和独立几何头已通过全尺寸文件及宿主单测；待接入机型并验证来宾实时取景帧完成链（含 DISP/直方图）

## 阶段验收门槛（DoD）
5600x3728 合成 Bayer 实时取景持续刷新（含 DISP/直方图）；合成 Z 镜头挂载正常；原厂菜单格式化 4 GiB 虚拟 SD 卡成功且重启可识别。

## 必读参考文件
- `AGENTS.md`（八条不可逾越红线）
- `docs/REUSE-MAP.md`（跨仓复用图谱）
- `config/upstreams.json`（含 `z63-qemu` 补丁 0058–0061 与 `z8-qemu` 最新更新）
- `config/firmware-c103.json`（C1.03 固件与 NOR 分区指纹）

## 补充输入规格
最新基线（main ef146d2 已合入 ChatGPT 的 M3-1 生成器/几何头 250e287 与 Gemini 的 M3-2 单槽 SD 6fd6bb1）：
请务必在独立 git worktree（如 ../z502-c103-m3-1b，分支 m3/dx-sensor-wiring）中开发，严禁触碰 M1-4 或 M4-1 的补丁文件（0059/0060）。

本工单目标（完成 M3-1 后半段：把 DX 5600x3728 几何真正接入 QEMU 传感器/采集通路）：
1. 阅读已合入的 qemu/hw/arm/nikon-z502-sensor-geometry.h 与 tools/make_dx_bayer.py；
2. 以模块化补丁（如 qemu/z502-dx-sensor.patch，挂入 tools/build.py）将 nikon-z502-c103 的传感器输入几何接入 nikon-z9-d980.h / nikon-z63-sensorif.h / nikon-z63-z9lab.c（仅在 machine 为 nikon-z502-c103 时使用 5600x3728 14-bit RGGB，绝不破坏 Z63/Zf 的 6048x4032 默认值）；
3. 用 tools/make_dx_bayer.py 生成测试帧，在 WSL 下重编并验证带 z9-capture=on,z9-capture-raw=... 启动 0 unmodeled MMIO、源文件长度校验与 DMA 步幅无越界，编写集成测试 tests/sensor_z502.py 并跑通 check_project.py。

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
