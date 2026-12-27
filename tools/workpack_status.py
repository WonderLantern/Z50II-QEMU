#!/usr/bin/env python3
"""Read-only workpack & evidence coverage auditor for z502-c103-qemu.

Pure Python standard-library tool that scans:
- ``workpacks/*.md`` (workpacks and ``*-deliverable.md`` receipts)
- ``docs/evidence/*.md`` (evidence documents + privacy path audit)
- ``project/roadmap.json`` (Core M0-M5 vs All M0-M6 completion breakdown)

Never invokes ``git`` or ``wsl`` and never mutates repository files.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path
from typing import Any

TASK_ID_RE = re.compile(r"^(M\d+)-(\d+)([A-Za-z][A-Za-z0-9]*)?(?:-|\.|$)", re.IGNORECASE)
KNOWN_WORKERS = {"chatgpt", "deepseek", "gemini", "coordinator", "any"}
VALID_STATUSES = ("todo", "in_progress", "blocked", "done")

# Privacy path patterns to flag in docs/evidence/*.md
URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
PRIVACY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("windows_user_path", re.compile(r"[A-Za-z]:[\\/]+Users[\\/][^\s`\"'<>|)]*", re.IGNORECASE)),
    ("wsl_mnt_user_path", re.compile(r"(?<![A-Za-z0-9_.-])/mnt/[A-Za-z]/Users/[^\s`\"'<>|)]*", re.IGNORECASE)),
    ("unix_home_path", re.compile(r"(?<![A-Za-z0-9_.-])/home/[^\s`\"'<>|)]*")),
)


def extract_task_id(filename: str) -> tuple[str, str] | None:
    """Extract normalized ``(task_id, milestone_id)`` from a filename.

    Examples:
        ``M4-5q-deepseek.md`` -> ``("M4-5q", "M4")``
        ``M3-3z2-deepseek-deliverable.md`` -> ``("M3-3z2", "M3")``
        ``M0-6-coldboot.md`` -> ``("M0-6", "M0")``
    """
    stem = Path(filename).stem
    match = TASK_ID_RE.match(stem)
    if not match:
        return None
    milestone = match.group(1).upper()
    number = match.group(2)
    suffix = (match.group(3) or "").lower()
    task_id = f"{milestone}-{number}{suffix}"
    return task_id, milestone


def is_deliverable_receipt(filename: str) -> bool:
    """Return True if a workpack filename is a deliverable receipt."""
    return Path(filename).stem.lower().endswith("-deliverable")


def extract_worker(filename: str, task_id: str) -> str:
    """Extract worker identifier from a workpack filename if present."""
    stem = Path(filename).stem
    if stem.lower().endswith("-deliverable"):
        stem = stem[: -len("-deliverable")]
    prefix = f"{task_id}-"
    rest = stem[len(prefix) :] if stem.lower().startswith(prefix.lower()) else stem
    tokens = [tok.lower() for tok in rest.split("-") if tok]
    for tok in tokens:
        if tok in KNOWN_WORKERS:
            return tok
    return tokens[0] if tokens else "unknown"


def count_lines(path: Path) -> int:
    """Count lines in a UTF-8 text file safely."""
    text = path.read_text(encoding="utf-8", errors="replace")
    return len(text.splitlines())


def milestone_sort_key(milestone_id: str) -> tuple[int, str]:
    """Sort milestones numerically (M0, M1, ..., M6, then unknown)."""
    match = re.match(r"^M(\d+)$", milestone_id, re.IGNORECASE)
    if match:
        return (int(match.group(1)), milestone_id.upper())
    return (999, milestone_id)


def task_sort_key(task_id: str) -> tuple[int, int, str, str]:
    """Sort task IDs naturally by milestone, task number, and suffix."""
    match = re.match(r"^M(\d+)-(\d+)(.*)$", task_id, re.IGNORECASE)
    if match:
        return (int(match.group(1)), int(match.group(2)), match.group(3).lower(), task_id)
    return (999, 999, task_id.lower(), task_id)


def scan_privacy_file(path: Path, rel_path: str) -> list[dict[str, Any]]:
    """Scan a single Markdown file for absolute Windows/WSL user paths."""
    findings: list[dict[str, Any]] = []
    text = path.read_text(encoding="utf-8", errors="replace")
    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        # Strip http(s) URLs before checking /home/ so web links like https://example.com/home/ do not false-positive
        sanitized_for_unix = URL_RE.sub("", raw_line)
        seen_spans: set[tuple[str, str]] = set()
        for kind, pattern in PRIVACY_PATTERNS:
            target = sanitized_for_unix if kind == "unix_home_path" else raw_line
            for m in pattern.finditer(target):
                snippet = m.group(0)
                key = (kind, snippet)
                if key in seen_spans:
                    continue
                seen_spans.add(key)
                findings.append(
                    {
                        "file": rel_path,
                        "line": line_no,
                        "kind": kind,
                        "match": snippet,
                    }
                )
    return findings


def compute_roadmap_summary(roadmap_path: Path) -> dict[str, Any]:
    """Parse ``project/roadmap.json`` and compute Core (M0-M5) vs All (M0-M6) completion."""
    if not roadmap_path.is_file():
        return {
            "available": False,
            "path": roadmap_path.name,
            "core": {"total": 0, "done": 0, "percent": 0.0, "counts": {s: 0 for s in VALID_STATUSES}},
            "all": {"total": 0, "done": 0, "percent": 0.0, "counts": {s: 0 for s in VALID_STATUSES}},
            "milestones": {},
        }

    data = json.loads(roadmap_path.read_text(encoding="utf-8"))
    all_counts = {s: 0 for s in VALID_STATUSES}
    core_counts = {s: 0 for s in VALID_STATUSES}
    milestones_summary: dict[str, dict[str, Any]] = {}

    for m in data.get("milestones", []):
        mid = str(m.get("id", "UNKNOWN")).upper()
        category = str(m.get("category", "core")).lower()
        tasks = m.get("tasks", [])
        counts = {s: 0 for s in VALID_STATUSES}
        for t in tasks:
            status = str(t.get("status", "todo"))
            if status not in counts:
                counts[status] = 0
            counts[status] += 1
            all_counts[status] = all_counts.get(status, 0) + 1
            if category == "core":
                core_counts[status] = core_counts.get(status, 0) + 1
        total = len(tasks)
        done = counts.get("done", 0)
        milestones_summary[mid] = {
            "name": m.get("name", mid),
            "short_name": m.get("short_name", m.get("name", mid)),
            "category": category,
            "total": total,
            "done": done,
            "percent": round((done / total * 100.0) if total else 0.0, 1),
            "counts": counts,
        }

    all_total = sum(all_counts.values())
    core_total = sum(core_counts.values())
    all_done = all_counts.get("done", 0)
    core_done = core_counts.get("done", 0)

    return {
        "available": True,
        "schema": data.get("schema", ""),
        "project_name": data.get("project", {}).get("name", ""),
        "updated_at": data.get("project", {}).get("updated_at", ""),
        "core": {
            "total": core_total,
            "done": core_done,
            "percent": round((core_done / core_total * 100.0) if core_total else 0.0, 1),
            "counts": core_counts,
        },
        "all": {
            "total": all_total,
            "done": all_done,
            "percent": round((all_done / all_total * 100.0) if all_total else 0.0, 1),
            "counts": all_counts,
        },
        "milestones": milestones_summary,
    }


def audit_repo(repo_root: Path) -> dict[str, Any]:
    """Run a full read-only workpack, evidence, roadmap, and privacy audit on ``repo_root``."""
    repo = Path(repo_root).resolve()
    if not repo.exists() or not repo.is_dir():
        raise FileNotFoundError(f"Repository directory not found: {repo}")

    workpacks_dir = repo / "workpacks"
    evidence_dir = repo / "docs" / "evidence"
    roadmap_path = repo / "project" / "roadmap.json"

    if not workpacks_dir.is_dir():
        raise FileNotFoundError(f"Required directory not found: {workpacks_dir}")
    if not evidence_dir.is_dir():
        raise FileNotFoundError(f"Required directory not found: {evidence_dir}")

    # 1. Scan workpacks/*.md (separate regular workpacks from *-deliverable.md receipts)
    workpack_entries: list[dict[str, Any]] = []
    deliverables_by_task: dict[str, list[dict[str, Any]]] = {}
    deliverable_entries: list[dict[str, Any]] = []
    unparsed_workpack_files: list[str] = []

    for md_path in sorted(workpacks_dir.glob("*.md")):
        rel = md_path.relative_to(repo).as_posix()
        lines = count_lines(md_path)
        parsed = extract_task_id(md_path.name)
        if not parsed:
            unparsed_workpack_files.append(rel)
            continue
        task_id, milestone = parsed
        worker = extract_worker(md_path.name, task_id)
        entry = {
            "task_id": task_id,
            "milestone": milestone,
            "worker": worker,
            "file": rel,
            "lines": lines,
        }
        if is_deliverable_receipt(md_path.name):
            deliverable_entries.append(entry)
            deliverables_by_task.setdefault(task_id, []).append(entry)
        else:
            workpack_entries.append(entry)

    # 2. Scan docs/evidence/*.md + privacy audit
    evidence_entries: list[dict[str, Any]] = []
    evidence_by_task: dict[str, list[dict[str, Any]]] = {}
    unparsed_evidence_files: list[str] = []
    privacy_findings: list[dict[str, Any]] = []

    for md_path in sorted(evidence_dir.glob("*.md")):
        rel = md_path.relative_to(repo).as_posix()
        lines = count_lines(md_path)
        privacy_findings.extend(scan_privacy_file(md_path, rel))
        parsed = extract_task_id(md_path.name)
        if not parsed:
            unparsed_evidence_files.append(rel)
            continue
        task_id, milestone = parsed
        entry = {
            "task_id": task_id,
            "milestone": milestone,
            "file": rel,
            "lines": lines,
        }
        evidence_entries.append(entry)
        evidence_by_task.setdefault(task_id, []).append(entry)

    # 3. Match workpacks to evidence & deliverable receipts
    matched_workpacks: list[dict[str, Any]] = []
    unmatched_workpacks: list[dict[str, Any]] = []
    workpack_task_ids: set[str] = set()

    for wp in sorted(workpack_entries, key=lambda x: (task_sort_key(x["task_id"]), x["file"])):
        tid = wp["task_id"]
        workpack_task_ids.add(tid)
        ev_list = [e["file"] for e in evidence_by_task.get(tid, [])]
        deliv_list = [d["file"] for d in deliverables_by_task.get(tid, [])]
        enriched = {
            **wp,
            "evidence_files": ev_list,
            "deliverable_receipts": deliv_list,
            "matched": bool(ev_list),
            "has_deliverable": bool(deliv_list),
        }
        if ev_list:
            matched_workpacks.append(enriched)
        else:
            unmatched_workpacks.append(enriched)

    orphan_evidence = [
        e for e in evidence_entries if e["task_id"] not in workpack_task_ids
    ]
    orphan_deliverables = [
        d for d in deliverable_entries if d["task_id"] not in workpack_task_ids
    ]

    # 4. Roadmap summary
    roadmap = compute_roadmap_summary(roadmap_path)

    # 5. Group counts by milestone (M0..M6 plus any discovered milestone)
    all_milestone_ids = set(roadmap.get("milestones", {}).keys())
    all_milestone_ids.update(wp["milestone"] for wp in workpack_entries)
    all_milestone_ids.update(ev["milestone"] for ev in evidence_entries)
    all_milestone_ids.update(d["milestone"] for d in deliverable_entries)

    by_milestone: dict[str, dict[str, Any]] = {}
    for mid in sorted(all_milestone_ids, key=milestone_sort_key):
        m_wps = [wp for wp in matched_workpacks + unmatched_workpacks if wp["milestone"] == mid]
        m_matched = [wp for wp in m_wps if wp["matched"]]
        m_unmatched = [wp for wp in m_wps if not wp["matched"]]
        m_evs = [ev for ev in evidence_entries if ev["milestone"] == mid]
        m_delivs = [d for d in deliverable_entries if d["milestone"] == mid]
        total_wp = len(m_wps)
        by_milestone[mid] = {
            "workpacks": total_wp,
            "matched_workpacks": len(m_matched),
            "unmatched_workpacks": len(m_unmatched),
            "coverage_percent": round((len(m_matched) / total_wp * 100.0) if total_wp else 0.0, 1),
            "deliverable_receipts": len(m_delivs),
            "evidence_docs": len(m_evs),
            "workpack_lines": sum(wp["lines"] for wp in m_wps),
            "deliverable_lines": sum(d["lines"] for d in m_delivs),
            "evidence_lines": sum(ev["lines"] for ev in m_evs),
            "roadmap": roadmap.get("milestones", {}).get(mid),
        }

    total_workpacks = len(workpack_entries)
    matched_count = len(matched_workpacks)
    unmatched_count = len(unmatched_workpacks)
    coverage_pct = round((matched_count / total_workpacks * 100.0) if total_workpacks else 0.0, 1)

    return {
        "schema": "z502-workpack-status/1",
        "generated_at": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat(),
        "summary": {
            "total_workpacks": total_workpacks,
            "matched_workpacks": matched_count,
            "unmatched_workpacks": unmatched_count,
            "coverage_percent": coverage_pct,
            "total_deliverable_receipts": len(deliverable_entries),
            "total_evidence_docs": len(evidence_entries),
            "orphan_evidence_docs": len(orphan_evidence),
            "orphan_deliverable_receipts": len(orphan_deliverables),
            "line_counts": {
                "workpacks": sum(wp["lines"] for wp in workpack_entries),
                "deliverable_receipts": sum(d["lines"] for d in deliverable_entries),
                "evidence_docs": sum(ev["lines"] for ev in evidence_entries),
                "total": (
                    sum(wp["lines"] for wp in workpack_entries)
                    + sum(d["lines"] for d in deliverable_entries)
                    + sum(ev["lines"] for ev in evidence_entries)
                ),
            },
        },
        "roadmap": roadmap,
        "milestones": by_milestone,
        "workpacks": sorted(
            matched_workpacks + unmatched_workpacks,
            key=lambda x: (task_sort_key(x["task_id"]), x["file"]),
        ),
        "unmatched_workpacks": unmatched_workpacks,
        "orphan_evidence": orphan_evidence,
        "orphan_deliverables": orphan_deliverables,
        "unparsed_files": {
            "workpacks": unparsed_workpack_files,
            "evidence": unparsed_evidence_files,
        },
        "privacy": {
            "clean": len(privacy_findings) == 0,
            "leak_count": len(privacy_findings),
            "files_with_leaks": sorted({f["file"] for f in privacy_findings}),
            "findings": privacy_findings,
        },
    }


def render_text_summary(report: dict[str, Any]) -> str:
    """Render a compact human-readable CLI summary."""
    s = report["summary"]
    rm = report["roadmap"]
    priv = report["privacy"]
    lines = [
        "=== Workpack & Evidence Coverage Audit ===",
        (
            f"Workpacks: {s['total_workpacks']} total | "
            f"{s['matched_workpacks']} matched ({s['coverage_percent']}%) | "
            f"{s['unmatched_workpacks']} unmatched | "
            f"{s['total_deliverable_receipts']} deliverable receipts"
        ),
        (
            f"Evidence : {s['total_evidence_docs']} docs "
            f"({s['orphan_evidence_docs']} orphan) | "
            f"Lines: workpacks={s['line_counts']['workpacks']}, "
            f"deliverables={s['line_counts']['deliverable_receipts']}, "
            f"evidence={s['line_counts']['evidence_docs']} "
            f"(total={s['line_counts']['total']})"
        ),
    ]
    if rm.get("available"):
        core = rm["core"]
        all_rm = rm["all"]
        lines.append(
            f"Roadmap  : Core M0-M5 {core['done']}/{core['total']} ({core['percent']}%) | "
            f"All M0-M6 {all_rm['done']}/{all_rm['total']} ({all_rm['percent']}%)"
        )
    else:
        lines.append("Roadmap  : unavailable (project/roadmap.json not found)")

    if priv["clean"]:
        privacy_summary = "PASS (0 leaks)"
    else:
        privacy_summary = (
            f"FAIL ({priv['leak_count']} leaks in {len(priv['files_with_leaks'])} files)"
        )
    lines.append(f"Privacy  : {privacy_summary}")
    lines.append("")
    lines.append("By Milestone:")
    lines.append("  MS   WP   Matched  Unmatched  Cov%    Deliv  Evid  WP_Lines  Evid_Lines")
    for mid, m in report["milestones"].items():
        lines.append(
            f"  {mid:<4} {m['workpacks']:>3}  {m['matched_workpacks']:>7}  "
            f"{m['unmatched_workpacks']:>9}  {m['coverage_percent']:>5.1f}%  "
            f"{m['deliverable_receipts']:>5}  {m['evidence_docs']:>4}  "
            f"{m['workpack_lines']:>8}  {m['evidence_lines']:>10}"
        )

    if not priv["clean"]:
        lines.append("")
        lines.append("Privacy Findings:")
        for item in priv["findings"][:20]:
            lines.append(f"  - {item['file']}:{item['line']} [{item['kind']}] {item['match']}")
        if len(priv["findings"]) > 20:
            lines.append(f"  ... and {len(priv['findings']) - 20} more")

    return "\n".join(lines)


def render_markdown_report(report: dict[str, Any]) -> str:
    """Render a structured Markdown audit report."""
    s = report["summary"]
    rm = report["roadmap"]
    priv = report["privacy"]

    lines: list[str] = [
        "# Workpack & Evidence Coverage Audit",
        "",
        f"- **Generated (UTC)**: `{report['generated_at']}`",
        f"- **Workpacks**: `{s['total_workpacks']}` total (`{s['matched_workpacks']}` matched / `{s['unmatched_workpacks']}` unmatched, `{s['coverage_percent']}%` evidence coverage)",
        f"- **Deliverable Receipts**: `{s['total_deliverable_receipts']}`",
        f"- **Evidence Docs**: `{s['total_evidence_docs']}` (`{s['orphan_evidence_docs']}` without matching workpack)",
        (
            f"- **Line Counts**: workpacks `{s['line_counts']['workpacks']}`, "
            f"deliverables `{s['line_counts']['deliverable_receipts']}`, "
            f"evidence `{s['line_counts']['evidence_docs']}`, "
            f"total `{s['line_counts']['total']}`"
        ),
        (
            "- **Privacy Audit (`docs/evidence/*.md`)**: "
            + ("`PASS (0 leaks)`" if priv["clean"] else f"`FAIL ({priv['leak_count']} leaks)`")
        ),
        "",
    ]

    if rm.get("available"):
        core = rm["core"]
        all_rm = rm["all"]
        lines.extend(
            [
                "## Roadmap Progress Summary",
                "",
                "| Scope | Done | In Progress | Todo | Blocked | Total | Completion |",
                "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
                (
                    f"| Core (M0–M5) | {core['counts'].get('done', 0)} | "
                    f"{core['counts'].get('in_progress', 0)} | {core['counts'].get('todo', 0)} | "
                    f"{core['counts'].get('blocked', 0)} | {core['total']} | {core['percent']}% |"
                ),
                (
                    f"| All (M0–M6) | {all_rm['counts'].get('done', 0)} | "
                    f"{all_rm['counts'].get('in_progress', 0)} | {all_rm['counts'].get('todo', 0)} | "
                    f"{all_rm['counts'].get('blocked', 0)} | {all_rm['total']} | {all_rm['percent']}% |"
                ),
                "",
            ]
        )

    lines.extend(
        [
            "## Coverage by Milestone",
            "",
            "| Milestone | Workpacks | Matched | Unmatched | Coverage | Deliverables | Evidence Docs | Workpack Lines | Evidence Lines |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for mid, m in report["milestones"].items():
        lines.append(
            f"| {mid} | {m['workpacks']} | {m['matched_workpacks']} | {m['unmatched_workpacks']} | "
            f"{m['coverage_percent']}% | {m['deliverable_receipts']} | {m['evidence_docs']} | "
            f"{m['workpack_lines']} | {m['evidence_lines']} |"
        )
    lines.append("")

    if report["unmatched_workpacks"]:
        lines.extend(["## Unmatched Workpacks", ""])
        for wp in report["unmatched_workpacks"]:
            deliv_note = f" (deliverables: {', '.join(wp['deliverable_receipts'])})" if wp["deliverable_receipts"] else ""
            lines.append(f"- `{wp['task_id']}` — `{wp['file']}`{deliv_note}")
        lines.append("")

    lines.extend(["## Privacy Check", ""])
    if priv["clean"]:
        lines.append("No absolute Windows (`<DRIVE>:\\Users\\`) or WSL/Unix (`/home/`) user paths found in `docs/evidence/*.md`.")
    else:
        lines.append("| File | Line | Kind | Match |")
        lines.append("| --- | ---: | --- | --- |")
        for item in priv["findings"]:
            safe_match = item["match"].replace("|", "\\|")
            lines.append(f"| `{item['file']}` | {item['line']} | `{item['kind']}` | `{safe_match}` |")
    lines.append("")

    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Read-only workpack & evidence coverage auditor for z502-c103-qemu."
    )
    parser.add_argument(
        "--repo",
        type=Path,
        default=Path("."),
        help="Path to the repository root (default: current directory).",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        default=None,
        help="Optional output path to write the audit report as JSON.",
    )
    parser.add_argument(
        "--md-out",
        type=Path,
        default=None,
        help="Optional output path to write the audit report as Markdown.",
    )
    parser.add_argument(
        "--strict-privacy",
        action="store_true",
        help="Exit with code 1 if any absolute Windows/WSL user path leaks are found in docs/evidence/*.md.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        report = audit_repo(args.repo)
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except (OSError, json.JSONDecodeError) as exc:
        print(f"Error reading repository data: {exc}", file=sys.stderr)
        return 2

    print(render_text_summary(report))

    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    if args.md_out is not None:
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text(render_markdown_report(report), encoding="utf-8")

    if args.strict_privacy and not report["privacy"]["clean"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
