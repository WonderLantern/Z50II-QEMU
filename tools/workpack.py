#!/usr/bin/env python3
"""Generate self-contained, worker-tailored work packages (DeepSeek / ChatGPT) from roadmap.json."""

from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ROADMAP = REPO_ROOT / "project" / "roadmap.json"
DEFAULT_OUT_DIR = REPO_ROOT / "workpacks"

CHATGPT_PREAMBLE = """# Open-Source QEMU 10.2.4 Device/Tooling Engineering Task

> **Context & License**: This is an open-source, clean-room hardware emulation and testing engineering task built on official **QEMU 10.2.4** (GPL-2.0-or-later) and public open-source ARM/STM32 emulation patterns. No proprietary binaries, keys, decryption, or physical hardware modification are involved. All inputs are user-supplied locally and verified purely by file size/checksum or synthetic test fixtures.
>
> **Engineering Style**: Write clean, modular, warning-free C/Python code following QEMU 10.2.4 conventions, include automated unit tests, and keep changes minimal and well-structured.
"""

DEEPSEEK_PREAMBLE = """# Z50II C1.03 QEMU 执行工单（DeepSeek）

> **角色边界**：你作为本次任务执行者，严格在以下有界范围内完成分析/开发与自测。严禁续写旧 C1.02 单文件 `nikon-z502-c102.c`，严禁手写伪 MCU 应答机，严禁提交任何二进制/固件文件。如遇未知硬件寄存器卡点，请明确列出地址/PC 并回报总控，由总控先通过 GitHub 检索确认后再继续。
"""

GEMINI_PREAMBLE = """# Z50II C1.03 QEMU 执行工单（客户端 Gemini）

> **角色边界**：你作为本次任务执行者，在独立 Git 分支/worktree 中完成模块移植、硬件寄存器核对与 WSL/QEMU 实测验证。严格遵守 `AGENTS.md` 八条红线（模块化拆分、未知 MMIO 零猜测停机、不提交二进制/私有数据）。如遇疑难先核对本地 `../zf-qemu` / `../z63-qemu` / `../z8-qemu` 参考仓，必要时回报总控执行 GitHub 检索。
"""


