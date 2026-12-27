#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Static pre-release readiness auditor for z502-c103-qemu.

Performs 5 read-only static checks without invoking git or WSL:
  1. Privacy & large-binary scan across docs/, tools/, tests/, qemu/, README.md
  2. Markdown internal relative link validation across README.md and docs/
  3. Sync & integrity check between project/roadmap.json and dashboard/index.html
  4. Tool-to-unit-test coverage inventory for tools/*.py vs tests/test_*.py
  5. Release bundle exclusion rule verification for tools/release_bundle.py

Exit codes:
  0 - All core checks passed (and strict thresholds satisfied when --strict)
  1 - One or more hard checks failed
"""

from __future__ import annotations

import argparse
import ast
import datetime as dt
import json
import re
import sys
import urllib.parse
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "z502-c103-release-readiness/1"
REPO_ROOT = Path(__file__).resolve().parent.parent

LARGE_BINARY_THRESHOLD_BYTES = 256 * 1024  # 256 KiB
DEFAULT_STRICT_MIN_COVERAGE = 80.0

SKIP_DIR_NAMES: frozenset[str] = frozenset(
    {
        ".git",
        ".local",
        "__pycache__",
        ".venv",
        "venv",
        "build",
        "node_modules",
        ".pytest_cache",
        ".mypy_cache",
    }
)

BINARY_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".bi",
        ".bin",
        ".rom",
        ".raw",
        ".img",
        ".qcow2",
        ".zplugin",
        ".exe",
        ".dll",
        ".so",
        ".dylib",
        ".elf",
        ".o",
        ".a",
        ".zip",
        ".tar",
        ".gz",
        ".7z",
        ".xz",
        ".bz2",
        ".nef",
        ".dng",
        ".jpg",
        ".jpeg",
        ".png",
        ".gif",
        ".bmp",
        ".ppm",
        ".pdf",
        ".pyc",
        ".pyo",
    }
)

TEXT_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".py",
        ".md",
        ".txt",
        ".json",
        ".jsonc",
        ".yaml",
        ".yml",
        ".toml",
        ".ini",
        ".cfg",
        ".c",
        ".h",
        ".cc",
        ".cpp",
        ".hpp",
        ".s",
        ".S",
        ".sh",
        ".bash",
        ".ps1",
        ".bat",
        ".patch",
        ".diff",
        ".html",
        ".htm",
        ".css",
        ".js",
        ".ts",
        ".xml",
        ".svg",
        ".csv",
        ".rst",
        ".gitignore",
        ".gitattributes",
        ".makefile",
    }
)

VALID_TASK_STATUSES: frozenset[str] = frozenset(
    {"todo", "in_progress", "blocked", "done"}
)
REQUIRED_MILESTONE_IDS: tuple[str, ...] = ("M0", "M1", "M2", "M3", "M4", "M5", "M6")

# Build path-leak regexes without embedding literal host paths in source.
# Restrict Windows drive letters to C:..Z: so camera firmware internal FAT
# strings (e.g. A:\RAMDMP_N.BIN) are not false-positived as host paths.
_WIN_DRIVE_RE = re.compile(
    r"(?<![A-Za-z0-9_:/\\])([C-Zc-z]:(?:\\|/)[^\s\"'<>|;,\]\)\`]+)"
)
_WSL_MOUNT_RE = re.compile(
    r"(?<![A-Za-z0-9_])(/mnt/[A-Za-z]/[^\s\"'<>|;,\]\)\`]+)"
)
_UNIX_HOME_RE = re.compile(
    r"(?<![A-Za-z0-9_])(/(?:home|Users)/[A-Za-z0-9._-]+(?:/[^\s\"'<>|;,\]\)\`]+)?)"
)

# Dedicated privacy-guard / path-sanitizer test suites whose assertions
# intentionally embed synthetic host path fixtures to verify redaction.
PRIVACY_FIXTURE_TEST_FILES: frozenset[str] = frozenset(
    {
        "tests/test_audit_m4_final_patches.py",
        "tests/test_docs_links.py",
        "tests/test_he_nef_decode_cli.py",
        "tests/test_m5_regression_matrix.py",
        "tests/test_m5_report_sanitizer.py",
        "tests/test_release_bundle.py",
        "tests/test_verify_all_pipelines.py",
        "tests/test_workpack_status.py",
    }
)

# Line-level opt-out comment for guard-pattern literals inside tools/ or tests/
# (strictly ignored in docs/, README.md, and qemu/ so real leaks cannot bypass).
INLINE_SAMPLE_IGNORE_MARKER = "audit:ignore-sample-path"

_MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
_FENCE_RE = re.compile(r"^\s*(```|~~~)")
_INLINE_CODE_RE = re.compile(r"`[^`]*`")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})?)?$")


def _rel_posix(path: Path, repo_root: Path) -> str:
    try:
        return path.resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _iter_scanned_files(repo_root: Path) -> list[Path]:
    """Collect files under docs/, tools/, tests/, qemu/, and README.md."""
    collected: list[Path] = []
    readme = repo_root / "README.md"
    if readme.is_file():
        collected.append(readme)

    for top_name in ("docs", "tools", "tests", "qemu"):
        top_dir = repo_root / top_name
        if not top_dir.is_dir():
            continue
        stack = [top_dir]
        while stack:
            current = stack.pop()
            try:
                entries = sorted(current.iterdir(), key=lambda p: p.name)
            except OSError:
                continue
            for entry in entries:
                if entry.is_symlink():
                    continue
                if entry.is_dir():
                    if entry.name in SKIP_DIR_NAMES:
                        continue
                    stack.append(entry)
                elif entry.is_file():
                    collected.append(entry)
    collected.sort(key=lambda p: _rel_posix(p, repo_root))
    return collected


def _is_binary_file(path: Path) -> bool:
    """Return True if path appears to be a non-text binary file."""
    suffix = path.suffix.lower()
    if suffix in BINARY_EXTENSIONS:
        return True
    try:
        with path.open("rb") as fh:
            sample = fh.read(8192)
    except OSError:
        return False
    if not sample:
        return False
    if b"\x00" in sample:
        return True
    if suffix in TEXT_EXTENSIONS:
        return False
    try:
        sample.decode("utf-8")
        return False
    except UnicodeDecodeError:
        return True


def _redact_match(kind: str, raw: str) -> str:
    """Sanitize a matched host path so audit reports never echo private paths."""
    if kind == "win_drive_path" and len(raw) >= 2:
        return f"{raw[:2]}<redacted>"
    if kind == "wsl_mount_path" and len(raw) >= 7:
        return f"{raw[:7]}<redacted>"
    if kind == "unix_home_path":
        parts = raw.split("/")
        if len(parts) >= 2:
            return f"/{parts[1]}/<redacted>"
    return "<redacted>"


def check_privacy_and_binaries(repo_root: Path) -> dict[str, Any]:
    """Check 1: Scan for private absolute host paths and large binary files."""
    files = _iter_scanned_files(repo_root)
    large_binaries: list[dict[str, Any]] = []
    path_leaks: list[dict[str, Any]] = []

    patterns: tuple[tuple[str, re.Pattern[str]], ...] = (
        ("win_drive_path", _WIN_DRIVE_RE),
        ("wsl_mount_path", _WSL_MOUNT_RE),
        ("unix_home_path", _UNIX_HOME_RE),
    )

    for path in files:
        rel = _rel_posix(path, repo_root)
        try:
            size = path.stat().st_size
        except OSError:
            continue

        is_bin = _is_binary_file(path)
        if is_bin and size > LARGE_BINARY_THRESHOLD_BYTES:
            large_binaries.append(
                {
                    "file": rel,
                    "size_bytes": size,
                    "threshold_bytes": LARGE_BINARY_THRESHOLD_BYTES,
                }
            )
            continue
        if is_bin:
            continue

        if rel in PRIVACY_FIXTURE_TEST_FILES:
            continue

        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        allow_inline_ignore = rel.startswith(("tools/", "tests/"))
        for lineno, line in enumerate(text.splitlines(), start=1):
            if allow_inline_ignore and INLINE_SAMPLE_IGNORE_MARKER in line:
                continue
            for kind, regex in patterns:
                for match in regex.finditer(line):
                    raw = match.group(1)
                    path_leaks.append(
                        {
                            "file": rel,
                            "line": lineno,
                            "kind": kind,
                            "redacted_sample": _redact_match(kind, raw),
                        }
                    )

    passed = (len(large_binaries) == 0) and (len(path_leaks) == 0)
    return {
        "name": "privacy_and_binary_scan",
        "status": "PASS" if passed else "FAIL",
        "passed": passed,
        "files_scanned": len(files),
        "large_binary_threshold_bytes": LARGE_BINARY_THRESHOLD_BYTES,
        "large_binaries": large_binaries,
        "path_leaks": path_leaks,
        "summary": (
            f"Scanned {len(files)} files: {len(path_leaks)} private path leak(s), "
            f"{len(large_binaries)} large binary file(s) > 256 KiB."
        ),
    }


def _extract_markdown_targets(text: str) -> list[tuple[int, str]]:
    """Extract (lineno, raw_target) pairs from Markdown outside code fences/spans."""
    targets: list[tuple[int, str]] = []
    in_fence = False
    for lineno, line in enumerate(text.splitlines(), start=1):
        if _FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        cleaned_line = _INLINE_CODE_RE.sub("", line)
        for match in _MD_LINK_RE.finditer(cleaned_line):
            raw = match.group(1).strip()
            if raw:
                targets.append((lineno, raw))
    return targets


def _normalize_md_link_target(raw_target: str) -> str | None:
    """Return local relative path portion of a Markdown link, or None if non-local."""
    target = raw_target.strip()
    if target.startswith("<") and ">" in target:
        target = target[1 : target.index(">")].strip()
    else:
        # Strip optional Markdown link title: path "title" or path 'title'
        parts = target.split()
        if parts:
            target = parts[0]

    if not target or target.startswith("#"):
        return None
    lowered = target.lower()
    if re.match(r"^[a-z][a-z0-9+.-]*:", lowered):
        return None
    if target.startswith("//"):
        return None

    # Strip anchor and query string
    target = target.split("#", 1)[0].split("?", 1)[0]
    target = urllib.parse.unquote(target).strip()
    if not target:
        return None
    return target


def check_markdown_links(repo_root: Path) -> dict[str, Any]:
    """Check 2: Validate internal relative Markdown links in README.md and docs/."""
    md_files: list[Path] = []
    readme = repo_root / "README.md"
    if readme.is_file():
        md_files.append(readme)
    docs_dir = repo_root / "docs"
    if docs_dir.is_dir():
        for p in sorted(docs_dir.rglob("*.md")):
            if any(part in SKIP_DIR_NAMES for part in p.parts):
                continue
            if p.is_file():
                md_files.append(p)

    total_links = 0
    broken_links: list[dict[str, Any]] = []
    resolved_root = repo_root.resolve()

    for md_path in md_files:
        rel_src = _rel_posix(md_path, repo_root)
        try:
            text = md_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for lineno, raw_target in _extract_markdown_targets(text):
            rel_target = _normalize_md_link_target(raw_target)
            if rel_target is None:
                continue
            total_links += 1
            if rel_target.startswith("/"):
                candidate = (resolved_root / rel_target.lstrip("/")).resolve()
            else:
                candidate = (md_path.parent / rel_target).resolve()
            if not candidate.exists():
                broken_links.append(
                    {
                        "file": rel_src,
                        "line": lineno,
                        "target": rel_target,
                    }
                )

    passed = len(broken_links) == 0
    return {
        "name": "markdown_relative_links",
        "status": "PASS" if passed else "FAIL",
        "passed": passed,
        "files_checked": len(md_files),
        "links_checked": total_links,
        "broken_links": broken_links,
        "summary": (
            f"Checked {total_links} relative link(s) across {len(md_files)} Markdown file(s): "
            f"{len(broken_links)} broken."
        ),
    }


def _extract_dashboard_state(html_text: str) -> dict[str, Any] | None:
    """Extract embedded `let STATE = {...};` JSON object from dashboard HTML if present."""
    match = re.search(r"let\s+STATE\s*=\s*(\{.*?\})\s*;", html_text, re.DOTALL)
    if not match:
        return None
    try:
        data = json.loads(match.group(1))
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        return None


def check_roadmap_and_dashboard(repo_root: Path) -> dict[str, Any]:
    """Check 3: Validate project/roadmap.json and dashboard/index.html sync."""
    roadmap_path = repo_root / "project" / "roadmap.json"
    dashboard_path = repo_root / "dashboard" / "index.html"
    issues: list[str] = []

    updated_at: str | None = None
    total_tasks = 0
    milestone_ids: list[str] = []

    if not roadmap_path.is_file():
        issues.append("Missing project/roadmap.json")
    else:
        try:
            roadmap = json.loads(roadmap_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            issues.append(f"Failed to parse project/roadmap.json: {exc}")
            roadmap = None

        if roadmap is not None:
            if not isinstance(roadmap, dict):
                issues.append("project/roadmap.json root must be a JSON object")
            else:
                proj = roadmap.get("project")
                if isinstance(proj, dict):
                    raw_updated = proj.get("updated_at")
                else:
                    raw_updated = roadmap.get("updated_at")
                if not isinstance(raw_updated, str) or not _ISO_DATE_RE.match(raw_updated.strip()):
                    issues.append(f"Invalid or missing updated_at in roadmap.json: {raw_updated!r}")
                else:
                    updated_at = raw_updated.strip()

                milestones = roadmap.get("milestones")
                if not isinstance(milestones, list) or not milestones:
                    issues.append("roadmap.json must define a non-empty milestones list")
                else:
                    seen_ms: set[str] = set()
                    seen_tasks: set[str] = set()
                    for ms in milestones:
                        if not isinstance(ms, dict):
                            issues.append("Milestone entry is not an object")
                            continue
                        mid = ms.get("id")
                        if not isinstance(mid, str) or not mid.strip():
                            issues.append("Milestone missing valid id")
                            continue
                        if mid in seen_ms:
                            issues.append(f"Duplicate milestone id: {mid}")
                        seen_ms.add(mid)
                        milestone_ids.append(mid)
                        tasks = ms.get("tasks")
                        if not isinstance(tasks, list) or not tasks:
                            issues.append(f"Milestone {mid} has no tasks")
                            continue
                        for task in tasks:
                            if not isinstance(task, dict):
                                issues.append(f"Milestone {mid} has non-object task")
                                continue
                            tid = task.get("id")
                            if not isinstance(tid, str) or not tid.strip():
                                issues.append(f"Milestone {mid} has task without id")
                            elif tid in seen_tasks:
                                issues.append(f"Duplicate task id: {tid}")
                            else:
                                seen_tasks.add(tid)
                            status = task.get("status")
                            if status not in VALID_TASK_STATUSES:
                                issues.append(f"Task {tid!r} has invalid status: {status!r}")
                            total_tasks += 1
                    if total_tasks <= 0:
                        issues.append("roadmap.json total task count must be > 0")

    missing_dashboard_milestones: list[str] = []
    if not dashboard_path.is_file():
        issues.append("Missing dashboard/index.html")
    else:
        try:
            html_text = dashboard_path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            issues.append(f"Failed to read dashboard/index.html: {exc}")
            html_text = ""

        if html_text:
            expected_ids = list(REQUIRED_MILESTONE_IDS)
            for mid in milestone_ids:
                if mid not in expected_ids:
                    expected_ids.append(mid)
            for mid in expected_ids:
                if not re.search(rf"(?<![A-Za-z0-9_]){re.escape(mid)}(?![A-Za-z0-9_])", html_text):
                    missing_dashboard_milestones.append(mid)
            if missing_dashboard_milestones:
                issues.append(
                    "dashboard/index.html missing milestone ID(s): "
                    + ", ".join(missing_dashboard_milestones)
                )

            state = _extract_dashboard_state(html_text)
            if state is not None and isinstance(state.get("stats"), dict):
                stats = state["stats"]
                dash_proj = stats.get("project", {})
                dash_updated = dash_proj.get("updated_at") if isinstance(dash_proj, dict) else None
                dash_overall = stats.get("overall", {})
                dash_total = dash_overall.get("total") if isinstance(dash_overall, dict) else None
                if updated_at and dash_updated and dash_updated != updated_at:
                    issues.append(
                        f"dashboard/index.html updated_at ({dash_updated}) != roadmap.json ({updated_at})"
                    )
                if total_tasks > 0 and isinstance(dash_total, int) and dash_total != total_tasks:
                    issues.append(
                        f"dashboard/index.html total tasks ({dash_total}) != roadmap.json ({total_tasks})"
                    )

    passed = len(issues) == 0
    return {
        "name": "roadmap_dashboard_sync",
        "status": "PASS" if passed else "FAIL",
        "passed": passed,
        "updated_at": updated_at,
        "total_tasks": total_tasks,
        "milestone_ids": milestone_ids,
        "missing_dashboard_milestones": missing_dashboard_milestones,
        "issues": issues,
        "summary": (
            f"roadmap.json updated_at={updated_at or 'N/A'}, tasks={total_tasks}, "
            f"milestones={len(milestone_ids)}; {len(issues)} issue(s)."
        ),
    }


def check_tools_test_coverage(
    repo_root: Path,
    strict: bool = False,
    min_coverage: float = DEFAULT_STRICT_MIN_COVERAGE,
) -> dict[str, Any]:
    """Check 4: Inventory tools/*.py coverage by tests/test_*.py."""
    tools_dir = repo_root / "tools"
    tests_dir = repo_root / "tests"

    tool_files: list[Path] = []
    if tools_dir.is_dir():
        for p in sorted(tools_dir.glob("*.py")):
            if p.name == "__init__.py" or p.name.startswith("_"):
                continue
            if p.is_file():
                tool_files.append(p)

    test_files: list[Path] = []
    test_contents: dict[str, str] = {}
    if tests_dir.is_dir():
        for p in sorted(tests_dir.glob("test_*.py")):
            if p.is_file():
                test_files.append(p)
                try:
                    test_contents[p.name] = p.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    test_contents[p.name] = ""

    covered: list[dict[str, Any]] = []
    uncovered: list[str] = []

    for tool_path in tool_files:
        stem = tool_path.stem
        rel_tool = _rel_posix(tool_path, repo_root)
        matched: list[str] = []
        direct_name = f"test_{stem}.py"

        ref_re = re.compile(
            rf"(?<![A-Za-z0-9_]){re.escape(stem)}(?:\.py)?(?![A-Za-z0-9_])"
        )
        for test_name, content in test_contents.items():
            if test_name == direct_name or ref_re.search(content):
                matched.append(f"tests/{test_name}")

        if matched:
            covered.append({"tool": rel_tool, "tests": sorted(set(matched))})
        else:
            uncovered.append(rel_tool)

    total = len(tool_files)
    cov_pct = (len(covered) / total * 100.0) if total > 0 else 100.0

    if strict:
        passed = cov_pct >= min_coverage
        status = "PASS" if passed else "FAIL"
    else:
        passed = True
        status = "PASS" if len(uncovered) == 0 else "WARN"

    return {
        "name": "tools_test_coverage",
        "status": status,
        "passed": passed,
        "strict": strict,
        "min_coverage_percent": min_coverage,
        "total_tools": total,
        "covered_count": len(covered),
        "uncovered_count": len(uncovered),
        "coverage_percent": round(cov_pct, 1),
        "covered_tools": covered,
        "uncovered_tools": uncovered,
        "summary": (
            f"{len(covered)}/{total} tools ({cov_pct:.1f}%) matched by tests/test_*.py"
            + (f" (strict threshold {min_coverage:.1f}%)" if strict else " (advisory)")
            + "."
        ),
    }


def _collect_string_literals(source: str) -> set[str]:
    """Collect all string constant literals from Python source via AST."""
    literals: set[str] = set()
    try:
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                literals.add(node.value)
    except SyntaxError:
        pass
    return literals


def check_release_bundle_config(repo_root: Path) -> dict[str, Any]:
    """Check 5: Verify tools/release_bundle.py exists and covers required exclusions."""
    bundle_path = repo_root / "tools" / "release_bundle.py"
    required_rules: tuple[tuple[str, tuple[str, ...]], ...] = (
        (".local", (".local", ".local/", "*.local")),
        ("*.bi", (".bi", "*.bi")),
        ("*.bin", (".bin", "*.bin")),
        ("*.img", (".img", "*.img")),
    )

    if not bundle_path.is_file():
        return {
            "name": "release_bundle_config",
            "status": "FAIL",
            "passed": False,
            "file": "tools/release_bundle.py",
            "exists": False,
            "covered_rules": [],
            "missing_rules": [label for label, _ in required_rules],
            "summary": "Missing tools/release_bundle.py.",
        }

    try:
        source = bundle_path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return {
            "name": "release_bundle_config",
            "status": "FAIL",
            "passed": False,
            "file": "tools/release_bundle.py",
            "exists": True,
            "covered_rules": [],
            "missing_rules": [label for label, _ in required_rules],
            "summary": f"Failed to read tools/release_bundle.py: {exc}",
        }

    literals = _collect_string_literals(source)
    covered_rules: list[str] = []
    missing_rules: list[str] = []

    for label, tokens in required_rules:
        found = any(tok in literals for tok in tokens) or any(
            re.search(rf"['\"]{re.escape(tok)}['\"]", source) for tok in tokens
        )
        if found:
            covered_rules.append(label)
        else:
            missing_rules.append(label)

    passed = len(missing_rules) == 0
    return {
        "name": "release_bundle_config",
        "status": "PASS" if passed else "FAIL",
        "passed": passed,
        "file": "tools/release_bundle.py",
        "exists": True,
        "covered_rules": covered_rules,
        "missing_rules": missing_rules,
        "summary": (
            f"tools/release_bundle.py covers {len(covered_rules)}/{len(required_rules)} "
            f"required rules; missing: {', '.join(missing_rules) if missing_rules else 'none'}."
        ),
    }


def run_audit(
    repo_root: Path,
    strict: bool = False,
    min_coverage: float = DEFAULT_STRICT_MIN_COVERAGE,
) -> dict[str, Any]:
    """Run all 5 static release-readiness checks and return a structured report."""
    resolved_root = repo_root.resolve()
    checks = [
        check_privacy_and_binaries(resolved_root),
        check_markdown_links(resolved_root),
        check_roadmap_and_dashboard(resolved_root),
        check_tools_test_coverage(resolved_root, strict=strict, min_coverage=min_coverage),
        check_release_bundle_config(resolved_root),
    ]
    overall_passed = all(c["passed"] for c in checks)
    return {
        "schema": SCHEMA_VERSION,
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "repo_name": resolved_root.name,
        "strict": strict,
        "overall_status": "PASS" if overall_passed else "FAIL",
        "passed": overall_passed,
        "checks": checks,
    }


def render_markdown_report(report: dict[str, Any]) -> str:
    """Render a concise Markdown audit report (no raw host paths)."""
    lines: list[str] = [
        f"# Release Readiness Audit — {report['repo_name']}",
        "",
        f"- **Schema**: `{report['schema']}`",
        f"- **Generated (UTC)**: `{report['generated_at']}`",
        f"- **Mode**: `{'strict' if report['strict'] else 'standard'}`",
        f"- **Overall**: **{report['overall_status']}**",
        "",
        "## Check Summary",
        "",
        "| Check | Status | Details |",
        "| --- | --- | --- |",
    ]
    for chk in report["checks"]:
        lines.append(f"| `{chk['name']}` | **{chk['status']}** | {chk['summary']} |")

    # Append compact finding details if any check has issues or warnings
    for chk in report["checks"]:
        name = chk["name"]
        if name == "privacy_and_binary_scan":
            if chk["large_binaries"] or chk["path_leaks"]:
                lines.append("")
                lines.append(f"### Findings: `{name}`")
                for b in chk["large_binaries"][:20]:
                    lines.append(f"- Large binary: `{b['file']}` ({b['size_bytes']} B)")
                for leak in chk["path_leaks"][:20]:
                    lines.append(
                        f"- Path leak: `{leak['file']}:{leak['line']}` "
                        f"[{leak['kind']}] `{leak['redacted_sample']}`"
                    )
                if len(chk["path_leaks"]) > 20:
                    lines.append(f"- ... and {len(chk['path_leaks']) - 20} more path leak(s)")
        elif name == "markdown_relative_links" and chk["broken_links"]:
            lines.append("")
            lines.append(f"### Findings: `{name}`")
            for br in chk["broken_links"][:20]:
                lines.append(f"- Broken link: `{br['file']}:{br['line']}` -> `{br['target']}`")
        elif name == "roadmap_dashboard_sync" and chk["issues"]:
            lines.append("")
            lines.append(f"### Findings: `{name}`")
            for issue in chk["issues"]:
                lines.append(f"- {issue}")
        elif name == "tools_test_coverage" and chk["uncovered_tools"]:
            lines.append("")
            lines.append(f"### Uncovered Tools ({chk['uncovered_count']})")
            for tool in chk["uncovered_tools"]:
                lines.append(f"- `{tool}`")
        elif name == "release_bundle_config" and chk["missing_rules"]:
            lines.append("")
            lines.append(f"### Findings: `{name}`")
            lines.append("- Missing exclusion rules: " + ", ".join(chk["missing_rules"]))

    return "\n".join(lines) + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Static pre-release readiness auditor for z502-c103-qemu."
    )
    parser.add_argument(
        "--repo",
        type=Path,
        default=REPO_ROOT,
        help="Path to repository root directory (default: auto-detected).",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        default=None,
        help="Optional output path for JSON audit report.",
    )
    parser.add_argument(
        "--md-out",
        type=Path,
        default=None,
        help="Optional output path for Markdown audit report.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Enable strict mode (fail when tool test coverage is below --min-coverage).",
    )
    parser.add_argument(
        "--min-coverage",
        type=float,
        default=DEFAULT_STRICT_MIN_COVERAGE,
        help=f"Minimum tool coverage percent in --strict mode (default: {DEFAULT_STRICT_MIN_COVERAGE}).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    report = run_audit(
        repo_root=args.repo,
        strict=args.strict,
        min_coverage=args.min_coverage,
    )

    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    if args.md_out is not None:
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text(render_markdown_report(report), encoding="utf-8")

    print(f"audit_release_readiness: {report['overall_status']}")
    for chk in report["checks"]:
        print(f"  [{chk['status']}] {chk['name']}: {chk['summary']}")

    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
