#!/usr/bin/env python3
"""Project management CLI progress bars, static HTML exporter, and local Web dashboard."""

from __future__ import annotations

import argparse
import datetime as dt
import html
import http.server
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ROADMAP = REPO_ROOT / "project" / "roadmap.json"
DEFAULT_HTML = REPO_ROOT / "dashboard" / "index.html"
VALID_STATUSES = ("todo", "in_progress", "blocked", "done")


def load_roadmap(path: Path = DEFAULT_ROADMAP) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def save_roadmap(data: dict[str, Any], path: Path = DEFAULT_ROADMAP) -> None:
    data.setdefault("project", {})["updated_at"] = dt.date.today().isoformat()
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def get_git_info(repo_root: Path = REPO_ROOT) -> dict[str, Any]:
    info: dict[str, Any] = {"branch": "unknown", "commit": "uncommitted", "dirty_files": 0}
    try:
        br = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
        if br.returncode == 0 and br.stdout.strip():
            info["branch"] = br.stdout.strip()
        log = subprocess.run(
            ["git", "-C", str(repo_root), "log", "-1", "--pretty=%h %s"],
            capture_output=True,
            text=True,
            check=False,
        )
        if log.returncode == 0 and log.stdout.strip():
            info["commit"] = log.stdout.strip()
        st = subprocess.run(
            ["git", "-C", str(repo_root), "status", "--porcelain"],
            capture_output=True,
            text=True,
            check=False,
        )
        if st.returncode == 0:
            lines = [ln for ln in st.stdout.splitlines() if ln.strip()]
            info["dirty_files"] = len(lines)
    except OSError:
        pass
    return info


def compute_stats(data: dict[str, Any]) -> dict[str, Any]:
    milestones_out = []
    all_counts = {s: 0 for s in VALID_STATUSES}
    core_counts = {s: 0 for s in VALID_STATUSES}
    rem_min_core = 0.0
    rem_max_core = 0.0
    rem_min_all = 0.0
    rem_max_all = 0.0
    current_milestone = None

    for m in data["milestones"]:
        tasks = m["tasks"]
        total = len(tasks)
        counts = {s: 0 for s in VALID_STATUSES}
        for t in tasks:
            counts[t["status"]] += 1
            all_counts[t["status"]] += 1
            if m.get("category", "core") == "core":
                core_counts[t["status"]] += 1
        pct = (counts["done"] / total * 100.0) if total else 0.0
        remaining_ratio = ((total - counts["done"]) / total) if total else 0.0
        est_min = float(m.get("estimate_days_min", 0))
        est_max = float(m.get("estimate_days_max", 0))
        rem_min_all += est_min * remaining_ratio
        rem_max_all += est_max * remaining_ratio
        if m.get("category", "core") == "core":
            rem_min_core += est_min * remaining_ratio
            rem_max_core += est_max * remaining_ratio
        if current_milestone is None and counts["done"] < total:
            current_milestone = m["id"]
        milestones_out.append(
            {
                "id": m["id"],
                "name": m["name"],
                "short_name": m.get("short_name", m["name"]),
                "category": m.get("category", "core"),
                "estimate_days_min": m.get("estimate_days_min", 0),
                "estimate_days_max": m.get("estimate_days_max", 0),
                "dod": m.get("dod", ""),
                "total": total,
                "counts": counts,
                "percent": round(pct, 1),
                "tasks": tasks,
            }
        )

    all_total = sum(all_counts.values())
    core_total = sum(core_counts.values())
    return {
        "project": data["project"],
        "overall": {
            "total": all_total,
            "counts": all_counts,
            "percent": round((all_counts["done"] / all_total * 100.0) if all_total else 0.0, 1),
            "remaining_days_min": round(rem_min_all, 1),
            "remaining_days_max": round(rem_max_all, 1),
        },
        "core": {
            "total": core_total,
            "counts": core_counts,
            "percent": round((core_counts["done"] / core_total * 100.0) if core_total else 0.0, 1),
            "remaining_days_min": round(rem_min_core, 1),
            "remaining_days_max": round(rem_max_core, 1),
        },
        "current_milestone": current_milestone or "ALL_DONE",
        "milestones": milestones_out,
        "pitfall_guards": data.get("pitfall_guards", []),
        "reuse_matrix": data.get("reuse_matrix", []),
    }


def make_bar(percent: float, width: int = 24) -> str:
    filled = int(round((percent / 100.0) * width))
    filled = max(0, min(width, filled))
    return "#" * filled + "-" * (width - filled)


