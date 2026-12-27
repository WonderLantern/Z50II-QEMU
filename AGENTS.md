# AGENTS.md — Nikon Z50II C1.03 QEMU 工程纪律

> 本文件只写**硬性红线与工作流**（保持精简、可执行）。背景教训见 `docs/LESSONS-FROM-C102.md`，复用清单见 `docs/REUSE-MAP.md`，多 AI 调度与 ChatGPT 防拒答规范见 `docs/ORCHESTRATION.md`，单一进度数据源为 `project/roadmap.json`。

## 0. 角色分工（总控 vs 外部执行 AI）

- **总控 AI（本会话）**：只负责任务规划、架构判断、工单拆解与路由、**遇阻先搜 GitHub**、审查交付物与验收 DoD、维护进度面板；不做长耗时手搓。
- **DeepSeek**：主攻固件静态反汇编、GPIO/I2C/SPI/INTID 核对、长日志分析、C1.03 符号/插件兼容定位。
- **ChatGPT**：主攻纯开源 QEMU 10.2.4（GPL-2.0）设备建模、构建脚本、QTest/Python 单测与 WebUI；**严禁向其投喂原始固件反汇编/破解/刷机语境**，统一经 `python tools/workpack.py <TASK_ID> --worker chatgpt` 生成脱敏工单。
- **遇难先搜 GitHub**：任何卡点先跑 `python tools/github_search.py` 或 `tools/sync_upstreams.py --fetch --online`，禁止让执行 AI 盲猜。

## 1. 八条不可逾越的红线（防 C1.02 烂尾复发）

1. **严禁续写 C1.02 单文件代码**：不得从 `z502-c102-qemu/hw/arm/nikon-z502-c102.c` 拷贝大段补丁；所有新外设必须按 `zf-qemu` / `z63-qemu` 风格拆分为独立头文件（`qemu/hw/arm/nikon-z502-*.h`），板级入口 `nikon-z502-c103.c` 保持精简。
2. **严禁手写伪 MCU 协议替代真实固件**：Z50II C1.03 `ex2295_010300.bi` 为标准 STM32F4 Cortex-M4 镜像，必须直接挂载真实 MCU 联仿（`-smp 4,maxcpus=5`），禁止堆叠 `--subcpu-mcu-peer-diagnostic` 类手搓应答机。
3. **严禁使用 `guest_writes` 或伪寄存器补丁冒充阶段验收**：可以临时记录未知 MMIO 边界，但未知 MMIO 默认停机并打印 PC（`DECLARED` 替代值必须显式注释源码依据，绝不静默返回 0）。
4. **严禁依赖重型 GDB 断点海排障**：优先移植并使用 TCG 插件（`z63log` / `z63watch` / `z63ftrace`）获取固件原厂日志与调用栈，仅在定点核对寄存器时短时使用 GDB。
5. **严禁主仓与隔离树长期割裂**：所有有效变更通过 Git 分支/worktree 开发，验证通过即合并回 `main`；每次里程碑变更必须跑 `python tools/check_project.py`。
6. **严禁提交任何私有数据与二进制**：固件（`.bi`/`.bin`）、完整 NOR、`snor_user.bin`、卡镜像、密钥、运行日志一律留在 `.local/`（已被 `.gitignore` 忽略），绝不进 Git 历史。
7. **严禁多头维护手写进度数字**：唯一进度源是 `project/roadmap.json`；变更任务状态统一用 `python tools/dashboard.py set <task_id> <status>`（自动同步刷新 `dashboard/index.html`），禁止在多个 Markdown 文件里手工拼凑矛盾的完成百分比。
8. **严禁未完成前置闭环就跨阶段硬冲**：严格按 `M0 → M1 → M2 → M3 → M4 → M5 (→ M6)` 推进；每个阶段必须满足 `project/roadmap.json` 中定义的硬性 DoD 才允许标记 `done`。

## 2. 标准工作流

1. **开工前先看面板与自检**：
   - `python tools/dashboard.py` — 查看总进度、各阶段进度条与当前阻塞项
   - `python tools/verify_inputs.py --config .local/config.json` — 确认本地固件与切分文件就绪
2. **开发与提交规范**：
   - 功能开发开分支：`git checkout -b m0/boot-bringup`（或 `git worktree add`）
   - Commit 格式：`[M1] wire ex2295 GPIO/SPI lines for Z50II C1.03`
   - 每次完成一个原子任务：运行测试 → 更新 `roadmap.json` → 导出面板 → `python tools/check_project.py` → 提交。
3. **真机安全边界**：
   - 本仓库只做离线与 QEMU 仿真，不执行真机刷写、不写 NOR/NAND、不探测未知私有 PTP/SAPP 命令。

## 3. 文件职责速查

- `config/firmware-c103.json` — C1.03 固件固定指纹与 NOR 分区表（不可随意修改）
- `project/roadmap.json` — M0–M6 里程碑、任务、DoD、风险与避坑清单（SSOT）
- `tools/verify_inputs.py` — 固件校验 + 从 128 MiB NOR 只读提取 `loader` 与 `snor_user`
- `tools/dashboard.py` — CLI 进度条 + 本地 Web 看板 + 导出静态 `dashboard/index.html`
- `tools/workpack.py` — 按任务一键生成 DeepSeek / ChatGPT（防拒答脱敏）执行工单
- `tools/github_search.py` — 遇难题优先检索 EXPEED 7 / QEMU GitHub 提交与议题
- `tools/sync_upstreams.py` — 检查与快进同步上游参考仓库
- `tools/check_project.py` — 项目结构、Git 清洁度、防泄密与测试守卫
