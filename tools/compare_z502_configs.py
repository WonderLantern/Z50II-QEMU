#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Safe z9-capture-props merger and launcher config drift auditor.

Pure Python standard-library engineering tool for Nikon Z50II C1.03 QEMU
emulation. Prevents the M4-5s Run B footgun where passing a partial
`z9-capture-props=...` string replaces the entire `z63_z9lab_default_props`
baseline in `nikon-z63-z9lab.h:620-630`, silently disabling `engine150c`
and other capture pipeline models.
"""

from __future__ import annotations

import argparse
import ast
from collections import OrderedDict
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field
import json
from pathlib import Path
import re
import sys
from typing import Any

PROP_PREFIX = "z9-capture-props="

# Built-in verified snapshot of z63_z9lab_default_props from
# zf-qemu/qemu/hw/arm/nikon-z63-z9lab.h:148-243 + qemu/still-0059-0060.patch:289-290
# (verified against docs/evidence/M4-3j-z9lab-props-matrix.md).
DEFAULT_Z63_Z9LAB_PROPS = (
    "bootstrap-fixtures=on;"
    "image-bank-model=on;"
    "engine150c-control-model=on;"
    "event1508-front-model=on;"
    "event1508-aux-model=on;"
    "event1508-aux1-model=on;"
    "event1508-aux-config-model=on;"
    "event1508-aux-status-input=0:0:0:0:0:0:0:0;"
    "event1508-channel-model=on;"
    "event1508-timing-model=on;"
    "event1508-timing-period-ns=33333333;"
    "event1508-global1-model=on;"
    "event1508-global0-model=on;"
    "event1508-global0-paired-boundary=on;"
    "config1524-model=on;"
    "primary-metadata14c-input=1;"
    "primary19d-config-model=on;"
    "primary19bc-config-model=on;"
    "primary194-config-model=on;"
    "primary194-submit-model=on;"
    "primary19bc-submit-model=on;"
    "primary19d-submit-model=on;"
    "config1524-control100-input=0;"
    "engine1524-control-model=on;"
    "engine1524-mvd-model=on;"
    "event1508-group-model=on;"
    "config150d-model=on;"
    "secondary150d-submit-model=on;"
    "primary-parameter-control-model=on;"
    "task1500-control-model=on;"
    "engine1543-control-model=on;"
    "engine151-control-model=on;"
    "engine152-control-model=on;"
    "primary19bc-zero-results-input=on;"
    "pipeline-aux-zero-input=on;"
    "raw-pipeline-model=on;"
    "raw-pipeline-1514-completion-model=on;"
    "engine150d-control-model=on;"
    "engine150c-stop-model=on;"
    "zr-primary-bank1-model=on;"
    "statistics-model=on;"
    "primary-empty-end-model=on;"
    "engine150c-bit2-model=on;"
    "stream154c-stop-model=on;"
    "event1508-stop-model=on;"
    "engine150d-readback-input=0:0:0:0:0;"
    "multi-io-counter-model=on;"
    "event1508-global0-bit10-model=on;"
    "event1508-global0-bit26-model=on;"
    "z63-boundary-ms=33;"
    "z63-150c-frame-end=on;"
    "z63-150c-path2-end=on;"
    "z63-sensor-vd=on;"
    "z63-1508-lane0-ack=on;"
    "event1508-secondary-timing-model=on;"
    "primary-d980-config-model=on;"
    "primary-d980-stream-model=on;"
    "engine152c-config-model=on;"
    "engine152c-request-model=on;"
    "engine151-raw-output-model=on;"
    "engine1544-config-model=on;"
    "engine1544-neutral-copy-model=on;"
    "engine1540-descriptors-model=on;"
    "engine1540-parameters-model=on;"
    "engine1540-control-model=on;"
    "engine1540-frame-pass-model=on;"
    "primary-stopped-source-reset-model=on;"
    "primary-reset-parameter-retention-model=on;"
    "primary20-empty-reset-model=on;"
    "primary-d980-packed14-model=on;"
    "primary-d980-single-frame-model=on;"
    "primary-d980-source-notify-model=on;"
    "raw-source-boundary-model=on;"
    "primary-d980-prepared-start-model=on;"
    "primary-d980-channel-boundary-model=on;"
    "primary-capture-direct-stop-model=on;"
    "engine1543-capture-control-model=on;"
    "engine15e2-config-model=on;"
    "engine153-config-model=on;"
    "engine153-inplace-identity-model=on;"
    "engine153-alternate-bank-model=on;"
    "engine153-deferred-input-model=on;"
    "engine151-capture-pixels-model=on;"
    "engine151-average-result-model=on;"
    "engine15e2-jpeg-model=on;"
    "engine15e2-deferred-input-model=on;"
    "engine15e2-limit-disabled-model=on;"
    "engine15e2-result474-model=on;"
    "engine15e2-preflight-model=on;"
    "capture-nv16-pipeline-model=on;"
    "engine1542-ram-input-control-model=on;"
    "capture-thumbnail-nv16-model=on;"
    "z63-still-capture=on;"
    "z63-jpeg-decode=on"
)

# Critical baseline properties whose omission causes black screen,
# disabled engine150c / statistics, or broken still-capture/LV pipelines.
CRITICAL_PROP_KEYS: tuple[str, ...] = (
    "bootstrap-fixtures",
    "image-bank-model",
    "engine150c-control-model",
    "engine150c-stop-model",
    "engine150c-bit2-model",
    "raw-pipeline-model",
    "statistics-model",
    "z63-boundary-ms",
    "z63-150c-frame-end",
    "z63-150c-path2-end",
    "z63-sensor-vd",
    "z63-1508-lane0-ack",
    "primary-d980-config-model",
    "primary-d980-stream-model",
    "primary-d980-single-frame-model",
    "engine153-alternate-bank-model",
    "engine153-deferred-input-model",
    "z63-still-capture",
    "z63-jpeg-decode",
)

_KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
_VALUE_RE = re.compile(r"^[A-Za-z0-9_.:/+,-]+$")
_HEADER_ARRAY_RE = re.compile(
    r"static\s+const\s+char\s+z63_z9lab_default_props\s*\[\s*\]\s*=\s*"
    r'((?:(?:\s|/\*.*?\*/|//[^\n]*)*"(?:\\.|[^"\\])*")+)\s*;',
    re.DOTALL,
)
_C_STRING_LITERAL_RE = re.compile(r'"((?:\\.|[^"\\])*)"')
_CAPTURE_PROPS_LITERAL_RE = re.compile(
    re.escape(PROP_PREFIX) + r"([^\s,\"'`]*)"
)


@dataclass(frozen=True)
class ValidationReport:
    valid: bool
    raw_input: str
    parsed_count: int
    duplicate_keys: list[str] = field(default_factory=list)
    dropped_critical: list[str] = field(default_factory=list)
    dropped_defaults: list[str] = field(default_factory=list)
    added_keys: list[str] = field(default_factory=list)
    changed_keys: dict[str, dict[str, str]] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class AuditFinding:
    file: str
    line: int
    raw_value: str
    status: str  # "ok", "partial_override_risk", "partial_override_warning", "malformed"
    parsed_count: int = 0
    duplicate_keys: list[str] = field(default_factory=list)
    dropped_critical: list[str] = field(default_factory=list)
    dropped_defaults: list[str] = field(default_factory=list)
    added_keys: list[str] = field(default_factory=list)
    changed_keys: dict[str, dict[str, str]] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class RepoAuditReport:
    repo_root: str
    scanned_files: int
    total_matches: int
    risk_count: int
    warning_count: int
    ok_count: int
    base_prop_count: int
    critical_keys: list[str]
    findings: list[AuditFinding]

    def to_dict(self) -> dict[str, Any]:
        return {
            "repo_root": self.repo_root,
            "scanned_files": self.scanned_files,
            "total_matches": self.total_matches,
            "risk_count": self.risk_count,
            "warning_count": self.warning_count,
            "ok_count": self.ok_count,
            "base_prop_count": self.base_prop_count,
            "critical_keys": list(self.critical_keys),
            "findings": [f.to_dict() for f in self.findings],
        }


def strip_prop_prefix(s: str) -> str:
    """Strip an optional leading `z9-capture-props=` prefix."""
    stripped = s.strip()
    if stripped.startswith(PROP_PREFIX):
        return stripped[len(PROP_PREFIX) :]
    return stripped


def load_default_props_from_header(header_path: str | Path) -> str:
    """Extract `z63_z9lab_default_props` from a `nikon-z63-z9lab.h` C header."""
    path = Path(header_path)
    text = path.read_text(encoding="utf-8")
    match = _HEADER_ARRAY_RE.search(text)
    if not match:
        raise ValueError(
            f"could not find z63_z9lab_default_props[] definition in {path}"
        )
    parts = _C_STRING_LITERAL_RE.findall(match.group(1))
    if not parts:
        raise ValueError(
            f"z63_z9lab_default_props[] in {path} contains no string literals"
        )
    combined = "".join(parts)
    # Validate parsed tokens immediately so broken headers fail loudly.
    parse_props(combined)
    return combined


def _tokenize_props(s: str) -> tuple[OrderedDict[str, str], list[str]]:
    """Parse semicolon-delimited `key=value` tokens and track duplicate keys.

    Matches QEMU's `nikon-z63-z9lab.c:23438-23557` tokenization rules:
    - `;`-delimited, empty tokens skipped
    - leading/trailing item whitespace stripped
    - split once on `=`, no spaces around `=`, non-empty key & value
    """
    body = strip_prop_prefix(s)
    result: OrderedDict[str, str] = OrderedDict()
    duplicates: list[str] = []
    seen_duplicates: set[str] = set()

    if not body:
        return result, duplicates

    for idx, raw_token in enumerate(body.split(";"), start=1):
        token = raw_token.strip()
        if not token:
            continue
        if "=" not in token:
            raise ValueError(
                f"malformed token #{idx} {token!r}: expected 'key=value'"
            )
        key, value = token.split("=", 1)
        if not key or not value:
            raise ValueError(
                f"malformed token #{idx} {token!r}: key and value must be non-empty"
            )
        if key != key.strip() or value != value.strip():
            raise ValueError(
                f"malformed token #{idx} {token!r}: spaces around '=' are not allowed"
            )
        if not _KEY_RE.match(key):
            raise ValueError(
                f"malformed token #{idx} {token!r}: invalid property key {key!r}"
            )
        if not _VALUE_RE.match(value):
            raise ValueError(
                f"malformed token #{idx} {token!r}: invalid property value {value!r}"
            )
        if key in result and key not in seen_duplicates:
            duplicates.append(key)
            seen_duplicates.add(key)
        result[key] = value

    return result, duplicates


def parse_props(s: str) -> OrderedDict[str, str]:
    """Parse a `z9-capture-props` string into an OrderedDict[str, str]."""
    parsed, _ = _tokenize_props(s)
    return parsed


def find_duplicate_keys(s: str) -> list[str]:
    """Return duplicate property keys appearing more than once in `s`."""
    _, duplicates = _tokenize_props(s)
    return duplicates


def format_props(
    props: Mapping[str, str], *, with_prefix: bool = False
) -> str:
    """Serialize a property mapping into a `;`-delimited string."""
    body = ";".join(f"{k}={v}" for k, v in props.items())
    return f"{PROP_PREFIX}{body}" if with_prefix else body


def _coerce_props(props: str | Mapping[str, str]) -> OrderedDict[str, str]:
    if isinstance(props, str):
        return parse_props(props)
    if isinstance(props, OrderedDict):
        return OrderedDict(props)
    return OrderedDict(props.items())


def merge_props(
    base: str | Mapping[str, str],
    overrides: str | Mapping[str, str],
) -> str:
    """Safely merge `overrides` onto `base`, preserving key order and defaults."""
    merged = _coerce_props(base)
    override_map = _coerce_props(overrides)
    for key, value in override_map.items():
        merged[key] = value
    return format_props(merged, with_prefix=False)


def detect_dropped_critical_props(
    base: str | Mapping[str, str],
    candidate: str | Mapping[str, str],
    *,
    critical_keys: Iterable[str] = CRITICAL_PROP_KEYS,
) -> list[str]:
    """Return critical baseline keys present in `base` but missing in `candidate`."""
    base_map = _coerce_props(base)
    candidate_map = _coerce_props(candidate)

    dropped: list[str] = []
    for key in critical_keys:
        if key in base_map and key not in candidate_map:
            dropped.append(key)
    return dropped


def validate_props(
    candidate_str: str,
    *,
    base: str | Mapping[str, str] = DEFAULT_Z63_Z9LAB_PROPS,
    critical_keys: Iterable[str] = CRITICAL_PROP_KEYS,
) -> ValidationReport:
    """Validate syntax, duplicates, dropped defaults, and known conflicts."""
    base_map = _coerce_props(base)
    try:
        candidate_map, duplicates = _tokenize_props(candidate_str)
    except ValueError as exc:
        return ValidationReport(
            valid=False,
            raw_input=candidate_str,
            parsed_count=0,
            error=str(exc),
        )

    dropped_critical = detect_dropped_critical_props(
        base_map, candidate_map, critical_keys=critical_keys
    )
    dropped_defaults = [k for k in base_map if k not in candidate_map]
    added_keys = [k for k in candidate_map if k not in base_map]
    changed_keys = {
        k: {"base": base_map[k], "candidate": candidate_map[k]}
        for k in base_map
        if k in candidate_map and candidate_map[k] != base_map[k]
    }

    warnings: list[str] = []
    if duplicates:
        warnings.append(
            f"duplicate keys detected (last value wins): {', '.join(duplicates)}"
        )
    if (
        candidate_map.get("z63-boundary-ms") == "0"
        and candidate_map.get("z63-still-capture") == "on"
    ):
        warnings.append(
            "z63-boundary-ms=0 conflicts with z63-still-capture=on (QEMU error_fatal)"
        )
    if candidate_map.get("engine150c-control-model") == "off":
        warnings.append(
            "engine150c-control-model=off disables 150C pipeline (risks black screen)"
        )

    is_valid = len(dropped_critical) == 0 and len(candidate_map) > 0
    error = None
    if len(candidate_map) == 0:
        error = "empty z9-capture-props string"
    elif dropped_critical:
        error = (
            f"dropped {len(dropped_critical)} critical default property(ies): "
            f"{', '.join(dropped_critical)}"
        )

    return ValidationReport(
        valid=is_valid,
        raw_input=candidate_str,
        parsed_count=len(candidate_map),
        duplicate_keys=duplicates,
        dropped_critical=dropped_critical,
        dropped_defaults=dropped_defaults,
        added_keys=added_keys,
        changed_keys=changed_keys,
        warnings=warnings,
        error=error,
    )


def _is_dynamic_or_placeholder(value: str) -> bool:
    """Return True if an extracted literal value is empty or a template placeholder."""
    if not value:
        return True
    if any(marker in value for marker in ("{", "}", "<", ">", "%s", "...")):
        return True
    return False


def _extract_props_from_python_file(path: Path) -> list[tuple[int, str]]:
    """Extract (line_number, prop_value) pairs for `z9-capture-props=` literals."""
    source = path.read_text(encoding="utf-8", errors="replace")
    hits: list[tuple[int, str]] = []

    try:
        tree = ast.parse(source, filename=str(path))
    except SyntaxError:
        # Fallback line-by-line regex scan if a script cannot be parsed.
        for lineno, line in enumerate(source.splitlines(), start=1):
            for match in _CAPTURE_PROPS_LITERAL_RE.finditer(line):
                val = match.group(1)
                if not _is_dynamic_or_placeholder(val):
                    hits.append((lineno, val))
        return hits

    seen: set[tuple[int, str]] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if PROP_PREFIX not in node.value:
                continue
            base_line = getattr(node, "lineno", 1)
            for match in _CAPTURE_PROPS_LITERAL_RE.finditer(node.value):
                val = match.group(1)
                if _is_dynamic_or_placeholder(val):
                    continue
                # Adjust line number for multiline string literals.
                line_offset = node.value[: match.start()].count("\n")
                key = (base_line + line_offset, val)
                if key not in seen:
                    seen.add(key)
                    hits.append(key)

    hits.sort(key=lambda item: (item[0], item[1]))
    return hits


def audit_repo(
    repo_root: str | Path,
    *,
    base: str | Mapping[str, str] = DEFAULT_Z63_Z9LAB_PROPS,
    critical_keys: Iterable[str] = CRITICAL_PROP_KEYS,
    scan_dirs: tuple[str, ...] = ("tools", "tests"),
) -> RepoAuditReport:
    """Scan `tools/*.py` and `tests/*.py` for risky `z9-capture-props=` literals."""
    root = Path(repo_root).resolve()
    base_map = _coerce_props(base)
    crit_list = [k for k in critical_keys if k in base_map]

    py_files: list[Path] = []
    for sub in scan_dirs:
        subdir = root / sub
        if subdir.is_dir():
            py_files.extend(sorted(subdir.glob("*.py")))

    findings: list[AuditFinding] = []
    risk_count = 0
    warning_count = 0
    ok_count = 0

    for py_file in py_files:
        rel_path = py_file.relative_to(root).as_posix()
        for lineno, raw_value in _extract_props_from_python_file(py_file):
            report = validate_props(
                raw_value, base=base_map, critical_keys=crit_list
            )
            if report.error and report.parsed_count == 0:
                status = "malformed"
                risk_count += 1
            elif report.dropped_critical:
                status = "partial_override_risk"
                risk_count += 1
            elif report.dropped_defaults or report.duplicate_keys or report.warnings:
                status = "partial_override_warning"
                warning_count += 1
            else:
                status = "ok"
                ok_count += 1

            findings.append(
                AuditFinding(
                    file=rel_path,
                    line=lineno,
                    raw_value=raw_value,
                    status=status,
                    parsed_count=report.parsed_count,
                    duplicate_keys=report.duplicate_keys,
                    dropped_critical=report.dropped_critical,
                    dropped_defaults=report.dropped_defaults,
                    added_keys=report.added_keys,
                    changed_keys=report.changed_keys,
                    warnings=report.warnings,
                    error=report.error,
                )
            )

    return RepoAuditReport(
        repo_root=str(root),
        scanned_files=len(py_files),
        total_matches=len(findings),
        risk_count=risk_count,
        warning_count=warning_count,
        ok_count=ok_count,
        base_prop_count=len(base_map),
        critical_keys=crit_list,
        findings=findings,
    )


def render_audit_markdown(report: RepoAuditReport) -> str:
    """Render a RepoAuditReport as a concise Markdown document."""
    lines = [
        "# Z50II `z9-capture-props` Config Drift Audit",
        "",
        f"- **Repository**: `{report.repo_root}`",
        f"- **Scanned Python files**: {report.scanned_files}",
        f"- **Baseline default properties**: {report.base_prop_count}",
        f"- **Total `z9-capture-props=` literals**: {report.total_matches}",
        (
            f"- **Summary**: {report.risk_count} risk(s), "
            f"{report.warning_count} warning(s), {report.ok_count} ok"
        ),
        "",
    ]

    if not report.findings:
        lines.append("No static `z9-capture-props=` literals found in `tools/*.py` or `tests/*.py`.")
        lines.append("")
        return "\n".join(lines)

    lines.extend(
        [
            "| File | Line | Status | Parsed | Dropped Critical | Notes |",
            "| --- | ---: | --- | ---: | --- | --- |",
        ]
    )
    for item in report.findings:
        crit_text = (
            ", ".join(f"`{k}`" for k in item.dropped_critical[:5])
            + (
                f" (+{len(item.dropped_critical) - 5} more)"
                if len(item.dropped_critical) > 5
                else ""
            )
            if item.dropped_critical
            else "none"
        )
        notes_parts: list[str] = []
        if item.error:
            notes_parts.append(item.error)
        if item.warnings:
            notes_parts.extend(item.warnings)
        notes = "; ".join(notes_parts) if notes_parts else "preserves all critical defaults"
        lines.append(
            f"| `{item.file}` | {item.line} | `{item.status}` | "
            f"{item.parsed_count} | {crit_text} | {notes} |"
        )
    lines.append("")
    return "\n".join(lines)


def render_validation_markdown(report: ValidationReport) -> str:
    """Render a ValidationReport as a concise Markdown document."""
    status = "PASS" if report.valid else "FAIL"
    lines = [
        f"# `z9-capture-props` Validation Report ({status})",
        "",
        f"- **Parsed properties**: {report.parsed_count}",
        f"- **Duplicate keys**: {', '.join(report.duplicate_keys) if report.duplicate_keys else 'none'}",
        f"- **Dropped critical defaults**: {len(report.dropped_critical)}",
        f"- **Total dropped defaults**: {len(report.dropped_defaults)}",
        f"- **Added keys**: {len(report.added_keys)}",
        f"- **Changed keys**: {len(report.changed_keys)}",
        "",
    ]
    if report.error:
        lines.append(f"**Error**: {report.error}")
        lines.append("")
    if report.dropped_critical:
        lines.append("## Dropped Critical Defaults")
        lines.append("")
        for key in report.dropped_critical:
            lines.append(f"- `{key}`")
        lines.append("")
    if report.warnings:
        lines.append("## Warnings")
        lines.append("")
        for warn in report.warnings:
            lines.append(f"- {warn}")
        lines.append("")
    return "\n".join(lines)


def _write_optional_outputs(
    json_out: str | None,
    md_out: str | None,
    payload: dict[str, Any],
    markdown_text: str,
) -> None:
    if json_out:
        out_path = Path(json_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    if md_out:
        out_path = Path(md_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(markdown_text, encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Safe z9-capture-props merger, validator, and repository config "
            "drift auditor for Nikon Z50II C1.03 QEMU."
        )
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--merge",
        action="store_true",
        help="Safely merge --override entries onto the baseline default props.",
    )
    mode.add_argument(
        "--validate",
        metavar="PROP_STRING",
        help="Validate syntax, duplicates, and dropped critical defaults.",
    )
    mode.add_argument(
        "--audit-repo",
        metavar="REPO_ROOT",
        help="Scan tools/*.py and tests/*.py for risky z9-capture-props= literals.",
    )

    parser.add_argument(
        "--override",
        action="append",
        default=[],
        metavar="KEY=VAL[;...]",
        help="Override property string(s) to merge onto defaults (used with --merge).",
    )
    parser.add_argument(
        "--base-props",
        metavar="PROP_STRING",
        help="Custom baseline z9-capture-props string (overrides built-in snapshot).",
    )
    parser.add_argument(
        "--header",
        metavar="HEADER_PATH",
        help="Load baseline z63_z9lab_default_props from a nikon-z63-z9lab.h file.",
    )
    parser.add_argument(
        "--json-out",
        metavar="PATH",
        help="Write structured JSON output to PATH.",
    )
    parser.add_argument(
        "--md-out",
        metavar="PATH",
        help="Write Markdown report output to PATH.",
    )
    return parser


def _resolve_base_props(args: argparse.Namespace) -> str:
    if args.base_props and args.header:
        raise ValueError("specify at most one of --base-props or --header")
    if args.base_props:
        parse_props(args.base_props)
        return strip_prop_prefix(args.base_props)
    if args.header:
        return load_default_props_from_header(args.header)
    return DEFAULT_Z63_Z9LAB_PROPS


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        base_props = _resolve_base_props(args)
    except (OSError, ValueError) as exc:
        print(f"ERROR: failed to load baseline props: {exc}", file=sys.stderr)
        return 2

    if args.merge:
        if not args.override:
            print(
                "ERROR: --merge requires at least one --override argument",
                file=sys.stderr,
            )
            return 2
        merged = base_props
        try:
            for override_str in args.override:
                merged = merge_props(merged, override_str)
        except ValueError as exc:
            print(f"ERROR: invalid override syntax: {exc}", file=sys.stderr)
            return 1

        output_str = f"{PROP_PREFIX}{merged}"
        print(output_str)
        if args.json_out or args.md_out:
            report = validate_props(merged, base=base_props)
            payload = {
                "mode": "merge",
                "merged": output_str,
                "validation": report.to_dict(),
            }
            _write_optional_outputs(
                args.json_out,
                args.md_out,
                payload,
                render_validation_markdown(report),
            )
        return 0

    if args.validate is not None:
        report = validate_props(args.validate, base=base_props)
        _write_optional_outputs(
            args.json_out,
            args.md_out,
            {"mode": "validate", **report.to_dict()},
            render_validation_markdown(report),
        )
        if report.valid:
            print(
                f"OK: {report.parsed_count} properties validated; "
                f"0 critical defaults dropped"
            )
            for warn in report.warnings:
                print(f"WARN: {warn}", file=sys.stderr)
            return 0

        print(f"FAIL: {report.error}", file=sys.stderr)
        for warn in report.warnings:
            print(f"WARN: {warn}", file=sys.stderr)
        return 1

    if args.audit_repo is not None:
        repo_path = Path(args.audit_repo)
        if not repo_path.is_dir():
            print(
                f"ERROR: repo root does not exist or is not a directory: {repo_path}",
                file=sys.stderr,
            )
            return 2
        audit_report = audit_repo(repo_path, base=base_props)
        md_text = render_audit_markdown(audit_report)
        _write_optional_outputs(
            args.json_out,
            args.md_out,
            {"mode": "audit_repo", **audit_report.to_dict()},
            md_text,
        )
        print(
            f"Audited {audit_report.scanned_files} file(s): "
            f"{audit_report.total_matches} match(es), "
            f"{audit_report.risk_count} risk(s), "
            f"{audit_report.warning_count} warning(s), "
            f"{audit_report.ok_count} ok"
        )
        for finding in audit_report.findings:
            if finding.status in ("partial_override_risk", "malformed"):
                print(
                    f"RISK {finding.file}:{finding.line} [{finding.status}]: "
                    f"{finding.error}",
                    file=sys.stderr,
                )
        return 1 if audit_report.risk_count > 0 else 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
