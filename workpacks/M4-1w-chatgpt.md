# Workpack M4-1w · ChatGPT #2：活体追踪 `0x4100C9E8`（`bit 92` 解锁入口）的门控标志实测值

## 1. 背景与目标（纯开源 QEMU TCG 只读诊断，不改 `qemu/`）

`M4-1v` 已静态锁定清零最后 1 个 `bit 92` 的注册入口：
- `0x4100C9E8`（包含 `0x4100CA88` 置 `bit5` 与 `0x4100CBA0` 置 `bit2`）仅被 **`0x40FFC198`** 与 **`0x40FFE5B0`**（函数 `0x40FFE3A8`，消息区间 `0x4190000..0x419000A`）两处调用；
- 进入注册点的关键门控是 `S=[x19+0xA58]` 中的标志字节 **`S[0x14]`、`S[0x15]`、`S[0x17]`**、`[x19+0x1E]`、一次性槽 **`0x0A03F56E00[7]`**（`0x4100C5C0`）以及延迟标志 **`[0x0A035D2F20]`**。

本工单在最新 `main` 上做一次极轻只读活体追踪，一次性确定为什么冷启动与试拍未走到 `0x4100CA88` / `0x4100CBA0`：
1. 基于 `main` 最新提交创建独立 worktree `../z502-c103-m4-1w`（分支 `m4/trace-4100c9e8-live`）。
2. 复用最新 QEMU 10.2.4 构建（不改 `qemu/`），挂极轻只读 TCG 钩子跑一次 M 档冷启动到 HUD + `half (1s) → half+full (0.5s) → release (3s)`：
   - 记录 `0x40FFC198`、`0x40FFE3A8`、`0x40FFE5B0`、`0x4100C9E8`、`0x4100C5C0` 的全部命中次数与参数；
   - 若命中 `0x4100C9E8`，记录 `x0 (obj)`、`S=[obj+0xA58]` 以及 `S[0x14]`、`S[0x15]`、`S[0x17]`、`[obj+0x1E]` 的实测字节值，以及 `[0x0A035D2F20]` 与 `0x0A03F56E00[7]`（`+0x38`）的值；
   - 若 `0x4100C9E8` 命中 `0` 次，记录 `0x40FFE3A8` 收到的全部 `w0` 消息号（判断是否缺某条 `0x419000x` 消息）以及 `0x40FFC078` 是否命中！

## 2. 严禁触碰

- 禁止修改 `qemu/`、`tools/`、`tests/`、`project/roadmap.json`、`dashboard/index.html`。
- 所有临时插件与日志仅放 `.local/m4-1w/`（不入 Git）。

## 3. 交付物与验收

- 仅新增 `docs/evidence/M4-1w-trace-4100c9e8-live.md`（≤ 50 行，明确指出阻断点在哪个函数/消息/标志）。
- 运行 `python tools/check_project.py` → `check_project: PASS` 后提交分支并回报。