def render_cli(stats: dict[str, Any], git_info: dict[str, Any], show_tasks: bool = False) -> str:
    lines: list[str] = []
    proj = stats["project"]
    core = stats["core"]
    ov = stats["overall"]
    lines.append(f"=== {proj['name']} ({proj['target_firmware']}) ===")
    lines.append(
        f"Git: branch={git_info['branch']} | commit={git_info['commit']} | dirty={git_info['dirty_files']}"
    )
    lines.append(
        f"Core (M0-M5): [{make_bar(core['percent'], 28)}] {core['percent']:5.1f}% "
        f"({core['counts']['done']}/{core['total']} done, {core['counts']['in_progress']} active, {core['counts']['blocked']} blocked) "
        f"| Est left: {core['remaining_days_min']:.1f}-{core['remaining_days_max']:.1f}d"
    )
    lines.append(
        f"All  (M0-M6): [{make_bar(ov['percent'], 28)}] {ov['percent']:5.1f}% "
        f"({ov['counts']['done']}/{ov['total']} done) | Focus: {stats['current_milestone']}"
    )
    lines.append("")
    lines.append("Milestones:")
    status_tag = {"done": "[DONE]", "in_progress": "[WIP ]", "blocked": "[BLK ]", "todo": "[TODO]"}
    for m in stats["milestones"]:
        opt = " (optional)" if m["category"] == "optional" else ""
        lines.append(
            f"  {m['id']} {m['short_name']:<14s} [{make_bar(m['percent'], 20)}] "
            f"{m['percent']:5.1f}% ({m['counts']['done']}/{m['total']}) "
            f"est={m['estimate_days_min']}-{m['estimate_days_max']}d{opt}"
        )
        if show_tasks:
            for t in m["tasks"]:
                wk = t.get("recommended_worker", "any")
                lines.append(f"      {status_tag[t['status']]} {t['id']} ({wk:<11s}): {t['title']}")
    return "\n".join(lines)


def update_task_status(
    data: dict[str, Any], task_id: str, new_status: str, note: str | None = None
) -> dict[str, Any]:
    if new_status not in VALID_STATUSES:
        raise ValueError(f"Invalid status {new_status!r}; expected one of {VALID_STATUSES}")
    for m in data["milestones"]:
        for t in m["tasks"]:
            if t["id"].upper() == task_id.upper():
                t["status"] = new_status
                if note is not None:
                    t["notes"] = note
                return t
    raise KeyError(f"Task ID not found: {task_id}")


