#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Run host contracts or QEMU integration suites and write local reports."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
WSL_QUICK = (
    ("smoke_z502.py", "--count"),
    ("sd_z502.py",),
    ("sensor_z502.py",),
    ("tenc_z502.py",),
    ("reset_z502.py",),
    ("still_z502.py",),
)
WSL_FULL = (
    "inputs_z502.py",
    "touch_eye_z502.py",
    "battery_z502.py",
    "mode_dial_z502.py",
    "m5_hud_z502.py",
    "m2_menu_regression.py",
    "m3_lens_sd_lv.py",
    "webui_z502_e2e.py",
    "shutdown_z502.py",
)
WSL_FULL_EXTRA_TAGS: dict[str, tuple[str, ...]] = {
    "m5_hud_z502.py": ("m5",),
    "shutdown_z502.py": ("m4",),
}
V18_ZPLUGIN_ENV = "Z502_V18_ZPLUGIN"
V18_OVERLAY_EG_ENV = "Z502_V18_OVERLAY_EG"


@dataclass(frozen=True)
class Suite:
    name: str
    tags: tuple[str, ...]
    command: tuple[str, ...]
    skip_reason: str | None = None


@dataclass(frozen=True)
class Result:
    suite: Suite
    status: str
    exit_code: int | None
    duration_s: float
    error: str | None = None

    def as_record(self) -> dict:
        return {
            "name": self.suite.name,
            "tags": self.suite.tags,
            "command": self.suite.command,
            "status": self.status,
            "exit_code": self.exit_code,
            "duration_s": self.duration_s,
            "error": self.error,
        }


