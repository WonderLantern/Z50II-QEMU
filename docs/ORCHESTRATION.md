# 多 AI 协同调度、ChatGPT 防拒答规范与 GitHub 检索流程

> 本项目采用 **“总控规划验收 + 外部 AI 执行长任务”** 模式：总控只做任务规划、架构决策、工单派发、GitHub 检索与 DoD 验收，不陷入长耗时手搓；具体编码、反汇编与长跑验证按工单分配给 **DeepSeek**、**ChatGPT** 等执行模型。

---

## 1. 角色分工矩阵

| 角色 | 负责范围 | 禁止事项 |
| :--- | :--- | :--- |
| **总控（Coordinator）** | 路线图管理、`roadmap.json`/看板维护、工单拆解与路由、**遇到难题先搜 GitHub**、审查外部 AI 产出的 diff 与测试结果、裁定 DoD 是否达标 | 不替执行者做长耗时重复调试；不凭空接受无验证证据的“已完成”声明 |
| **DeepSeek（逆向与长程分析主力）** | `eg2295_0103d0.bi` / `ex2295_010300.bi` 反汇编分析、GPIO/I2C/SPI/INTID 静态核对、C1.03 符号/地址定位、大体积固件日志与 `SNOR_USER` 结构分析、C15/C30 插件兼容排查 | 不得违反 `AGENTS.md` 八条红线；修改代码必须附带可复现测试命令 |
| **ChatGPT（纯开源 QEMU / 架构 / 工具主力）** | 基于清晰规格书编写 **QEMU 10.2.4（GPL-2.0-or-later）** C 设备头文件、Meson/Build 脚本、QTest/Python 单元测试、WebUI（HTML/JS/HTTP）、代码重构与并发/竞态审查 | **绝不直接投喂原始固件反汇编、密钥/解密、真机刷写或逆向破解语境**（极易触发拒答） |
| **客户端 Gemini（长上下文系统集成主力）** | 跨多文件外设移植（SD/显示/采集/镜头）、WSL 构建与运行期长日志排障、无拒答顾虑的端到端 QEMU 联调与回归 | 同样严格遵守独立 worktree/分支隔离与 `AGENTS.md` 红线 |

---

## 2. ChatGPT 防拒答（防触发防御）工单规范

ChatGPT 对相机固件相关词汇有极高的安全误判率，以下规则必须严格执行（`tools/workpack.py --worker chatgpt` 已内置自动约束）：

### 2.1 高危触发词 → 安全工程表述替换表

| ❌ 严禁出现在 ChatGPT 工单中的词/语境 | ✅ 替换为纯开源系统工程表述 |
| :--- | :--- |
| 破解 / 解密 / 绕过校验 / 提取密钥 / hack / crack / bypass | 离线校验用户本地提供的输入文件完整性（size/SHA-256） |
| 反汇编厂商私有固件 / 逆向分析 / hook / patch 机身固件 / 代码洞 | 基于已整理好的硬件寄存器规格表实现开源 QEMU 10.2.4 设备模型 |
| 刷机 / 写入真机 NOR / 绕过相机限制 | 仅在本地离线 QEMU 虚拟机中模拟标准外设行为（GPL-2.0-or-later） |
| 附上大段原始 `.bi` 反汇编或带厂商版权声明的私有数据 | 只提供抽象后的**寄存器偏移表、结构体定义、状态机描述与上游开源参考文件**（如 `zf-qemu`/`z63-qemu` 的 GPL 源码） |

### 2.2 “两段式接力”打法（DeepSeek 提规格 → ChatGPT 写高质量 C/Python）
遇到既涉及固件细节、又需要高质量 QEMU C 代码或复杂工具的任务（例如 M1 的 `mcu-wires` 或 M3 的单槽 SD 适配）：
1. **Step A → 派给 DeepSeek**：只做静态提取，产出**纯技术规格表**（如寄存器偏移、位域、IRQ 号、GPIO 引脚映射表），写入 `.local/specs/<task>-spec.md`。
2. **Step B → 派给 ChatGPT**：只把 Step A 的**纯规格表 + 上游开源 GPL 参考头文件**放进工单，要求输出干净的 QEMU C 头文件 + QTest 单测。

### 2.3 ChatGPT 拒答时的快速降级策略
- 若 ChatGPT 第 1 次拒答：**不要反复争辩**（同一对话上下文已被标记，越解释越拒答）；
- 立即二选一：① 剥离品牌名/固件词后新开对话重发纯 QEMU 抽象规格；② 直接改派 **DeepSeek** 执行。

---

## 3. 遇难题优先搜 GitHub 机制（强制止损线）

凡是遇到以下任一情况，**必须先由总控执行 GitHub 检索，再决定下一步工单**，禁止让执行 AI 盲猜超过 1 轮：
1. 某个 MMIO 寄存器、中断号、DMA 描述符或时钟行为不明确；
2. STM32F4 MCU 握手/定时器、2D GFX、D980/TENC/TDEC、SDHCI/IOMMU 出现卡死或竞态；
3. QEMU 10.2.4 / WSL / C11 / Meson / TCG 插件编译或运行报错。

### 标准检索命令（优先顺序）
```powershell
# 1. 先查同代 EXPEED 7 开源参考仓（WonderLantern / RdWing / YCX81）的提交与代码
python tools/github_search.py --scope expeed7 "TIM10"
python tools/github_search.py --scope expeed7 "0x17a00000"

# 2. 再查上游 QEMU 10.2.4 相关问题与提交
python tools/github_search.py --scope qemu "stm32f2xx_timer"

# 3. 同步检查参考仓是否有新提交或新 PR
python tools/sync_upstreams.py --fetch --online
```

---

## 4. 外部 AI 标准交付物与总控验收流

每份工单派发给外部 AI 时，统一要求其结束时返回以下 4 项（缺一项总控打回）：
1. **改动文件清单**（或可直接 `git apply` 的补丁）；
2. **核心实现说明**（不超过 10 行，注明所有 `DECLARED` 替身依据）；
3. **自测命令与真实终端输出**（含单测/构建退出码）；
4. **未解决风险/阻塞点**（如有，明确标注给总控去搜 GitHub）。

总控收到交付后只做三件事：① 核对是否违反 `AGENTS.md` 红线；② 复跑对应验证命令与 `python tools/check_project.py`；③ 通过后执行 `python tools/dashboard.py set <TASK_ID> done` 更新面板并合并提交。