def build_html(stats: dict[str, Any], git_info: dict[str, Any], live_server: bool = False) -> str:
    payload = json.dumps({"stats": stats, "git": git_info, "live": live_server}, ensure_ascii=False)
    safe_payload = payload.replace("</", "<\\/")
    title = html.escape(f"{stats['project']['name']} — 项目进度看板")
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
  :root {{
    --bg: #0b1020; --panel: #131a2e; --panel-2: #1a233d; --border: #263252;
    --text: #e6ecf8; --muted: #93a3c4; --accent: #4f8cff; --green: #22c55e;
    --amber: #f59e0b; --red: #ef4444; --slate: #64748b;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
    background: radial-gradient(circle at top right, #162244, var(--bg) 55%);
    color: var(--text); line-height: 1.5; padding: 24px;
  }}
  .wrap {{ max-width: 1200px; margin: 0 auto; }}
  header {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-end; gap: 16px; margin-bottom: 24px; }}
  h1 {{ margin: 0; font-size: 26px; letter-spacing: 0.2px; }}
  .sub {{ color: var(--muted); font-size: 13px; margin-top: 4px; }}
  .pill {{ display: inline-flex; align-items: center; gap: 6px; padding: 5px 11px; border-radius: 999px; font-size: 12px; background: var(--panel-2); border: 1px solid var(--border); color: var(--muted); }}
  .pill strong {{ color: var(--text); }}
  .grid-kpi {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 14px; margin-bottom: 22px; }}
  .card {{ background: var(--panel); border: 1px solid var(--border); border-radius: 14px; padding: 16px 18px; }}
  .kpi-label {{ font-size: 12px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.6px; }}
  .kpi-val {{ font-size: 28px; font-weight: 700; margin: 6px 0 8px; }}
  .bar-track {{ height: 10px; background: #0c1222; border-radius: 999px; overflow: hidden; border: 1px solid var(--border); }}
  .bar-fill {{ height: 100%; border-radius: 999px; transition: width 0.3s ease; background: linear-gradient(90deg, #3b82f6, #22c55e); }}
  .bar-fill.core {{ background: linear-gradient(90deg, #4f8cff, #38bdf8); }}
  .bar-fill.opt {{ background: linear-gradient(90deg, #8b5cf6, #ec4899); }}
  .tabs {{ display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 18px; }}
  .tab-btn {{
    background: var(--panel); color: var(--muted); border: 1px solid var(--border);
    padding: 8px 16px; border-radius: 10px; cursor: pointer; font-size: 14px; font-weight: 600;
  }}
  .tab-btn.active {{ background: var(--accent); color: #fff; border-color: var(--accent); }}
  .filters {{ display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 16px; align-items: center; }}
  .flt-btn {{
    background: var(--panel-2); color: var(--muted); border: 1px solid var(--border);
    padding: 4px 12px; border-radius: 999px; cursor: pointer; font-size: 12px;
  }}
  .flt-btn.active {{ border-color: var(--accent); color: #fff; background: rgba(79,140,255,0.2); }}
  .milestone {{ background: var(--panel); border: 1px solid var(--border); border-radius: 14px; margin-bottom: 14px; overflow: hidden; }}
  .ms-head {{ padding: 14px 18px; cursor: pointer; display: grid; grid-template-columns: 1fr auto; gap: 12px; align-items: center; }}
  .ms-head:hover {{ background: rgba(255,255,255,0.02); }}
  .ms-title {{ font-size: 16px; font-weight: 700; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }}
  .ms-dod {{ font-size: 12px; color: var(--muted); margin-top: 6px; }}
  .ms-right {{ min-width: 220px; text-align: right; }}
  .ms-meta {{ font-size: 12px; color: var(--muted); margin-bottom: 6px; }}
  .ms-body {{ border-top: 1px solid var(--border); padding: 10px 18px 14px; background: rgba(8,12,24,0.45); }}
  .task {{ display: grid; grid-template-columns: auto 1fr auto; gap: 12px; align-items: start; padding: 10px 8px; border-bottom: 1px dashed rgba(255,255,255,0.07); }}
  .task:last-child {{ border-bottom: none; }}
  .task-id {{ font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 12px; color: var(--accent); padding-top: 2px; min-width: 44px; }}
  .task-title {{ font-size: 14px; font-weight: 500; }}
  .task-note {{ font-size: 12px; color: var(--muted); margin-top: 2px; }}
  .badge {{ display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.4px; }}
  .st-done {{ background: rgba(34,197,94,0.16); color: #4ade80; border: 1px solid rgba(34,197,94,0.35); }}
  .st-in_progress {{ background: rgba(79,140,255,0.18); color: #60a5fa; border: 1px solid rgba(79,140,255,0.4); }}
  .st-blocked {{ background: rgba(239,68,68,0.18); color: #f87171; border: 1px solid rgba(239,68,68,0.4); }}
  .st-todo {{ background: rgba(148,163,184,0.12); color: #cbd5e1; border: 1px solid rgba(148,163,184,0.28); }}
  .wk-chatgpt {{ background: rgba(16,185,129,0.16); color: #34d399; border: 1px solid rgba(16,185,129,0.35); }}
  .wk-deepseek {{ background: rgba(168,85,247,0.16); color: #c084fc; border: 1px solid rgba(168,85,247,0.35); }}
  .wk-gemini {{ background: rgba(56,189,248,0.16); color: #38bdf8; border: 1px solid rgba(56,189,248,0.35); }}
  .wk-coordinator {{ background: rgba(245,158,11,0.16); color: #fbbf24; border: 1px solid rgba(245,158,11,0.35); }}
  select.st-select {{ background: var(--panel-2); color: var(--text); border: 1px solid var(--border); border-radius: 8px; padding: 4px 8px; font-size: 12px; cursor: pointer; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ text-align: left; padding: 10px 12px; border-bottom: 1px solid var(--border); vertical-align: top; }}
  th {{ color: var(--muted); font-weight: 600; background: var(--panel-2); }}
  .guard-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 14px; }}
  .guard-bad {{ color: #fca5a5; font-size: 12px; margin-top: 6px; }}
  .guard-good {{ color: #86efac; font-size: 12px; margin-top: 6px; }}
  .hidden {{ display: none !important; }}
  .notice {{ font-size: 12px; color: var(--muted); margin-top: 16px; text-align: center; }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <h1 id="proj-title"></h1>
      <div class="sub" id="proj-sub"></div>
    </div>
    <div style="display:flex; gap:8px; flex-wrap:wrap;" id="header-pills"></div>
  </header>

  <section class="grid-kpi" id="kpi-grid"></section>

  <nav class="tabs">
    <button class="tab-btn active" data-tab="milestones">阶段进度与任务 (M0–M6)</button>
    <button class="tab-btn" data-tab="guards">C1.02 避坑红线守卫</button>
    <button class="tab-btn" data-tab="reuse">跨仓复用图谱</button>
  </nav>

  <section id="tab-milestones">
    <div class="filters">
      <span style="font-size:12px;color:var(--muted);">状态筛选：</span>
      <button class="flt-btn active" data-filter="all">全部</button>
      <button class="flt-btn" data-filter="in_progress">进行中</button>
      <button class="flt-btn" data-filter="todo">待办</button>
      <button class="flt-btn" data-filter="done">已完成</button>
      <button class="flt-btn" data-filter="blocked">阻塞</button>
    </div>
    <div id="milestones-list"></div>
  </section>

  <section id="tab-guards" class="hidden">
    <div class="guard-grid" id="guards-grid"></div>
  </section>

  <section id="tab-reuse" class="hidden">
    <div class="card" style="padding:0;overflow:auto;">
      <table>
        <thead><tr><th>子系统</th><th>复用源</th><th>关键文件</th><th>复用策略</th><th>Z50II C1.03 差异点</th></tr></thead>
        <tbody id="reuse-tbody"></tbody>
      </table>
    </div>
  </section>

  <div class="notice" id="mode-notice"></div>
</div>
<script>
let STATE = {safe_payload};
let currentFilter = 'all';
const STATUS_LABEL = {{ done: '已完成', in_progress: '进行中', blocked: '阻塞', todo: '待办' }};

function esc(s) {{
  return String(s ?? '').replace(/[&<>"']/g, c => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[c]));
}}

function render() {{
  const {{ stats, git, live }} = STATE;
  const p = stats.project;
  document.getElementById('proj-title').textContent = `${{p.name}} 项目进度面板`;
  document.getElementById('proj-sub').textContent =
    `固件: ${{p.target_firmware}} · 底座: ${{p.qemu_base}} · 参考: ${{p.primary_reference}} · 更新于 ${{p.updated_at}}`;

  document.getElementById('header-pills').innerHTML = `
    <span class="pill">分支 <strong>${{esc(git.branch)}}</strong></span>
    <span class="pill">提交 <strong>${{esc(git.commit)}}</strong></span>
    <span class="pill">未提交变动 <strong>${{git.dirty_files}}</strong></span>
    <span class="pill">模式 <strong>${{live ? '在线可编辑 (localhost)' : '离线静态快照'}}</strong></span>
  `;

  const c = stats.core, o = stats.overall;
  document.getElementById('kpi-grid').innerHTML = `
    <div class="card">
      <div class="kpi-label">核心主线进度 (M0–M5)</div>
      <div class="kpi-val">${{c.percent.toFixed(1)}}%</div>
      <div class="bar-track"><div class="bar-fill core" style="width:${{c.percent}}%"></div></div>
      <div class="sub">${{c.counts.done}} / ${{c.total}} 完成 · ${{c.counts.in_progress}} 进行中 · ${{c.counts.blocked}} 阻塞</div>
    </div>
    <div class="card">
      <div class="kpi-label">全项目进度 (含 M6 WebUI)</div>
      <div class="kpi-val">${{o.percent.toFixed(1)}}%</div>
      <div class="bar-track"><div class="bar-fill" style="width:${{o.percent}}%"></div></div>
      <div class="sub">${{o.counts.done}} / ${{o.total}} 完成</div>
    </div>
    <div class="card">
      <div class="kpi-label">当前主攻阶段</div>
      <div class="kpi-val">${{esc(stats.current_milestone)}}</div>
      <div class="sub">按 M0 → M5 顺序推进，前置 DoD 达标后解锁下一阶段</div>
    </div>
    <div class="card">
      <div class="kpi-label">核心剩余预估工期</div>
      <div class="kpi-val">${{c.remaining_days_min}}–${{c.remaining_days_max}} 天</div>
      <div class="sub">含 M6 剩余约 ${{o.remaining_days_min}}–${{o.remaining_days_max}} 天（1 人 + AI 协同）</div>
    </div>
  `;

  const msHtml = stats.milestones.map(m => {{
    const filtered = m.tasks.filter(t => currentFilter === 'all' || t.status === currentFilter);
    const optBadge = m.category === 'optional' ? '<span class="badge st-todo">可选</span>' : '';
    const fillCls = m.category === 'optional' ? 'opt' : 'core';
    const tasksHtml = filtered.length ? filtered.map(t => {{
      const ctrl = live
        ? `<select class="st-select" onchange="updateTask('${{esc(t.id)}}', this.value)">
             ${{['todo','in_progress','blocked','done'].map(s => `<option value="${{s}}" ${{t.status===s?'selected':''}}>${{STATUS_LABEL[s]}}</option>`).join('')}}
           </select>`
        : `<span class="badge st-${{t.status}}">${{STATUS_LABEL[t.status]}}</span>`;
      const wk = t.recommended_worker || 'deepseek';
      const wkLabel = {{ chatgpt: 'ChatGPT', deepseek: 'DeepSeek', gemini: 'Gemini', coordinator: '总控' }}[wk] || wk;
      return `
        <div class="task">
          <div class="task-id">${{esc(t.id)}}</div>
          <div>
            <div class="task-title">${{esc(t.title)}} <span class="badge wk-${{esc(wk)}}">${{esc(wkLabel)}}</span></div>
            ${{t.notes ? `<div class="task-note">${{esc(t.notes)}}</div>` : ''}}
          </div>
          <div>${{ctrl}}</div>
        </div>
      `;
    }}).join('') : '<div class="sub" style="padding:8px;">当前筛选条件下无匹配任务。</div>';
    return `
      <div class="milestone">
        <div class="ms-head" onclick="this.nextElementSibling.classList.toggle('hidden')">
          <div>
            <div class="ms-title">${{esc(m.id)}} · ${{esc(m.name)}} ${{optBadge}}</div>
            <div class="ms-dod"><strong>DoD：</strong>${{esc(m.dod)}}</div>
          </div>
          <div class="ms-right">
            <div class="ms-meta">${{m.percent.toFixed(1)}}% (${{m.counts.done}}/${{m.total}}) · 预计 ${{m.estimate_days_min}}–${{m.estimate_days_max}} 天</div>
            <div class="bar-track"><div class="bar-fill ${{fillCls}}" style="width:${{m.percent}}%"></div></div>
          </div>
        </div>
        <div class="ms-body">${{tasksHtml}}</div>
      </div>
    `;
  }}).join('');
  document.getElementById('milestones-list').innerHTML = msHtml;

  document.getElementById('guards-grid').innerHTML = stats.pitfall_guards.map(g => `
    <div class="card">
      <div style="display:flex;justify-content:space-between;align-items:center;">
        <strong>${{esc(g.id)}} · ${{esc(g.title)}}</strong>
        <span class="badge st-done">守卫启用</span>
      </div>
      <div class="guard-bad">✖ C1.02 教训：${{esc(g.c102_failure)}}</div>
      <div class="guard-good">✔ C1.03 规则：${{esc(g.c103_rule)}}</div>
    </div>
  `).join('');

  document.getElementById('reuse-tbody').innerHTML = stats.reuse_matrix.map(r => `
    <tr>
      <td><strong>${{esc(r.subsystem)}}</strong></td>
      <td>${{esc(r.source_repo)}}</td>
      <td><code>${{esc(r.source_files)}}</code></td>
      <td>${{esc(r.strategy)}}</td>
      <td>${{esc(r.z502_diff)}}</td>
    </tr>
  `).join('');

  document.getElementById('mode-notice').textContent = live
    ? '在线服务模式：下拉切换任务状态会直接写回 project/roadmap.json 并同步更新 dashboard/index.html。'
    : '离线静态面板：运行 "python tools/dashboard.py --serve --port 8770" 可启用浏览器直接勾选更新，或用 "python tools/dashboard.py set <TASK_ID> <STATUS>"。';
}}

async function updateTask(taskId, status) {{
  const resp = await fetch('/api/task', {{
    method: 'POST',
    headers: {{ 'Content-Type': 'application/json' }},
    body: JSON.stringify({{ task_id: taskId, status }})
  }});
  if (!resp.ok) {{
    alert('更新失败: ' + await resp.text());
    return;
  }}
  STATE = await resp.json();
  render();
}}

document.querySelectorAll('.tab-btn').forEach(btn => {{
  btn.addEventListener('click', () => {{
    document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    const tab = btn.dataset.tab;
    ['milestones','guards','reuse'].forEach(id => {{
      document.getElementById('tab-' + id).classList.toggle('hidden', id !== tab);
    }});
  }});
}});

document.querySelectorAll('.flt-btn').forEach(btn => {{
  btn.addEventListener('click', () => {{
    document.querySelectorAll('.flt-btn').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    currentFilter = btn.dataset.filter;
    render();
  }});
}});

render();
</script>
</body>
</html>
"""


def export_html(
    roadmap_path: Path = DEFAULT_ROADMAP,
    out_path: Path = DEFAULT_HTML,
    repo_root: Path = REPO_ROOT,
) -> Path:
    data = load_roadmap(roadmap_path)
    stats = compute_stats(data)
    git_info = get_git_info(repo_root)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(build_html(stats, git_info, live_server=False), encoding="utf-8")
    return out_path


def serve_dashboard(
    roadmap_path: Path = DEFAULT_ROADMAP,
    html_out: Path = DEFAULT_HTML,
    host: str = "127.0.0.1",
    port: int = 8770,
    repo_root: Path = REPO_ROOT,
) -> None:
    class Handler(http.server.BaseHTTPRequestHandler):
        def _send_json(self, obj: Any, code: int = 200) -> None:
            raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            data = load_roadmap(roadmap_path)
            stats = compute_stats(data)
            git_info = get_git_info(repo_root)
            if self.path == "/api/state":
                self._send_json({"stats": stats, "git": git_info, "live": True})
                return
            if self.path in ("/", "/index.html"):
                body = build_html(stats, git_info, live_server=True).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_error(404)

        def do_POST(self) -> None:
            if self.path != "/api/task":
                self.send_error(404)
                return
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                req = json.loads(raw.decode("utf-8"))
                data = load_roadmap(roadmap_path)
                update_task_status(data, req["task_id"], req["status"], req.get("note"))
                save_roadmap(data, roadmap_path)
                export_html(roadmap_path, html_out, repo_root)
                stats = compute_stats(data)
                git_info = get_git_info(repo_root)
                self._send_json({"stats": stats, "git": git_info, "live": True})
            except Exception as exc:  # noqa: BLE001
                self._send_json({"error": str(exc)}, code=400)

        def log_message(self, fmt: str, *args: Any) -> None:
            return

    server = http.server.ThreadingHTTPServer((host, port), Handler)
    print(f"Serving Z50II C1.03 dashboard at http://{host}:{port}/ (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Z50II C1.03 QEMU project progress dashboard.")
    parser.add_argument("--roadmap", type=Path, default=DEFAULT_ROADMAP, help="Path to roadmap.json")
    parser.add_argument("--tasks", action="store_true", help="Show individual tasks in CLI output")
    parser.add_argument("--serve", action="store_true", help="Start local interactive web dashboard")
    parser.add_argument("--port", type=int, default=8770, help="Port for --serve")
    sub = parser.add_subparsers(dest="cmd")

    p_set = sub.add_parser("set", help="Update a task status and refresh dashboard/index.html")
    p_set.add_argument("task_id", help="Task ID, e.g. M0-3")
    p_set.add_argument("status", choices=VALID_STATUSES, help="New status")
    p_set.add_argument("--note", default=None, help="Optional note update")
    p_set.add_argument("--out", type=Path, default=DEFAULT_HTML, help="Static HTML output path")

    p_exp = sub.add_parser("export", help="Export static HTML dashboard")
    p_exp.add_argument("--out", type=Path, default=DEFAULT_HTML, help="Static HTML output path")

    args = parser.parse_args(argv)

    if args.serve:
        serve_dashboard(roadmap_path=args.roadmap, port=args.port)
        return 0

    if args.cmd == "set":
        data = load_roadmap(args.roadmap)
        task = update_task_status(data, args.task_id, args.status, args.note)
        save_roadmap(data, args.roadmap)
        export_html(args.roadmap, args.out)
        print(f"Updated {task['id']} -> {task['status']} (refreshed {args.out})")
        return 0

    if args.cmd == "export":
        out = export_html(args.roadmap, args.out)
        print(f"Exported dashboard to {out}")
        return 0

    data = load_roadmap(args.roadmap)
    stats = compute_stats(data)
    git_info = get_git_info()
    print(render_cli(stats, git_info, show_tasks=args.tasks))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
