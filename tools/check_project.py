#!/usr/bin/env python3
"""Project hygiene, schema integrity, binary-leak guard, and test runner."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
FORBIDDEN_SUFFIXES = {
    ".bi",
    ".bin",
    ".img",
    ".raw",
    ".qcow2",
    ".key",
    ".zplugin",
    ".dryrun",
    ".nef",
    ".dng",
    ".log",
    ".sock",
}
REQUIRED_FILES = [
    "AGENTS.md",
    "README.md",
    ".gitignore",
    "config/firmware-c103.json",
    "config/local.example.json",
    "config/upstreams.json",
    "project/roadmap.json",
    "docs/LESSONS-FROM-C102.md",
    "docs/ORCHESTRATION.md",
    "docs/REUSE-MAP.md",
    "docs/ROADMAP.md",
    "tools/verify_inputs.py",
    "tools/dashboard.py",
    "tools/sync_upstreams.py",
    "tools/workpack.py",
    "tools/github_search.py",
    "tools/check_project.py",
    "dashboard/index.html",
    "z502.ps1",
]
VALID_STATUSES = {"todo", "in_progress", "blocked", "done"}


def validate_roadmap_schema(roadmap_path: Path) -> list[str]:
    errors: list[str] = []
    data = json.loads(roadmap_path.read_text(encoding="utf-8"))
    if data.get("schema") != "z502-c103-roadmap/1":
        errors.append(f"Unexpected roadmap schema: {data.get('schema')}")
    milestones = data.get("milestones", [])
    if not milestones:
        errors.append("No milestones defined in roadmap.json")
    seen_ms: set[str] = set()
    seen_tasks: set[str] = set()
    for m in milestones:
        mid = m.get("id", "")
        if not mid or mid in seen_ms:
            errors.append(f"Invalid or duplicate milestone id: {mid!r}")
        seen_ms.add(mid)
        if not m.get("dod"):
            errors.append(f"Milestone {mid} is missing DoD")
        tasks = m.get("tasks", [])
        if not tasks:
            errors.append(f"Milestone {mid} has no tasks")
        for t in tasks:
            tid = t.get("id", "")
            if not tid or tid in seen_tasks:
                errors.append(f"Invalid or duplicate task id: {tid!r}")
            seen_tasks.add(tid)
            if t.get("status") not in VALID_STATUSES:
                errors.append(f"Task {tid} has invalid status: {t.get('status')!r}")
    return errors


def check_forbidden_tracked_files(paths: list[str]) -> list[str]:
    violations: list[str] = []
    for raw in paths:
        norm = raw.replace("\\", "/")
        if norm.startswith(".local/") or "/.local/" in norm:
            violations.append(f"Private .local path must never be tracked: {norm}")
        suffix = Path(norm).suffix.lower()
        if suffix in FORBIDDEN_SUFFIXES:
            violations.append(f"Forbidden binary/private extension tracked: {norm}")
    return violations


def run_git_leak_check(repo_root: Path) -> list[str]:
    if not (repo_root / ".git").exists():
        return ["Not a git repository (.git missing)"]
    tracked = subprocess.run(
        ["git", "-C", str(repo_root), "ls-files"],
        capture_output=True,
        text=True,
        check=False,
    )
    staged = subprocess.run(
        ["git", "-C", str(repo_root), "diff", "--cached", "--name-only"],
        capture_output=True,
        text=True,
        check=False,
    )
    all_paths = sorted(
        {ln.strip() for ln in (tracked.stdout + "\n" + staged.stdout).splitlines() if ln.strip()}
    )
    return check_forbidden_tracked_files(all_paths)


def check_repo(repo_root: Path = REPO_ROOT, run_tests: bool = True) -> tuple[bool, list[str]]:
    errors: list[str] = []
    for rel in REQUIRED_FILES:
        p = repo_root / rel
        if not p.exists() or p.stat().st_size == 0:
            errors.append(f"Missing or empty required file: {rel}")

    roadmap_path = repo_root / "project" / "roadmap.json"
    if roadmap_path.exists():
        errors.extend(validate_roadmap_schema(roadmap_path))

    fw_path = repo_root / "config" / "firmware-c103.json"
    if fw_path.exists():
        fw = json.loads(fw_path.read_text(encoding="utf-8"))
        if fw.get("schema") != "z502-c103-firmware-identity/1":
            errors.append("Invalid firmware-c103.json schema")
        for mod in ("eg", "li", "ex", "loader"):
            if mod not in fw.get("fixed_modules", {}):
                errors.append(f"Missing fixed module definition: {mod}")

    errors.extend(run_git_leak_check(repo_root))

    if run_tests and (repo_root / "tests").exists():
        suite = unittest.defaultTestLoader.discover(str(repo_root / "tests"), pattern="test_*.py")
        runner = unittest.TextTestRunner(verbosity=1)
        res = runner.run(suite)
        if not res.wasSuccessful():
            errors.append(
                f"Unit tests failed: failures={len(res.failures)}, errors={len(res.errors)}"
            )

    return (len(errors) == 0), errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate z502-c103-qemu project integrity.")
    parser.add_argument("--skip-tests", action="store_true", help="Skip unittest execution")
    args = parser.parse_args(argv)

    ok, errors = check_repo(REPO_ROOT, run_tests=not args.skip_tests)
    if ok:
        print("check_project: PASS")
        return 0
    print("check_project: FAIL")
    for err in errors:
        print(f"  ! {err}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
