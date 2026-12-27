#!/usr/bin/env python3
"""Strictly read-only Git worktree safety audit and prune-script generator.

Classifies every non-main worktree into:
  - safe_to_prune: working tree is clean (ignoring untracked .local files) and
    all commits are merged into or patch-equivalent with `main` (and not matched
    by any --keep-pattern).
  - dirty_protected: working tree has uncommitted changes (never listed for
    pruning).
  - unmerged_protected: working tree is clean, but has commits not yet merged
    into `main` (or merge status / worktree state cannot be verified safely).
  - keep_protected: clean worktree explicitly protected via --keep-pattern (or
    locked by Git).

This tool NEVER executes any mutating or destructive Git/filesystem operations.
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import fnmatch
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Sequence

SCHEMA_VERSION = "z502-c103-worktree-audit/1"

# Strict allowlist of read-only git subcommands.
_ALLOWED_GIT_SUBCOMMANDS = frozenset(
    {"rev-parse", "worktree", "status", "merge-base", "cherry", "log"}
)
_ALLOWED_WORKTREE_ACTIONS = frozenset({"list"})


class GitCommandError(RuntimeError):
    """Raised when an allowed read-only git command fails unexpectedly."""


GitRunner = Callable[[Sequence[str], Path], subprocess.CompletedProcess[str]]


def _validate_readonly_git_args(args: Sequence[str]) -> None:
    """Enforce at runtime that only read-only git subcommands can be executed."""
    if not args:
        raise ValueError("Empty git command arguments")
    subcmd = args[0]
    if subcmd not in _ALLOWED_GIT_SUBCOMMANDS:
        raise ValueError(f"Blocked non-read-only git subcommand: {subcmd!r}")
    if subcmd == "worktree":
        if len(args) < 2 or args[1] not in _ALLOWED_WORKTREE_ACTIONS:
            raise ValueError(f"Blocked non-read-only git worktree action: {args!r}")


def run_git_readonly(
    args: Sequence[str],
    cwd: Path,
    *,
    runner: GitRunner | None = None,
) -> subprocess.CompletedProcess[str]:
    """Execute a validated read-only git command."""
    _validate_readonly_git_args(args)
    if runner is not None:
        return runner(args, cwd)
    cmd = ["git", *args]
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def _normalize_path_key(path_str: str) -> str:
    """Normalize a path string for cross-platform equality comparison."""
    try:
        resolved = str(Path(path_str).resolve())
    except OSError:
        resolved = os.path.abspath(path_str)
    return os.path.normcase(os.path.normpath(resolved))


def _unquote_git_path(raw: str) -> str:
    """Remove surrounding C-style quotes from git porcelain paths if present."""
    if len(raw) >= 2 and raw[0] == '"' and raw[-1] == '"':
        inner = raw[1:-1]
        return (
            inner.replace(r"\\", "\\")
            .replace(r'\"', '"')
            .replace(r"\t", "\t")
            .replace(r"\n", "\n")
        )
    return raw


def is_ignored_local_path(rel_path: str) -> bool:
    """Return True if an untracked relative path belongs to `.local`."""
    norm = rel_path.replace("\\", "/").strip()
    while norm.startswith("./"):
        norm = norm[2:]
    norm = norm.rstrip("/")
    if not norm:
        return False
    parts = [p for p in norm.split("/") if p]
    if any(part == ".local" for part in parts):
        return True
    return parts[-1].endswith(".local")


@dataclasses.dataclass
class WorktreeEntry:
    path: str
    head: str = ""
    branch_ref: str | None = None
    branch: str | None = None
    detached: bool = False
    bare: bool = False
    locked: bool = False
    lock_reason: str | None = None
    prunable: bool = False
    prunable_reason: str | None = None
    is_main: bool = False


def parse_worktree_list_porcelain(output: str) -> list[WorktreeEntry]:
    """Parse `git worktree list --porcelain` stdout into structured entries."""
    entries: list[WorktreeEntry] = []
    current: WorktreeEntry | None = None

    for raw_line in output.splitlines():
        line = raw_line.rstrip("\r\n")
        if not line.strip():
            if current is not None:
                entries.append(current)
                current = None
            continue

        if line.startswith("worktree "):
            if current is not None:
                entries.append(current)
            current = WorktreeEntry(path=line[len("worktree ") :].strip())
        elif current is None:
            continue
        elif line.startswith("HEAD "):
            current.head = line[len("HEAD ") :].strip()
        elif line.startswith("branch "):
            ref = line[len("branch ") :].strip()
            current.branch_ref = ref
            prefix = "refs/heads/"
            current.branch = ref[len(prefix) :] if ref.startswith(prefix) else ref
        elif line == "detached":
            current.detached = True
        elif line == "bare":
            current.bare = True
        elif line == "locked":
            current.locked = True
        elif line.startswith("locked "):
            current.locked = True
            current.lock_reason = line[len("locked ") :].strip() or None
        elif line == "prunable":
            current.prunable = True
        elif line.startswith("prunable "):
            current.prunable = True
            current.prunable_reason = line[len("prunable ") :].strip() or None

    if current is not None:
        entries.append(current)

    if entries:
        # Git guarantees the main working tree is always listed first.
        entries[0].is_main = True

    return entries


def parse_status_porcelain(
    output: str,
) -> tuple[list[dict[str, str]], list[str]]:
    """Parse `git status --porcelain=v1` output.

    Returns (dirty_entries, ignored_local_entries).
    Tracked modifications always count as dirty; untracked (`??`) paths inside
    `.local` or ending with `.local` are ignored for cleanliness checks.
    """
    dirty_entries: list[dict[str, str]] = []
    ignored_local_entries: list[str] = []

    for raw_line in output.splitlines():
        line = raw_line.rstrip("\r\n")
        if len(line) < 4:
            continue
        xy = line[:2]
        if xy == "!!":
            continue
        path_field = line[3:]
        if " -> " in path_field and xy != "??":
            # Keep full rename display, unquoting if needed.
            display_path = path_field
        else:
            display_path = _unquote_git_path(path_field)

        if xy == "??":
            if is_ignored_local_path(display_path):
                ignored_local_entries.append(display_path)
            else:
                dirty_entries.append({"status": xy, "path": display_path})
        else:
            dirty_entries.append({"status": xy, "path": display_path})

    return dirty_entries, ignored_local_entries


def match_keep_patterns(entry: WorktreeEntry, patterns: Sequence[str]) -> list[str]:
    """Return all --keep-pattern globs matching the worktree path or branch."""
    if not patterns:
        return []

    path_posix = entry.path.replace("\\", "/")
    path_name = Path(entry.path).name
    candidates = [entry.path, path_posix, path_name]
    if entry.branch:
        candidates.append(entry.branch)
    if entry.branch_ref:
        candidates.append(entry.branch_ref)

    matched: list[str] = []
    for pat in patterns:
        pat_norm = pat.replace("\\", "/").lower()
        for cand in candidates:
            cand_norm = cand.replace("\\", "/").lower()
            if fnmatch.fnmatchcase(cand_norm, pat_norm):
                matched.append(pat)
                break
    return matched


def _check_merge_status(
    repo_root: Path,
    base_ref: str,
    entry: WorktreeEntry,
    *,
    runner: GitRunner | None = None,
) -> tuple[str, list[str], list[dict[str, str]], list[str]]:
    """Check whether entry's HEAD/branch is merged into or patch-equivalent with base_ref.

    Returns (merge_status, patch_equivalent_shas, unmerged_commits, notes).
    """
    target = entry.branch_ref or entry.head
    if not target or target == "(initial)":
        return ("unknown", [], [], ["worktree has no resolvable commit"])

    # 1. Direct ancestry check: git merge-base --is-ancestor <target> <base_ref>
    anc = run_git_readonly(
        ["merge-base", "--is-ancestor", target, base_ref],
        repo_root,
        runner=runner,
    )
    if anc.returncode == 0:
        return ("merged_ancestor", [], [], ["commit is an ancestor of base_ref"])

    # 2. Patch-equivalence check: git cherry <base_ref> <target>
    cherry = run_git_readonly(
        ["cherry", base_ref, target],
        repo_root,
        runner=runner,
    )
    if cherry.returncode != 0:
        err = (cherry.stderr or "").strip() or f"git cherry exited {cherry.returncode}"
        return ("unknown", [], [], [f"merge check failed: {err}"])

    patch_eq: list[str] = []
    unmerged_shas: list[str] = []
    for raw_line in cherry.stdout.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("- "):
            patch_eq.append(line[2:].strip())
        elif line.startswith("+ "):
            unmerged_shas.append(line[2:].strip())

    if not unmerged_shas:
        note = (
            "all commits are patch-equivalent in base_ref"
            if patch_eq
            else "no unmerged commits relative to base_ref"
        )
        return ("patch_equivalent", patch_eq, [], [note])

    # 3. Collect commit subjects for unmerged commits
    log_proc = run_git_readonly(
        ["log", "--format=%H\t%s", f"{base_ref}..{target}"],
        repo_root,
        runner=runner,
    )
    subject_by_sha: dict[str, str] = {}
    if log_proc.returncode == 0:
        for raw_line in log_proc.stdout.splitlines():
            if "\t" in raw_line:
                sha, subj = raw_line.split("\t", 1)
                subject_by_sha[sha.strip()] = subj.strip()

    unmerged_commits = [
        {"sha": sha, "subject": subject_by_sha.get(sha, "")}
        for sha in unmerged_shas
    ]
    return (
        "unmerged",
        patch_eq,
        unmerged_commits,
        [f"{len(unmerged_commits)} commit(s) not merged into {base_ref}"],
    )


def audit_worktrees(
    repo: Path,
    *,
    base_ref: str = "main",
    keep_patterns: Sequence[str] = (),
    runner: GitRunner | None = None,
) -> dict[str, Any]:
    """Perform a strictly read-only audit of all git worktrees for `repo`."""
    repo = Path(repo).resolve()

    top_proc = run_git_readonly(
        ["rev-parse", "--show-toplevel"], repo, runner=runner
    )
    if top_proc.returncode != 0:
        raise GitCommandError(
            f"Not a valid git repository: {repo} ({top_proc.stderr.strip()})"
        )
    repo_root = Path(top_proc.stdout.strip()).resolve()

    base_proc = run_git_readonly(
        ["rev-parse", "--verify", f"{base_ref}^{{commit}}"],
        repo_root,
        runner=runner,
    )
    if base_proc.returncode != 0:
        raise GitCommandError(
            f"Cannot resolve base ref {base_ref!r} in {repo_root}: {base_proc.stderr.strip()}"
        )
    base_commit = base_proc.stdout.strip()

    wt_proc = run_git_readonly(
        ["worktree", "list", "--porcelain"], repo_root, runner=runner
    )
    if wt_proc.returncode != 0:
        raise GitCommandError(
            f"git worktree list failed: {wt_proc.stderr.strip()}"
        )

    entries = parse_worktree_list_porcelain(wt_proc.stdout)
    repo_root_key = _normalize_path_key(str(repo_root))

    records: list[dict[str, Any]] = []
    main_record: dict[str, Any] | None = None

    for idx, entry in enumerate(entries):
        entry_key = _normalize_path_key(entry.path)
        is_main = entry.is_main or idx == 0 or entry.bare or (entry_key == repo_root_key)
        entry.is_main = is_main

        if is_main:
            rec = {
                "path": entry.path,
                "head": entry.head,
                "branch": entry.branch,
                "branch_ref": entry.branch_ref,
                "detached": entry.detached,
                "bare": entry.bare,
                "locked": entry.locked,
                "lock_reason": entry.lock_reason,
                "prunable": entry.prunable,
                "prunable_reason": entry.prunable_reason,
                "is_main": True,
                "is_dirty": False,
                "dirty_entries": [],
                "ignored_local_entries": [],
                "merge_status": "main_worktree",
                "patch_equivalent_commits": [],
                "unmerged_commits": [],
                "matched_keep_patterns": [],
                "classification": "main_worktree",
                "reasons": ["main repository worktree is always protected"],
            }
            main_record = rec
            records.append(rec)
            continue

        matched_patterns = match_keep_patterns(entry, keep_patterns)
        reasons: list[str] = []

        # Inspect working tree status (fail-closed if inaccessible).
        wt_path = Path(entry.path)
        status_ok = False
        dirty_entries: list[dict[str, str]] = []
        ignored_local_entries: list[str] = []

        if entry.prunable or (runner is None and not wt_path.exists()):
            reasons.append("worktree path is missing or marked prunable")
        else:
            st_proc = run_git_readonly(
                ["status", "--porcelain=v1", "-uall"],
                wt_path,
                runner=runner,
            )
            if st_proc.returncode == 0:
                status_ok = True
                dirty_entries, ignored_local_entries = parse_status_porcelain(
                    st_proc.stdout
                )
            else:
                err = (st_proc.stderr or "").strip() or f"exit {st_proc.returncode}"
                reasons.append(f"git status failed (fail-closed): {err}")

        is_dirty = len(dirty_entries) > 0
        if is_dirty:
            reasons.append(
                f"{len(dirty_entries)} uncommitted/untracked non-.local item(s)"
            )

        merge_status, patch_eq, unmerged_commits, merge_notes = _check_merge_status(
            repo_root, base_ref, entry, runner=runner
        )
        reasons.extend(merge_notes)

        if matched_patterns:
            reasons.append(
                f"matched --keep-pattern: {', '.join(matched_patterns)}"
            )
        if entry.locked:
            lock_note = f"worktree is locked ({entry.lock_reason})" if entry.lock_reason else "worktree is locked"
            reasons.append(lock_note)

        # Classification priority (strictly fail-closed):
        # 1. dirty_protected (any uncommitted/untracked non-.local change)
        # 2. keep_protected (explicit --keep-pattern or git-locked worktree)
        # 3. unmerged_protected (unmerged commits, unknown merge status, or status error)
        # 4. safe_to_prune (verified clean + verified merged/patch-equivalent)
        if is_dirty:
            classification = "dirty_protected"
        elif matched_patterns or entry.locked:
            classification = "keep_protected"
        elif not status_ok or merge_status not in ("merged_ancestor", "patch_equivalent"):
            classification = "unmerged_protected"
        else:
            classification = "safe_to_prune"

        rec = {
            "path": entry.path,
            "head": entry.head,
            "branch": entry.branch,
            "branch_ref": entry.branch_ref,
            "detached": entry.detached,
            "bare": entry.bare,
            "locked": entry.locked,
            "lock_reason": entry.lock_reason,
            "prunable": entry.prunable,
            "prunable_reason": entry.prunable_reason,
            "is_main": False,
            "is_dirty": is_dirty,
            "dirty_entries": dirty_entries,
            "ignored_local_entries": ignored_local_entries,
            "merge_status": merge_status,
            "patch_equivalent_commits": patch_eq,
            "unmerged_commits": unmerged_commits,
            "matched_keep_patterns": matched_patterns,
            "classification": classification,
            "reasons": reasons,
        }
        records.append(rec)

    safe_list = [r for r in records if r["classification"] == "safe_to_prune"]
    dirty_list = [r for r in records if r["classification"] == "dirty_protected"]
    unmerged_list = [r for r in records if r["classification"] == "unmerged_protected"]
    keep_list = [r for r in records if r["classification"] == "keep_protected"]
    non_main_count = sum(1 for r in records if not r["is_main"])

    return {
        "schema": SCHEMA_VERSION,
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "read_only": True,
        "repo_root": str(repo_root),
        "base_ref": base_ref,
        "base_commit": base_commit,
        "keep_patterns": list(keep_patterns),
        "summary": {
            "total_worktrees": len(records),
            "non_main_worktrees": non_main_count,
            "safe_to_prune": len(safe_list),
            "dirty_protected": len(dirty_list),
            "unmerged_protected": len(unmerged_list),
            "keep_protected": len(keep_list),
        },
        "main_worktree": main_record,
        "worktrees": records,
        "safe_to_prune": safe_list,
        "dirty_protected": dirty_list,
        "unmerged_protected": unmerged_list,
        "keep_protected": keep_list,
    }


def _ps_single_quote(value: str) -> str:
    """Safely single-quote a string literal for PowerShell."""
    return "'" + value.replace("'", "''") + "'"


def render_prune_ps1(report: dict[str, Any]) -> str:
    """Render a PowerShell script containing ONLY `safe_to_prune` worktrees.

    Safety invariants:
    - Never includes the main repository path, dirty_protected,
      unmerged_protected, or keep_protected worktrees.
    - Uses plain `git worktree remove` (without `--force`) so Git itself blocks
      removal if changes appear after audit.
    """
    summary = report["summary"]
    main_key = (
        _normalize_path_key(report["main_worktree"]["path"])
        if report.get("main_worktree")
        else _normalize_path_key(report["repo_root"])
    )

    lines = [
        "# =============================================================================",
        "# Worktree Safe-Prune Script (Generated by tools/worktree_audit.py)",
        "#",
        "# [IMPORTANT / 人工复核声明]",
        "# This script was generated by a strictly READ-ONLY audit.",
        "# Please REVIEW every command below carefully before running it manually",
        "# from the main repository root. Removal commands omit force flags so",
        "# Git itself will refuse removal if new uncommitted changes appear.",
        "#",
        f"# Generated (UTC): {report['generated_at']}",
        f"# Base ref:        {report['base_ref']} ({report['base_commit'][:12]})",
        f"# Safe to prune:   {summary['safe_to_prune']}",
        f"# Protected total: {summary['dirty_protected'] + summary['unmerged_protected'] + summary['keep_protected']} "
        f"(dirty={summary['dirty_protected']}, unmerged={summary['unmerged_protected']}, keep={summary['keep_protected']})",
        "# Main worktree and all protected worktrees are strictly excluded.",
        "# =============================================================================",
        "",
        "Set-StrictMode -Version Latest",
        "$ErrorActionPreference = 'Stop'",
        "",
    ]

    safe_items = report.get("safe_to_prune", [])
    emitted = 0
    for item in safe_items:
        # Defensive invariant checks
        if item.get("is_main"):
            raise AssertionError("Refusing to emit main worktree into prune script")
        if item.get("is_dirty"):
            raise AssertionError("Refusing to emit dirty worktree into prune script")
        if item.get("classification") != "safe_to_prune":
            raise AssertionError(
                f"Refusing to emit non-safe classification {item.get('classification')!r}"
            )
        if _normalize_path_key(item["path"]) == main_key:
            raise AssertionError("Refusing to emit path matching main repository")

        branch_label = item.get("branch") or "(detached)"
        merge_status = item.get("merge_status", "unknown")
        lines.append(
            f"# branch={branch_label} | merge_status={merge_status} | head={item.get('head', '')[:12]}"
        )
        lines.append(f"git worktree remove {_ps_single_quote(item['path'])}")
        lines.append("")
        emitted += 1

    if emitted == 0:
        lines.append("# No safe_to_prune worktrees found. Nothing to remove.")
        lines.append("")

    return "\n".join(lines)


def _md_cell(text: str) -> str:
    """Escape text for safe inclusion in a GitHub-Flavored Markdown table cell."""
    return text.replace("|", "\\|").replace("\r", " ").replace("\n", " ").strip()


def _md_code(text: str) -> str:
    """Format text as inline Markdown code safe for table cells."""
    cleaned = _md_cell(text)
    if "`" in cleaned:
        return f"`` {cleaned} ``"
    return f"`{cleaned}`"


def _display_worktree_path(path_str: str, repo_root: str) -> str:
    """Format a worktree path as a concise relative path when practical."""
    if not path_str:
        return ""
    try:
        wt_resolved = Path(path_str).resolve()
        root_resolved = Path(repo_root).resolve()
        rel = os.path.relpath(str(wt_resolved), str(root_resolved))
        rel_posix = rel.replace("\\", "/")
        # Use relative path when it stays nearby (e.g. sibling worktrees ../foo)
        up_levels = sum(1 for part in rel_posix.split("/") if part == "..")
        if up_levels <= 3:
            return rel_posix
    except (OSError, ValueError):
        pass
    return path_str.replace("\\", "/")


def render_markdown_report(report: dict[str, Any]) -> str:
    """Render a human-readable Markdown audit report grouped by classification."""
    summary = report["summary"]
    repo_root = str(report.get("repo_root", ""))
    base_ref = str(report.get("base_ref", ""))
    base_commit = str(report.get("base_commit", ""))
    base_display = f"{base_ref} ({base_commit[:12]})" if base_commit else base_ref
    keep_patterns = report.get("keep_patterns") or []

    lines: list[str] = [
        "# Git Worktree Safety Audit Report (Read-Only)",
        "",
        "> Strictly read-only audit generated by `tools/worktree_audit.py`. "
        "No worktrees or Git refs were modified or deleted.",
        "",
        f"- **Generated (UTC)**: `{report.get('generated_at', '')}`",
        f"- **Repository**: {_md_code(repo_root)}",
        f"- **Base (`base`)**: {_md_code(base_display)}",
        f"- **Keep patterns**: {', '.join(_md_code(p) for p in keep_patterns) if keep_patterns else '_none_'}",
        "",
        "## Summary",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        f"| `base` | {_md_code(base_display)} |",
        f"| `non_main` | {summary['non_main_worktrees']} |",
        f"| `safe_to_prune` | {summary['safe_to_prune']} |",
        f"| `dirty_protected` | {summary['dirty_protected']} |",
        f"| `unmerged_protected` | {summary['unmerged_protected']} |",
        f"| `keep_protected` | {summary['keep_protected']} |",
        "",
    ]

    def _group_items(key: str) -> list[dict[str, Any]]:
        if key in report and isinstance(report[key], list):
            return report[key]
        return [
            w for w in report.get("worktrees", [])
            if not w.get("is_main") and w.get("classification") == key
        ]

    dirty_items = _group_items("dirty_protected")
    if dirty_items or summary.get("dirty_protected", 0) > 0:
        dirty_count = max(len(dirty_items), int(summary.get("dirty_protected", 0)))
        lines.extend(
            [
                f"> **WARNING (`dirty_protected`)**: {dirty_count} worktree(s) have "
                "uncommitted or untracked non-`.local` changes and are strictly "
                "protected from pruning. Inspect, commit, or stash changes before "
                "taking any manual cleanup action.",
                "",
            ]
        )

    lines.append("## Worktrees by Classification")
    lines.append("")

    groups: list[tuple[str, str]] = [
        ("dirty_protected", "Uncommitted / untracked changes — strictly protected."),
        ("unmerged_protected", "Unmerged commits or unverifiable status — protected."),
        ("keep_protected", "Matched `--keep-pattern` or Git-locked — protected."),
        ("safe_to_prune", "Verified clean and merged/patch-equivalent with `base`."),
    ]

    for key, desc in groups:
        items = _group_items(key)
        lines.append(f"### `{key}` ({len(items)})")
        lines.append("")
        lines.append(desc)
        lines.append("")
        if not items:
            lines.append("_None._")
            lines.append("")
            continue

        lines.append("| Branch | Path | Classification | Reasons |")
        lines.append("| --- | --- | --- | --- |")
        for item in items:
            branch_label = item.get("branch") or "(detached)"
            display_path = _display_worktree_path(str(item.get("path", "")), repo_root)
            classification = str(item.get("classification", key))
            reasons_list = [str(r) for r in item.get("reasons", []) if str(r).strip()]
            dirty_entries = item.get("dirty_entries") or []
            if key == "dirty_protected" and dirty_entries:
                preview = ", ".join(
                    f"{d.get('status', '').strip()} {d.get('path', '')}".strip()
                    for d in dirty_entries[:5]
                )
                if len(dirty_entries) > 5:
                    preview += f", +{len(dirty_entries) - 5} more"
                reasons_list.append(f"dirty files: {preview}")
            reason_text = _md_cell("; ".join(reasons_list)) if reasons_list else "-"
            lines.append(
                f"| {_md_code(branch_label)} | {_md_code(display_path)} | "
                f"{_md_code(classification)} | {reason_text} |"
            )
        lines.append("")

    return "\n".join(lines)


def format_console_summary(report: dict[str, Any]) -> str:
    """Format a concise human-readable audit summary."""
    s = report["summary"]
    lines = [
        f"Worktree Audit (read-only) | base={report['base_ref']} ({report['base_commit'][:12]})",
        f"Repo: {report['repo_root']}",
        (
            f"Summary: non_main={s['non_main_worktrees']} | "
            f"safe_to_prune={s['safe_to_prune']} | "
            f"dirty_protected={s['dirty_protected']} | "
            f"unmerged_protected={s['unmerged_protected']} | "
            f"keep_protected={s['keep_protected']}"
        ),
    ]
    for item in report["worktrees"]:
        if item["is_main"]:
            continue
        branch_label = item["branch"] or "(detached)"
        reason_str = "; ".join(item["reasons"])
        lines.append(
            f"  [{item['classification']:18s}] {branch_label:28s} {item['path']} -- {reason_str}"
        )
    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Strictly read-only Git worktree safety audit tool. "
            "Never deletes worktrees or modifies Git state."
        )
    )
    parser.add_argument(
        "--repo",
        type=Path,
        default=Path.cwd(),
        help="Path to the Git repository root (default: current directory).",
    )
    parser.add_argument(
        "--base-ref",
        default="main",
        help="Base branch/ref to check merge status against (default: main).",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        default=None,
        help="Optional path to write the structured JSON audit report.",
    )
    parser.add_argument(
        "--md-out",
        type=Path,
        default=None,
        help="Optional path to write a human-readable Markdown audit report.",
    )
    parser.add_argument(
        "--emit-ps1",
        type=Path,
        default=None,
        help=(
            "Optional path to write a PowerShell script containing ONLY "
            "`git worktree remove` commands for safe_to_prune worktrees."
        ),
    )
    parser.add_argument(
        "--keep-pattern",
        action="append",
        default=[],
        help=(
            "Repeatable glob pattern matching worktree path, directory name, "
            "or branch name to explicitly protect from pruning."
        ),
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    try:
        report = audit_worktrees(
            args.repo,
            base_ref=args.base_ref,
            keep_patterns=args.keep_pattern,
        )
    except (GitCommandError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(format_console_summary(report))

    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        print(f"Wrote JSON report: {args.json_out}")

    if args.md_out is not None:
        md_text = render_markdown_report(report)
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text(md_text, encoding="utf-8")
        print(f"Wrote Markdown report: {args.md_out}")

    if args.emit_ps1 is not None:
        ps1_text = render_prune_ps1(report)
        args.emit_ps1.parent.mkdir(parents=True, exist_ok=True)
        args.emit_ps1.write_text(ps1_text, encoding="utf-8")
        print(f"Wrote PowerShell prune script (review before running): {args.emit_ps1}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