def find_task(data: dict[str, Any], task_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    for m in data["milestones"]:
        for t in m["tasks"]:
            if t["id"].upper() == task_id.upper():
                return m, t
    raise KeyError(f"Task ID not found: {task_id}")


def render_workpack(
    data: dict[str, Any],
    task_id: str,
    worker: str | None = None,
    extra_context: str = "",
) -> tuple[str, str]:
    milestone, task = find_task(data, task_id)
    chosen = (worker or task.get("recommended_worker") or "deepseek").lower()
    if chosen not in ("chatgpt", "deepseek", "gemini", "any"):
        raise ValueError(f"Unsupported worker: {chosen}")

    today = dt.date.today().isoformat()
    guards = "\n".join(
        f"- **{g['id']} ({g['title']})**: {g['c103_rule']}" for g in data.get("pitfall_guards", [])
    )

    if chosen == "chatgpt":
        header = CHATGPT_PREAMBLE
        task_block = f"""## Task Metadata
- **Task ID**: `{task['id']}` (Milestone `{milestone['id']}`: {milestone['name']})
- **Assigned Worker**: `ChatGPT` (Clean-Room QEMU / Tooling Track)
- **Generated**: {today}
- **Current Status**: `{task['status']}`

## Objective
{task['title']}

## Technical Notes & Scope
{task.get('notes', 'Follow the milestone architecture and keep implementation modular.')}

## Milestone Definition of Done (DoD)
{milestone['dod']}

## Reference Open-Source Codebases (GPL-2.0-or-later, Local)
- Official QEMU 10.2.4 tree (`../qemu-10.2.4`)
- Modular EXPEED 7 open-source references (`../zf-qemu`, `../z63-qemu`, `../z8-qemu`)
- See `docs/REUSE-MAP.md` and `config/upstreams.json` for exact reusable headers/patches.
"""
        if extra_context.strip():
            task_block += f"\n## Additional Specification\n{extra_context.strip()}\n"
        footer = f"""
## Mandatory Engineering Constraints
{guards}

## Before Guessing: GitHub-First Rule
If you hit any QEMU 10.2.4 API mismatch, device-model timing issue, or peripheral quirk, stop and list the exact symbol/error so the coordinator can run `python tools/github_search.py` against upstream QEMU and reference repos before guessing.

## Required Deliverables (Return to Coordinator)
1. Exact list of created/modified files (or unified `git diff`).
2. Short design summary (<=10 lines), explicitly marking any synthetic/placeholder behavior.
3. Reproducible build/test commands and their actual outputs.
4. Any open blockers or questions for coordinator review.
"""
    else:
        header = GEMINI_PREAMBLE if chosen == "gemini" else DEEPSEEK_PREAMBLE
        task_block = f"""## 工单元数据
- **任务编号**：`{task['id']}`（所属阶段 `{milestone['id']}`：{milestone['name']}）
- **指定执行者**：`{chosen.upper()}`
- **生成日期**：{today}
- **当前状态**：`{task['status']}`

## 任务目标
{task['title']}

## 技术备注与复用锚点
{task.get('notes', '按 docs/REUSE-MAP.md 复用同代开源模块，严禁重复造轮子。')}

## 阶段验收门槛（DoD）
{milestone['dod']}

## 必读参考文件
- `AGENTS.md`（八条不可逾越红线）
- `docs/REUSE-MAP.md`（跨仓复用图谱）
- `config/upstreams.json`（含 `z63-qemu` 补丁 0058–0061 与 `z8-qemu` 最新更新）
- `config/firmware-c103.json`（C1.03 固件与 NOR 分区指纹）
"""
        if extra_context.strip():
            task_block += f"\n## 补充输入规格\n{extra_context.strip()}\n"
        footer = f"""
## 防踩坑硬性护栏（源自 C1.02 复盘）
{guards}

## 遇阻止损规则（先搜 GitHub）
若单点分析或调试卡住超过 1 轮，禁止硬猜或堆砌临时开关；请输出卡点地址/错误日志交回总控，由总控先运行 `python tools/github_search.py` 检索同代仓库与上游 QEMU。

## 交付清单（交回总控验收）
1. 修改/新增文件清单（或 `git diff`）；
2. 核心结论/规格表（<=15 行，如有供 ChatGPT 接力的纯规格请单独输出为无敏感词技术表）；
3. 本地验证/单测命令及真实输出；
4. 剩余风险与建议的下一步工单。
"""

    return chosen, header + "\n" + task_block + footer


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate AI worker workpack from roadmap.json.")
    parser.add_argument("task_id", help="Task ID, e.g. M0-5 or M1-1")
    parser.add_argument("--roadmap", type=Path, default=DEFAULT_ROADMAP, help="Path to roadmap.json")
    parser.add_argument("--worker", choices=("chatgpt", "deepseek", "gemini", "any"), default=None, help="Override worker")
    parser.add_argument("--context", default="", help="Optional extra technical context/spec")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR, help="Output directory")
    parser.add_argument("--stdout", action="store_true", help="Print to stdout instead of writing file")
    args = parser.parse_args(argv)

    data = json.loads(args.roadmap.read_text(encoding="utf-8"))
    chosen, md = render_workpack(data, args.task_id, worker=args.worker, extra_context=args.context)

    if args.stdout:
        print(md)
        return 0

    args.out_dir.mkdir(parents=True, exist_ok=True)
    out_file = args.out_dir / f"{args.task_id.upper()}-{chosen}.md"
    out_file.write_text(md, encoding="utf-8")
    print(f"Generated workpack: {out_file} (worker={chosen})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
