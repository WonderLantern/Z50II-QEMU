#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Privacy-safe acceptance & release bundle generator for z502-c103-qemu.

Aggregates:
  - Milestone progress from project/roadmap.json (core M0-M5 vs optional M6 vs all)
  - Patch-stack SHA-256 integrity inventory (qemu/*.patch + qemu/hw/arm/nikon-z502-*.h)
  - Optional acceptance JSON reports (--report kind=json_path, repeatable)

Generates self-contained, offline-viewable artifacts:
  - summary.json
  - summary.md
  - index.html
  - Optional z502-c103-acceptance-bundle.zip (--zip)

Enforces strict privacy by default (--strict-privacy):
  - Rejects forbidden binary/firmware extensions (.bi/.bin/.rom/.raw/.img/.qcow2/.zplugin)
  - Redacts Windows/WSL/home absolute paths to repo-relative or sanitized placeholders.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "z502-c103-release-bundle/1"
REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ROADMAP_REL = Path("project") / "roadmap.json"
DEFAULT_OUT_DIR_REL = Path(".local") / "releases" / "bundle"
ZIP_FILENAME = "z502-c103-acceptance-bundle.zip"

VALID_STATUSES = ("todo", "in_progress", "blocked", "done")

FORBIDDEN_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".bi",
        ".bin",
        ".rom",
        ".raw",
        ".img",
        ".qcow2",
        ".zplugin",
    }
)

# Regex patterns for private host path detection & redaction.
# Matches Windows drive paths such as <DRIVE>:\<user>\... or <DRIVE>:/<dir>/...
_WIN_DRIVE_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_])([A-Za-z]:(?:\\|/)[^\s\"'<>|;,\]\)]*)"
)
# Matches WSL mount paths such as /mnt/<drive>/<dir>/...
_WSL_MOUNT_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_])(/mnt/[A-Za-z]/[^\s\"'<>|;,\]\)]*)"
)
# Matches Unix/macOS home paths such as /home/<user>/... or /Users/<user>/...
_UNIX_HOME_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_])(/(?:home|Users)/[^/\s\"'<>|;,\]\)]+(?:/[^\s\"'<>|;,\]\)]*)?)"
)

_PASS_STRINGS = frozenset(
    {"PASS", "PASSED", "OK", "SUCCESS", "M4_DOD_PASS", "M5_DOD_PASS", "GREEN"}
)
_FAIL_STRINGS = frozenset(
    {"FAIL", "FAILED", "ERROR", "M4_DOD_FAIL", "M5_DOD_FAIL", "RED"}
)
_SKIP_STRINGS = frozenset({"SKIP", "SKIPPED"})


class BundleError(Exception):
    """Raised when bundle inputs are invalid or fail strict privacy checks."""


class PrivacyViolationError(BundleError):
    """Raised when a forbidden binary file or privacy rule is violated."""


def is_forbidden_path(path: Path) -> bool:
    """Return True if path has a forbidden binary/firmware extension."""
    suffixes = [s.lower() for s in path.suffixes]
    if not suffixes:
        return False
    return suffixes[-1] in FORBIDDEN_EXTENSIONS or any(
        s in FORBIDDEN_EXTENSIONS for s in suffixes
    )


def _normalize_repo_prefixes(repo_root: Path) -> list[str]:
    """Build candidate string prefixes (Windows, POSIX, WSL) for repo_root."""
    resolved = repo_root.resolve()
    raw = str(resolved)
    prefixes: list[str] = []

    def _add(val: str) -> None:
        cleaned = val.rstrip("\\/")
        if cleaned and cleaned not in prefixes:
            prefixes.append(cleaned)

    _add(raw)
    posix_str = raw.replace("\\", "/")
    _add(posix_str)
    win_str = raw.replace("/", "\\")
    _add(win_str)

    # Convert Windows drive path (e.g. <DRIVE>:/<dir>/...) to WSL /mnt/<drive>/...
    m = re.match(r"^([A-Za-z]):/(.*)$", posix_str)
    if m:
        drive = m.group(1).lower()
        rest = m.group(2)
        _add(f"/mnt/{drive}/{rest}")

    # Convert WSL /mnt/<drive>/... to Windows <DRIVE>:/... and <DRIVE>:\...
    m_wsl = re.match(r"^/mnt/([A-Za-z])/(.*)$", posix_str)
    if m_wsl:
        drive = m_wsl.group(1).upper()
        rest = m_wsl.group(2)
        _add(f"{drive}:/{rest}")
        _add(f"{drive}:\\" + rest.replace("/", "\\"))

    # Longest prefixes first for greedy matching
    prefixes.sort(key=len, reverse=True)
    return prefixes


def redact_text(
    text: str,
    repo_root: Path,
    counter: list[int] | None = None,
) -> str:
    """Redact Windows, WSL, and home absolute paths in text.

    Paths inside repo_root are rewritten to '<REPO_ROOT>/<relative_posix_path>'.
    Other host paths are replaced with '<REDACTED_PATH>'.
    """
    if not text:
        return text

    prefixes = _normalize_repo_prefixes(repo_root)
    result = text

    def _bump() -> None:
        if counter is not None:
            counter[0] += 1

    # 1. Replace any repo_root-prefixed paths with <REPO_ROOT>/...
    for prefix in prefixes:
        escaped = re.escape(prefix)
        pattern = re.compile(
            escaped + r"(?:[\\/][^\s\"'<>|;,\]\)]*)?",
            re.IGNORECASE,
        )

        def _repl_repo(match: re.Match[str]) -> str:
            matched = match.group(0)
            tail = matched[len(prefix) :].replace("\\", "/")
            _bump()
            if tail:
                return f"<REPO_ROOT>{tail}"
            return "<REPO_ROOT>"

        result = pattern.sub(_repl_repo, result)

    # 2. Redact remaining Windows drive paths (<DRIVE>:\...)
    def _repl_win(match: re.Match[str]) -> str:
        _bump()
        return "<REDACTED_PATH>"

    result = _WIN_DRIVE_PATH_RE.sub(_repl_win, result)

    # 3. Redact remaining WSL /mnt/<drive>/... paths
    def _repl_wsl(match: re.Match[str]) -> str:
        _bump()
        return "<REDACTED_PATH>"

    result = _WSL_MOUNT_PATH_RE.sub(_repl_wsl, result)

    # 4. Redact Unix/macOS /home/<user>/... or /Users/<user>/... paths
    def _repl_unix_home(match: re.Match[str]) -> str:
        _bump()
        return "<REDACTED_PATH>"

    result = _UNIX_HOME_PATH_RE.sub(_repl_unix_home, result)

    return result


def redact_value(
    value: Any,
    repo_root: Path,
    counter: list[int] | None = None,
) -> Any:
    """Recursively redact all strings (values and dict keys) in JSON-like data."""
    if isinstance(value, str):
        return redact_text(value, repo_root, counter)
    if isinstance(value, list):
        return [redact_value(item, repo_root, counter) for item in value]
    if isinstance(value, dict):
        return {
            (
                redact_text(k, repo_root, counter) if isinstance(k, str) else k
            ): redact_value(v, repo_root, counter)
            for k, v in value.items()
        }
    return value


def find_residual_path_leaks(text: str) -> list[str]:
    """Scan serialized output text for any unredacted private host paths."""
    leaks: list[str] = []
    for regex in (_WIN_DRIVE_PATH_RE, _WSL_MOUNT_PATH_RE, _UNIX_HOME_PATH_RE):
        for m in regex.finditer(text):
            leaks.append(m.group(0))
    return leaks


def sanitize_display_path(path: Path, repo_root: Path) -> str:
    """Return a privacy-safe display path (repo-relative if inside repo, else basename)."""
    try:
        rel = path.resolve().relative_to(repo_root.resolve())
        return rel.as_posix()
    except ValueError:
        return f"<EXTERNAL>/{path.name}"


def load_and_compute_roadmap(
    roadmap_path: Path,
    repo_root: Path,
    strict_privacy: bool = True,
    redaction_counter: list[int] | None = None,
) -> dict[str, Any]:
    """Load roadmap.json, validate structure, and compute core vs all progress."""
    if strict_privacy and is_forbidden_path(roadmap_path):
        raise PrivacyViolationError(
            f"Forbidden binary extension for --roadmap: {roadmap_path.name}"
        )
    if not roadmap_path.exists() or not roadmap_path.is_file():
        raise BundleError(f"Roadmap file not found: {roadmap_path.name}")

    try:
        raw_text = roadmap_path.read_text(encoding="utf-8")
        data = json.loads(raw_text)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BundleError(f"Invalid roadmap JSON ({roadmap_path.name}): {exc}") from exc

    if not isinstance(data, dict):
        raise BundleError("Roadmap JSON root must be an object.")

    milestones_raw = data.get("milestones")
    if not isinstance(milestones_raw, list) or len(milestones_raw) == 0:
        raise BundleError("Roadmap JSON must contain a non-empty 'milestones' list.")

    if strict_privacy:
        data = redact_value(data, repo_root, redaction_counter)
        milestones_raw = data["milestones"]

    all_counts = {s: 0 for s in VALID_STATUSES}
    core_counts = {s: 0 for s in VALID_STATUSES}
    optional_counts = {s: 0 for s in VALID_STATUSES}

    rem_min_all = 0.0
    rem_max_all = 0.0
    rem_min_core = 0.0
    rem_max_core = 0.0
    rem_min_opt = 0.0
    rem_max_opt = 0.0

    current_milestone: str | None = None
    milestones_out: list[dict[str, Any]] = []

    for idx, m in enumerate(milestones_raw):
        if not isinstance(m, dict) or not m.get("id"):
            raise BundleError(f"Milestone at index {idx} is invalid or missing 'id'.")
        tasks = m.get("tasks")
        if not isinstance(tasks, list):
            raise BundleError(f"Milestone {m['id']} must contain a 'tasks' list.")

        counts = {s: 0 for s in VALID_STATUSES}
        category = str(m.get("category", "core"))
        is_core = category == "core"

        for t_idx, t in enumerate(tasks):
            if not isinstance(t, dict):
                raise BundleError(f"Task {t_idx} in milestone {m['id']} must be an object.")
            status = t.get("status")
            if status not in VALID_STATUSES:
                raise BundleError(
                    f"Task {t.get('id', t_idx)} in milestone {m['id']} has invalid status: {status!r}"
                )
            counts[status] += 1
            all_counts[status] += 1
            if is_core:
                core_counts[status] += 1
            else:
                optional_counts[status] += 1

        total = len(tasks)
        done = counts["done"]
        pct = round((done / total * 100.0), 1) if total > 0 else 0.0
        remaining_ratio = ((total - done) / total) if total > 0 else 0.0

        est_min = float(m.get("estimate_days_min", 0) or 0)
        est_max = float(m.get("estimate_days_max", 0) or 0)
        rem_min_all += est_min * remaining_ratio
        rem_max_all += est_max * remaining_ratio
        if is_core:
            rem_min_core += est_min * remaining_ratio
            rem_max_core += est_max * remaining_ratio
        else:
            rem_min_opt += est_min * remaining_ratio
            rem_max_opt += est_max * remaining_ratio

        if current_milestone is None and done < total:
            current_milestone = str(m["id"])

        milestones_out.append(
            {
                "id": str(m["id"]),
                "name": str(m.get("name", m["id"])),
                "short_name": str(m.get("short_name", m.get("name", m["id"]))),
                "category": category,
                "total": total,
                "done": done,
                "in_progress": counts["in_progress"],
                "blocked": counts["blocked"],
                "todo": counts["todo"],
                "counts": counts,
                "percent": pct,
                "estimate_days_min": est_min,
                "estimate_days_max": est_max,
                "dod": str(m.get("dod", "")),
            }
        )

    def _summarize(counts: dict[str, int], rmin: float, rmax: float) -> dict[str, Any]:
        total = sum(counts.values())
        done = counts["done"]
        pct = round((done / total * 100.0), 1) if total > 0 else 0.0
        return {
            "total": total,
            "done": done,
            "in_progress": counts["in_progress"],
            "blocked": counts["blocked"],
            "todo": counts["todo"],
            "counts": counts,
            "percent": pct,
            "remaining_days_min": round(rmin, 1),
            "remaining_days_max": round(rmax, 1),
        }

    project_info = data.get("project", {})
    if not isinstance(project_info, dict):
        project_info = {}

    return {
        "schema": str(data.get("schema", "")),
        "source_path": sanitize_display_path(roadmap_path, repo_root),
        "project": {
            "name": str(project_info.get("name", "Nikon Z50II C1.03 QEMU")),
            "code": str(project_info.get("code", "z502-c103-qemu")),
            "target_camera": str(project_info.get("target_camera", "Nikon Z50II")),
            "target_firmware": str(project_info.get("target_firmware", "C1.03")),
            "qemu_base": str(project_info.get("qemu_base", "")),
            "updated_at": str(project_info.get("updated_at", "")),
        },
        "core": _summarize(core_counts, rem_min_core, rem_max_core),
        "optional": _summarize(optional_counts, rem_min_opt, rem_max_opt),
        "all": _summarize(all_counts, rem_min_all, rem_max_all),
        "current_milestone": current_milestone or "ALL_DONE",
        "milestones": milestones_out,
    }


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def collect_patch_stack(repo_root: Path) -> dict[str, Any]:
    """Collect SHA-256 inventory of qemu/*.patch and qemu/hw/arm/nikon-z502-*.h."""
    qemu_dir = repo_root / "qemu"
    hw_arm_dir = qemu_dir / "hw" / "arm"

    entries: list[dict[str, Any]] = []

    patch_files = sorted(qemu_dir.glob("*.patch")) if qemu_dir.is_dir() else []
    header_files = (
        sorted(hw_arm_dir.glob("nikon-z502-*.h")) if hw_arm_dir.is_dir() else []
    )

    for p in patch_files:
        if p.is_file():
            rel = p.relative_to(repo_root).as_posix()
            entries.append(
                {
                    "path": rel,
                    "kind": "patch",
                    "size_bytes": p.stat().st_size,
                    "sha256": _sha256_file(p),
                }
            )

    for h in header_files:
        if h.is_file():
            rel = h.relative_to(repo_root).as_posix()
            entries.append(
                {
                    "path": rel,
                    "kind": "header",
                    "size_bytes": h.stat().st_size,
                    "sha256": _sha256_file(h),
                }
            )

    entries.sort(key=lambda item: item["path"])

    agg = hashlib.sha256()
    for item in entries:
        agg.update(f"{item['path']}:{item['sha256']}\n".encode("utf-8"))

    return {
        "patch_count": sum(1 for e in entries if e["kind"] == "patch"),
        "header_count": sum(1 for e in entries if e["kind"] == "header"),
        "total_files": len(entries),
        "total_bytes": sum(e["size_bytes"] for e in entries),
        "stack_sha256": agg.hexdigest(),
        "files": entries,
    }


def parse_report_arg(spec: str) -> tuple[str, Path]:
    """Parse --report kind=json_path specification."""
    if "=" not in spec:
        raise BundleError(
            f"Malformed --report argument {spec!r}: expected '<kind>=<json_path>'."
        )
    kind, raw_path = spec.split("=", 1)
    kind = kind.strip()
    raw_path = raw_path.strip()
    if not kind or not raw_path:
        raise BundleError(
            f"Malformed --report argument {spec!r}: both kind and path must be non-empty."
        )
    return kind, Path(raw_path)


def _normalize_verdict_string(raw: str) -> str | None:
    upper = raw.strip().upper()
    if upper in _PASS_STRINGS or upper.endswith("_PASS"):
        return "PASS"
    if upper in _FAIL_STRINGS or upper.endswith("_FAIL"):
        return "FAIL"
    if upper in _SKIP_STRINGS:
        return "SKIP"
    return None


def extract_report_verdict(payload: Any) -> tuple[str, str, str]:
    """Extract (normalized_verdict, raw_verdict, detail) from an acceptance report."""
    if not isinstance(payload, dict):
        return ("UNKNOWN", "non-object", "Top-level JSON is not an object")

    raw_verdict = ""
    normalized: str | None = None

    # 1. Explicit string verdict/status/overall/result fields
    for key in ("verdict", "status", "overall", "result"):
        val = payload.get(key)
        if isinstance(val, str) and val.strip():
            cand = _normalize_verdict_string(val)
            if cand is not None:
                normalized = cand
                raw_verdict = val.strip()
                break

    # 2. Explicit boolean pass/ok fields
    if normalized is None:
        for key in ("pass", "passed", "ok", "M4_DOD_PASS", "M5_DOD_PASS"):
            val = payload.get(key)
            if isinstance(val, bool):
                normalized = "PASS" if val else "FAIL"
                raw_verdict = f"{key}={val}"
                break

    # 3. Nested summary dict
    if normalized is None and isinstance(payload.get("summary"), dict):
        summary = payload["summary"]
        for key in ("verdict", "status", "overall"):
            val = summary.get(key)
            if isinstance(val, str) and val.strip():
                cand = _normalize_verdict_string(val)
                if cand is not None:
                    normalized = cand
                    raw_verdict = val.strip()
                    break
        if normalized is None:
            for key in ("pass", "passed", "ok"):
                val = summary.get(key)
                if isinstance(val, bool):
                    normalized = "PASS" if val else "FAIL"
                    raw_verdict = f"summary.{key}={val}"
                    break
        if normalized is None and isinstance(summary.get("failed"), int):
            failed_n = summary["failed"]
            normalized = "PASS" if failed_n == 0 else "FAIL"
            raw_verdict = f"failed={failed_n}"

    # 4. Results list (e.g. run_smoke_suite.py style)
    if normalized is None and isinstance(payload.get("results"), list) and payload["results"]:
        statuses = [
            str(r.get("status", "")).upper()
            for r in payload["results"]
            if isinstance(r, dict)
        ]
        if statuses:
            failed_n = sum(1 for s in statuses if s in _FAIL_STRINGS)
            passed_n = sum(1 for s in statuses if s in _PASS_STRINGS)
            if failed_n > 0:
                normalized = "FAIL"
            elif passed_n > 0:
                normalized = "PASS"
            raw_verdict = f"{passed_n}/{len(statuses)} passed"

    # 5. Fallback exit_code
    if normalized is None and isinstance(payload.get("exit_code"), int):
        ec = payload["exit_code"]
        normalized = "PASS" if ec == 0 else "FAIL"
        raw_verdict = f"exit_code={ec}"

    if normalized is None:
        normalized = "UNKNOWN"
        raw_verdict = "unknown"

    # Build concise detail string
    detail_parts: list[str] = []
    if isinstance(payload.get("passed_gates"), int) and isinstance(
        payload.get("total_gates"), int
    ):
        detail_parts.append(
            f"gates {payload['passed_gates']}/{payload['total_gates']}"
        )
    if isinstance(payload.get("results"), list):
        total_r = len(payload["results"])
        pass_r = sum(
            1
            for r in payload["results"]
            if isinstance(r, dict)
            and str(r.get("status", "")).upper() in _PASS_STRINGS
        )
        detail_parts.append(f"suites {pass_r}/{total_r}")
    if isinstance(payload.get("summary"), dict):
        s_dict = payload["summary"]
        if isinstance(s_dict.get("passed"), int) and isinstance(s_dict.get("total"), int):
            detail_parts.append(f"checks {s_dict['passed']}/{s_dict['total']}")
    if isinstance(payload.get("message"), str) and payload["message"].strip():
        detail_parts.append(payload["message"].strip()[:120])

    detail = "; ".join(detail_parts) if detail_parts else raw_verdict
    return (normalized, raw_verdict, detail)


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", name.strip())
    cleaned = cleaned.strip("._-") or "report"
    return cleaned


def ingest_reports(
    report_specs: list[str],
    repo_root: Path,
    strict_privacy: bool = True,
    redaction_counter: list[int] | None = None,
) -> tuple[dict[str, Any], list[tuple[str, Any]]]:
    """Validate, load, redact, and summarize all --report inputs."""
    items: list[dict[str, Any]] = []
    redacted_files: list[tuple[str, Any]] = []
    used_names: dict[str, int] = {}

    for spec in report_specs:
        kind, report_path = parse_report_arg(spec)

        if strict_privacy and is_forbidden_path(report_path):
            raise PrivacyViolationError(
                f"Strict privacy blocked forbidden binary file for --report {kind}: {report_path.name}"
            )

        resolved_path = (
            report_path if report_path.is_absolute() else (repo_root / report_path)
        )
        if not resolved_path.exists() or not resolved_path.is_file():
            raise BundleError(
                f"Report file not found for kind={kind!r}: {report_path.name}"
            )

        try:
            raw_bytes = resolved_path.read_bytes()
        except OSError as exc:
            raise BundleError(
                f"Unable to read report file for kind={kind!r}: {exc}"
            ) from exc

        if strict_privacy and b"\x00" in raw_bytes:
            raise PrivacyViolationError(
                f"Strict privacy blocked binary content (NUL bytes) in --report {kind}: {report_path.name}"
            )

        try:
            raw_text = raw_bytes.decode("utf-8")
            payload = json.loads(raw_text)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise BundleError(
                f"Invalid JSON in --report {kind} ({report_path.name}): {exc}"
            ) from exc

        if strict_privacy:
            payload = redact_value(payload, repo_root, redaction_counter)

        verdict, raw_verdict, detail = extract_report_verdict(payload)
        safe_kind = _safe_filename(kind)
        count = used_names.get(safe_kind, 0) + 1
        used_names[safe_kind] = count
        bundle_rel = (
            f"reports/{safe_kind}.json"
            if count == 1
            else f"reports/{safe_kind}_{count}.json"
        )

        serialized = json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
        sha256 = hashlib.sha256(serialized.encode("utf-8")).hexdigest()

        items.append(
            {
                "kind": kind,
                "source_path": sanitize_display_path(resolved_path, repo_root),
                "bundle_file": bundle_rel,
                "verdict": verdict,
                "passed": True if verdict == "PASS" else (False if verdict == "FAIL" else None),
                "raw_verdict": raw_verdict,
                "detail": detail,
                "sha256": sha256,
            }
        )
        redacted_files.append((bundle_rel, serialized))

    passed_n = sum(1 for i in items if i["verdict"] == "PASS")
    failed_n = sum(1 for i in items if i["verdict"] == "FAIL")
    skipped_n = sum(1 for i in items if i["verdict"] == "SKIP")
    unknown_n = sum(1 for i in items if i["verdict"] == "UNKNOWN")

    if not items:
        overall_verdict = "NO_REPORTS"
    elif failed_n > 0:
        overall_verdict = "FAIL"
    elif unknown_n > 0:
        overall_verdict = "PARTIAL"
    else:
        overall_verdict = "PASS"

    summary = {
        "total": len(items),
        "passed": passed_n,
        "failed": failed_n,
        "skipped": skipped_n,
        "unknown": unknown_n,
        "overall_verdict": overall_verdict,
        "items": items,
    }
    return summary, redacted_files


def render_markdown(bundle: dict[str, Any]) -> str:
    """Render concise Markdown release/acceptance summary."""
    proj = bundle["project"]
    rm = bundle["roadmap"]
    ps = bundle["patch_stack"]
    reps = bundle["reports"]
    priv = bundle["privacy"]

    lines: list[str] = [
        f"# {proj['name']} — Acceptance & Release Summary",
        "",
        f"- **Target**: `{proj['target_camera']}` / `{proj['target_firmware']}`",
        f"- **QEMU Base**: `{proj['qemu_base'] or 'N/A'}`",
        f"- **Generated (UTC)**: `{bundle['generated_at']}`",
        f"- **Privacy Audit**: `{'PASS' if priv['passed'] else 'FAIL'}` "
        f"(strict=`{priv['strict_privacy']}`, redactions=`{priv['redactions_applied']}`, "
        f"residual_leaks=`{priv['residual_path_leaks']}`)",
        "",
        "## Milestone Progress",
        "",
        "| Scope | Done | In Progress | Blocked | Todo | Total | Progress | Est. Remaining (days) |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]

    for label, key in (
        ("Core (M0–M5)", "core"),
        ("Optional (M6)", "optional"),
        ("All (M0–M6)", "all"),
    ):
        s = rm[key]
        lines.append(
            f"| {label} | {s['done']} | {s['in_progress']} | {s['blocked']} | "
            f"{s['todo']} | {s['total']} | **{s['percent']:.1f}%** | "
            f"{s['remaining_days_min']:.1f}–{s['remaining_days_max']:.1f} |"
        )

    lines.extend(
        [
            "",
            "| Milestone | Category | Done / Total | Progress | Active | Blocked |",
            "| --- | --- | ---: | ---: | ---: | ---: |",
        ]
    )
    for m in rm["milestones"]:
        lines.append(
            f"| `{m['id']}` {m['short_name']} | {m['category']} | "
            f"{m['done']}/{m['total']} | {m['percent']:.1f}% | "
            f"{m['in_progress']} | {m['blocked']} |"
        )

    lines.extend(["", "## Acceptance Reports", ""])
    if reps["items"]:
        lines.append(
            f"Overall verdict: **`{reps['overall_verdict']}`** "
            f"({reps['passed']} PASS, {reps['failed']} FAIL, {reps['unknown']} UNKNOWN)"
        )
        lines.append("")
        lines.append("| Kind | Badge | Raw Verdict | Details | Bundled File |")
        lines.append("| --- | --- | --- | --- | --- |")
        for item in reps["items"]:
            badge = f"**[{item['verdict']}]**"
            lines.append(
                f"| `{item['kind']}` | {badge} | `{item['raw_verdict']}` | "
                f"{item['detail']} | `{item['bundle_file']}` |"
            )
    else:
        lines.append("_No acceptance reports supplied (`--report kind=path`)._")

    lines.extend(
        [
            "",
            "## Patch-Stack Integrity (SHA-256)",
            "",
            f"- **Patches**: `{ps['patch_count']}` | **Headers**: `{ps['header_count']}` | "
            f"**Total Size**: `{ps['total_bytes']}` bytes",
            f"- **Aggregate Stack SHA-256**: `{ps['stack_sha256']}`",
            "",
            "| File | Kind | Bytes | SHA-256 |",
            "| --- | --- | ---: | --- |",
        ]
    )
    for f in ps["files"]:
        lines.append(
            f"| `{f['path']}` | {f['kind']} | {f['size_bytes']} | `{f['sha256']}` |"
        )
    if not ps["files"]:
        lines.append("| _(none)_ | - | 0 | - |")

    lines.append("")
    return "\n".join(lines)


def _badge_class(verdict: str) -> str:
    if verdict == "PASS":
        return "badge-pass"
    if verdict == "FAIL":
        return "badge-fail"
    if verdict == "SKIP":
        return "badge-skip"
    return "badge-neutral"


def render_html(bundle: dict[str, Any]) -> str:
    """Render a zero-dependency, offline-viewable HTML dashboard."""
    proj = bundle["project"]
    rm = bundle["roadmap"]
    ps = bundle["patch_stack"]
    reps = bundle["reports"]
    priv = bundle["privacy"]

    esc = html.escape

    milestone_rows = []
    for m in rm["milestones"]:
        pct = float(m["percent"])
        milestone_rows.append(
            "<tr>"
            f"<td><code>{esc(m['id'])}</code> {esc(m['short_name'])}</td>"
            f"<td><span class='pill'>{esc(m['category'])}</span></td>"
            f"<td class='num'>{m['done']}/{m['total']}</td>"
            "<td>"
            f"<div class='bar-wrap'><div class='bar-fill' style='width:{pct:.1f}%'></div></div>"
            f"<span class='bar-label'>{pct:.1f}%</span>"
            "</td>"
            f"<td class='num'>{m['in_progress']}</td>"
            f"<td class='num'>{m['blocked']}</td>"
            "</tr>"
        )

    if reps["items"]:
        report_rows = []
        for item in reps["items"]:
            cls = _badge_class(item["verdict"])
            report_rows.append(
                "<tr>"
                f"<td><code>{esc(item['kind'])}</code></td>"
                f"<td><span class='badge {cls}'>{esc(item['verdict'])}</span></td>"
                f"<td><code>{esc(item['raw_verdict'])}</code></td>"
                f"<td>{esc(item['detail'])}</td>"
                f"<td><code>{esc(item['bundle_file'])}</code></td>"
                "</tr>"
            )
        reports_table = (
            "<table><thead><tr>"
            "<th>Kind</th><th>Verdict</th><th>Raw Verdict</th><th>Details</th><th>Bundled Copy</th>"
            "</tr></thead><tbody>"
            + "".join(report_rows)
            + "</tbody></table>"
        )
    else:
        reports_table = "<p class='muted'>No acceptance reports supplied.</p>"

    patch_rows = []
    for f in ps["files"]:
        patch_rows.append(
            "<tr>"
            f"<td><code>{esc(f['path'])}</code></td>"
            f"<td><span class='pill'>{esc(f['kind'])}</span></td>"
            f"<td class='num'>{f['size_bytes']}</td>"
            f"<td><code class='sha'>{esc(f['sha256'])}</code></td>"
            "</tr>"
        )
    if not patch_rows:
        patch_rows.append("<tr><td colspan='4' class='muted'>No patch or header files found.</td></tr>")

    privacy_badge = "badge-pass" if priv["passed"] else "badge-fail"
    privacy_text = "PASS" if priv["passed"] else "FAIL"
    rep_badge = _badge_class(reps["overall_verdict"])

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc(proj['name'])} — Acceptance &amp; Release Bundle</title>
  <style>
    :root {{
      --bg: #0f172a;
      --card: #1e293b;
      --border: #334155;
      --text: #e2e8f0;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --pass: #22c55e;
      --fail: #ef4444;
      --warn: #f59e0b;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      padding: 24px;
      background: var(--bg);
      color: var(--text);
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      line-height: 1.5;
    }}
    .container {{ max-width: 1120px; margin: 0 auto; }}
    header {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: baseline;
      border-bottom: 1px solid var(--border);
      padding-bottom: 14px;
      margin-bottom: 20px;
    }}
    h1 {{ margin: 0; font-size: 1.5rem; }}
    h2 {{ margin: 24px 0 12px; font-size: 1.15rem; color: var(--accent); }}
    .meta {{ color: var(--muted); font-size: 0.9rem; }}
    .kpis {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
      gap: 14px;
      margin-bottom: 20px;
    }}
    .card {{
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 14px 16px;
    }}
    .kpi-label {{ color: var(--muted); font-size: 0.82rem; text-transform: uppercase; letter-spacing: 0.04em; }}
    .kpi-val {{ font-size: 1.5rem; font-weight: 700; margin-top: 4px; }}
    .kpi-sub {{ color: var(--muted); font-size: 0.85rem; margin-top: 2px; }}
    table {{
      width: 100%;
      border-collapse: collapse;
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 8px;
      overflow: hidden;
      font-size: 0.9rem;
    }}
    th, td {{
      padding: 9px 12px;
      border-bottom: 1px solid var(--border);
      text-align: left;
      vertical-align: middle;
    }}
    th {{ background: #162032; color: var(--muted); font-weight: 600; }}
    tr:last-child td {{ border-bottom: none; }}
    .num {{ text-align: right; font-variant-numeric: tabular-nums; }}
    code {{
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 0.85em;
    }}
    .sha {{ word-break: break-all; font-size: 0.78em; color: #cbd5e1; }}
    .badge {{
      display: inline-block;
      padding: 2px 8px;
      border-radius: 999px;
      font-weight: 700;
      font-size: 0.78rem;
    }}
    .badge-pass {{ background: rgba(34, 197, 94, 0.18); color: #86efac; border: 1px solid rgba(34, 197, 94, 0.4); }}
    .badge-fail {{ background: rgba(239, 68, 68, 0.18); color: #fca5a5; border: 1px solid rgba(239, 68, 68, 0.4); }}
    .badge-skip {{ background: rgba(245, 158, 11, 0.18); color: #fcd34d; border: 1px solid rgba(245, 158, 11, 0.4); }}
    .badge-neutral {{ background: rgba(148, 163, 184, 0.18); color: #cbd5e1; border: 1px solid rgba(148, 163, 184, 0.4); }}
    .pill {{
      display: inline-block;
      padding: 1px 7px;
      border-radius: 6px;
      background: #0f172a;
      border: 1px solid var(--border);
      color: var(--muted);
      font-size: 0.78rem;
    }}
    .bar-wrap {{
      display: inline-block;
      width: 110px;
      height: 8px;
      background: #0f172a;
      border-radius: 999px;
      overflow: hidden;
      vertical-align: middle;
      margin-right: 8px;
    }}
    .bar-fill {{
      height: 100%;
      background: var(--accent);
    }}
    .bar-label {{ font-variant-numeric: tabular-nums; font-size: 0.85rem; }}
    .muted {{ color: var(--muted); }}
    footer {{ margin-top: 28px; color: var(--muted); font-size: 0.8rem; text-align: right; }}
  </style>
</head>
<body>
  <div class="container">
    <header>
      <div>
        <h1>{esc(proj['name'])} — Acceptance Bundle</h1>
        <div class="meta">{esc(proj['target_camera'])} · {esc(proj['target_firmware'])} · {esc(proj['qemu_base'])}</div>
      </div>
      <div class="meta">Generated UTC: <code>{esc(bundle['generated_at'])}</code></div>
    </header>

    <section class="kpis">
      <div class="card">
        <div class="kpi-label">Core Progress (M0–M5)</div>
        <div class="kpi-val">{rm['core']['percent']:.1f}%</div>
        <div class="kpi-sub">{rm['core']['done']}/{rm['core']['total']} done · {rm['core']['in_progress']} active</div>
      </div>
      <div class="card">
        <div class="kpi-label">Overall Progress (M0–M6)</div>
        <div class="kpi-val">{rm['all']['percent']:.1f}%</div>
        <div class="kpi-sub">{rm['all']['done']}/{rm['all']['total']} done · focus {esc(rm['current_milestone'])}</div>
      </div>
      <div class="card">
        <div class="kpi-label">Acceptance Reports</div>
        <div class="kpi-val"><span class="badge {rep_badge}">{esc(reps['overall_verdict'])}</span></div>
        <div class="kpi-sub">{reps['passed']} PASS · {reps['failed']} FAIL · {reps['total']} total</div>
      </div>
      <div class="card">
        <div class="kpi-label">Patch Stack &amp; Privacy</div>
        <div class="kpi-val"><span class="badge {privacy_badge}">PRIVACY {privacy_text}</span></div>
        <div class="kpi-sub">{ps['patch_count']} patches · {ps['header_count']} headers · {priv['redactions_applied']} redactions</div>
      </div>
    </section>

    <section>
      <h2>Milestones</h2>
      <table>
        <thead>
          <tr>
            <th>Milestone</th>
            <th>Category</th>
            <th class="num">Tasks</th>
            <th>Progress</th>
            <th class="num">Active</th>
            <th class="num">Blocked</th>
          </tr>
        </thead>
        <tbody>
          {"".join(milestone_rows)}
        </tbody>
      </table>
    </section>

    <section>
      <h2>Acceptance Reports</h2>
      {reports_table}
    </section>

    <section>
      <h2>Patch-Stack SHA-256 Inventory</h2>
      <p class="meta">Aggregate Stack SHA-256: <code class="sha">{esc(ps['stack_sha256'])}</code></p>
      <table>
        <thead>
          <tr>
            <th>File</th>
            <th>Kind</th>
            <th class="num">Size (B)</th>
            <th>SHA-256</th>
          </tr>
        </thead>
        <tbody>
          {"".join(patch_rows)}
        </tbody>
      </table>
    </section>

    <footer>
      Schema: <code>{esc(bundle['schema'])}</code> · Zero-dependency offline report
    </footer>
  </div>
</body>
</html>
"""


def build_bundle(
    repo_root: Path,
    roadmap_path: Path,
    report_specs: list[str],
    out_dir: Path,
    emit_zip: bool = False,
    strict_privacy: bool = True,
) -> dict[str, Any]:
    """Build the privacy-safe acceptance bundle and write artifacts to out_dir."""
    repo_root = repo_root.resolve()
    resolved_roadmap = (
        roadmap_path if roadmap_path.is_absolute() else (repo_root / roadmap_path)
    )
    resolved_out_dir = out_dir if out_dir.is_absolute() else (repo_root / out_dir)

    redaction_counter = [0]

    roadmap_summary = load_and_compute_roadmap(
        resolved_roadmap,
        repo_root=repo_root,
        strict_privacy=strict_privacy,
        redaction_counter=redaction_counter,
    )
    patch_stack = collect_patch_stack(repo_root)
    reports_summary, redacted_report_files = ingest_reports(
        report_specs=report_specs,
        repo_root=repo_root,
        strict_privacy=strict_privacy,
        redaction_counter=redaction_counter,
    )

    generated_at = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    bundle: dict[str, Any] = {
        "schema": SCHEMA_VERSION,
        "generated_at": generated_at,
        "project": roadmap_summary["project"],
        "roadmap": {
            "schema": roadmap_summary["schema"],
            "source_path": roadmap_summary["source_path"],
            "core": roadmap_summary["core"],
            "optional": roadmap_summary["optional"],
            "all": roadmap_summary["all"],
            "current_milestone": roadmap_summary["current_milestone"],
            "milestones": roadmap_summary["milestones"],
        },
        "patch_stack": patch_stack,
        "reports": reports_summary,
        "privacy": {
            "strict_privacy": strict_privacy,
            "passed": True,
            "forbidden_extensions": sorted(FORBIDDEN_EXTENSIONS),
            "redactions_applied": redaction_counter[0],
            "residual_path_leaks": 0,
        },
    }

    summary_json_text = json.dumps(bundle, indent=2, ensure_ascii=False) + "\n"
    summary_md_text = render_markdown(bundle)
    index_html_text = render_html(bundle)

    # Final privacy verification before writing to disk
    if strict_privacy:
        leaks: list[str] = []
        for content in (
            summary_json_text,
            summary_md_text,
            index_html_text,
            *(txt for _, txt in redacted_report_files),
        ):
            leaks.extend(find_residual_path_leaks(content))
        if leaks:
            raise PrivacyViolationError(
                f"Strict privacy detected {len(leaks)} residual host path leak(s) in generated output."
            )

    # Write outputs cleanly (idempotent rerun)
    resolved_out_dir.mkdir(parents=True, exist_ok=True)
    reports_dir = resolved_out_dir / "reports"
    if reports_dir.exists():
        shutil.rmtree(reports_dir)

    summary_json_path = resolved_out_dir / "summary.json"
    summary_md_path = resolved_out_dir / "summary.md"
    index_html_path = resolved_out_dir / "index.html"

    summary_json_path.write_text(summary_json_text, encoding="utf-8")
    summary_md_path.write_text(summary_md_text, encoding="utf-8")
    index_html_path.write_text(index_html_text, encoding="utf-8")

    written_reports: list[tuple[str, Path]] = []
    if redacted_report_files:
        reports_dir.mkdir(parents=True, exist_ok=True)
        for rel_name, content in redacted_report_files:
            dest = resolved_out_dir / rel_name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content, encoding="utf-8")
            written_reports.append((rel_name, dest))

    if emit_zip:
        zip_path = resolved_out_dir / ZIP_FILENAME
        archive_entries: list[tuple[str, Path]] = [
            ("summary.json", summary_json_path),
            ("summary.md", summary_md_path),
            ("index.html", index_html_path),
            *written_reports,
        ]
        if strict_privacy:
            for arcname, src_path in archive_entries:
                if is_forbidden_path(Path(arcname)) or is_forbidden_path(src_path):
                    raise PrivacyViolationError(
                        f"Strict privacy blocked zip entry with forbidden extension: {arcname}"
                    )
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for arcname, src_path in archive_entries:
                zf.write(src_path, arcname=arcname)

    return bundle


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate privacy-safe acceptance & release bundle for z502-c103-qemu."
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=REPO_ROOT,
        help="Repository root directory (default: auto-detected repo root).",
    )
    parser.add_argument(
        "--roadmap",
        type=Path,
        default=DEFAULT_ROADMAP_REL,
        help="Path to roadmap.json (default: project/roadmap.json relative to repo root).",
    )
    parser.add_argument(
        "--report",
        action="append",
        default=[],
        metavar="KIND=JSON_PATH",
        help="Repeatable acceptance JSON report (e.g. smoke=..., m4=..., m5=..., hud=...).",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=DEFAULT_OUT_DIR_REL,
        help="Output directory for generated bundle (default: .local/releases/bundle/).",
    )
    parser.add_argument(
        "--zip",
        action="store_true",
        help=f"Also emit {ZIP_FILENAME} inside --out-dir.",
    )
    parser.add_argument(
        "--strict-privacy",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Enforce strict privacy checks & path redaction (default: enabled).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        bundle = build_bundle(
            repo_root=args.repo_root,
            roadmap_path=args.roadmap,
            report_specs=args.report,
            out_dir=args.out_dir,
            emit_zip=args.zip,
            strict_privacy=args.strict_privacy,
        )
    except BundleError as exc:
        print(f"release_bundle: ERROR: {exc}", file=sys.stderr)
        return 1

    rm = bundle["roadmap"]
    ps = bundle["patch_stack"]
    reps = bundle["reports"]
    print(
        f"release_bundle: PASS | core={rm['core']['percent']:.1f}% "
        f"all={rm['all']['percent']:.1f}% | "
        f"patches={ps['patch_count']} headers={ps['header_count']} | "
        f"reports={reps['passed']}/{reps['total']} ({reps['overall_verdict']})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