def registered_suites(root: Path) -> list[Suite]:
    """Use the same host test filename pattern as check_project.py."""
    check_path = "tools/check_project.py"
    host = ("host-only", "host")
    suites = [Suite(check_path, host, (sys.executable, check_path, "--skip-tests"))]
    for path in sorted((root / "tests").glob("test_*.py")):
        suites.append(Suite(
            path.relative_to(root).as_posix(),
            host,
            (sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", path.name),
        ))

    python3 = ("wsl.exe", "--exec", "python3") if os.name == "nt" else ("python3",)
    for filename, *args in WSL_QUICK:
        path = f"tests/{filename}"
        suites.append(Suite(path, ("wsl-quick", "wsl-full", "wsl"), (*python3, path, *args)))
    for filename in WSL_FULL:
        path = f"tests/{filename}"
        tags = ("wsl-full", "wsl", *WSL_FULL_EXTRA_TAGS.get(filename, ()))
        suites.append(Suite(path, tags, (*python3, path)))

    v18_path = "tests/m5_v18_hud_live.py"
    v18_zplugin = os.environ.get(V18_ZPLUGIN_ENV, "").strip()
    v18_overlay = os.environ.get(V18_OVERLAY_EG_ENV, "").strip()
    if v18_zplugin:
        v18_command = (*python3, v18_path, "--zplugin", v18_zplugin)
        v18_skip = None
    elif v18_overlay:
        v18_command = (*python3, v18_path, "--overlay-eg", v18_overlay)
        v18_skip = None
    else:
        v18_command = (*python3, v18_path)
        v18_skip = f"set {V18_ZPLUGIN_ENV} or {V18_OVERLAY_EG_ENV} to run {v18_path}"
    suites.append(Suite(v18_path, ("wsl", "m5", "optional"), v18_command, skip_reason=v18_skip))
    return suites


def _matches_mode(suite: Suite, mode: str, include_optional: bool) -> bool:
    if mode in suite.tags:
        return True
    if mode == "wsl-full" and include_optional and "wsl" in suite.tags and "optional" in suite.tags:
        return True
    return False


def select_suites(
    suites: list[Suite],
    *,
    mode: str | None,
    tags: tuple[str, ...],
    include_optional: bool,
) -> list[Suite]:
    selected: list[Suite] = []
    explicit_optional = include_optional or ("optional" in tags) or ("m5" in tags)
    for suite in suites:
        is_optional = "optional" in suite.tags
        if tags:
            if not any(tag in suite.tags for tag in tags):
                continue
            if mode is not None and not _matches_mode(suite, mode, include_optional):
                continue
            if is_optional and not explicit_optional:
                continue
            selected.append(suite)
        else:
            effective_mode = mode or "host-only"
            if not _matches_mode(suite, effective_mode, include_optional):
                continue
            if is_optional and not include_optional:
                continue
            selected.append(suite)
    return selected


def run_suite(suite: Suite, root: Path, dry_run: bool) -> Result:
    command = (
        subprocess.list2cmdline(suite.command)
        if os.name == "nt"
        else shlex.join(suite.command)
    )
    if suite.skip_reason:
        prefix = "[DRY-RUN][SKIPPED]" if dry_run else "[SKIPPED]"
        print(f"{prefix} {suite.name}: {suite.skip_reason}", flush=True)
        return Result(suite, "skipped", None, 0.0, suite.skip_reason)

    print(f"[{'DRY-RUN' if dry_run else 'RUN'}] {command}", flush=True)
    if dry_run:
        return Result(suite, "dry-run", None, 0.0)

    started = perf_counter()
    try:
        completed = subprocess.run(suite.command, cwd=root, check=False)
    except OSError as exc:
        result = Result(suite, "fail", None, perf_counter() - started, str(exc))
        print(f"[FAIL] {suite.name}: {exc}", file=sys.stderr, flush=True)
        return result

    status = "pass" if completed.returncode == 0 else "fail"
    result = Result(suite, status, completed.returncode, perf_counter() - started)
    print(f"[{status.upper()}] {suite.name} ({result.duration_s:.3f}s)", flush=True)
    return result


def markdown_report(report: dict) -> str:
    lines = [
        "# Smoke suite report",
        "",
        f"- Started (UTC): {report['started_at']}",
        f"- Mode: `{report['mode']}`",
    ]
    if report.get("tags"):
        lines.append(f"- Tags: `{', '.join(report['tags'])}`")
    lines.extend([
        f"- Status: **{report['status']}**",
        "",
        "| Suite | Exit code | Duration (s) | Status |",
        "| --- | ---: | ---: | --- |",
    ])
    for record in report["suites"]:
        name = record["name"].replace("|", r"\|")
        exit_code = record["exit_code"]
        lines.append(
            f"| {name} | {'—' if exit_code is None else exit_code} | "
            f"{record['duration_s']:.3f} | {record['status']} |"
        )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--list", action="store_true", help="List every suite and its mode tags")
    mode.add_argument(
        "--host-only", dest="mode", action="store_const", const="host-only",
        help="Run project hygiene and host unittests (default)",
    )
    mode.add_argument(
        "--wsl-quick", dest="mode", action="store_const", const="wsl-quick",
        help="Run quick QEMU integration suites",
    )
    mode.add_argument(
        "--wsl-full", dest="mode", action="store_const", const="wsl-full",
        help="Run quick and full QEMU integration suites",
    )
    parser.set_defaults(mode=None)
    parser.add_argument(
        "--tag", dest="tags", action="append", default=[],
        help="Filter suites by tag (repeatable, e.g. --tag m5 --tag host)",
    )
    parser.add_argument(
        "--include-optional", action="store_true",
        help="Include optional suites (such as m5_v18_hud_live.py)",
    )
    parser.add_argument("--dry-run", action="store_true", help="Report commands without running them")
    parser.add_argument("--json-out", type=Path, help="JSON path (default: .local/reports/)")
    parser.add_argument("--md-out", type=Path, help="Markdown path (default: .local/reports/)")
    args = parser.parse_args(argv)

    suites = registered_suites(ROOT)
    selected_tags = tuple(dict.fromkeys(tag.strip() for tag in args.tags))
    known_tags = sorted({tag for suite in suites for tag in suite.tags})
    unknown_tags = [tag for tag in selected_tags if tag not in known_tags]
    if unknown_tags:
        print(
            f"Unknown tag(s): {', '.join(unknown_tags)}. "
            f"Available tags: {', '.join(known_tags)}",
            file=sys.stderr,
        )
        return 2

    if args.list:
        listed = (
            select_suites(
                suites,
                mode=None,
                tags=selected_tags,
                include_optional=args.include_optional,
            )
            if selected_tags
            else suites
        )
        for suite in listed:
            print(f"{suite.name}\t{','.join(suite.tags)}")
        return 0

    if selected_tags:
        mode_label = (
            f"{args.mode}-tag-{'-'.join(selected_tags)}"
            if args.mode
            else f"tag-{'-'.join(selected_tags)}"
        )
    else:
        mode_label = args.mode or "host-only"

    started = datetime.now(timezone.utc)
    basename = f"smoke-{mode_label}-{started:%Y%m%dT%H%M%S%fZ}"
    report_dir = ROOT / ".local" / "reports"
    json_out = args.json_out or (report_dir / f"{basename}.json")
    md_out = args.md_out or (report_dir / f"{basename}.md")
    if json_out.resolve() == md_out.resolve():
        parser.error("--json-out and --md-out must point to different files")

    chosen = select_suites(
        suites,
        mode=args.mode,
        tags=selected_tags,
        include_optional=args.include_optional,
    )
    results = [run_suite(suite, ROOT, args.dry_run) for suite in chosen]
    failed = sum(result.status == "fail" for result in results)
    skipped = sum(result.status == "skipped" for result in results)
    status = "dry-run" if args.dry_run else ("fail" if failed else "pass")
    report = {
        "started_at": started.isoformat(),
        "mode": mode_label,
        "tags": list(selected_tags),
        "status": status,
        "suites": [result.as_record() for result in results],
    }
    report_failed = False
    for path, content in (
        (json_out, json.dumps(report, indent=2, ensure_ascii=False) + "\n"),
        (md_out, markdown_report(report)),
    ):
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        except OSError as exc:
            print(f"Cannot write report {path}: {exc}", file=sys.stderr)
            report_failed = True
        else:
            print(f"Report: {path}")

    summary = f"{len(results)} suites, {failed} failed"
    if skipped:
        summary += f", {skipped} skipped"
    print(f"Smoke suite: {status.upper()} ({summary})")
    return int(bool(failed) or report_failed)


if __name__ == "__main__":
    raise SystemExit(main())
