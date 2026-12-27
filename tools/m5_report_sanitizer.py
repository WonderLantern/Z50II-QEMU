#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""M5 JSON Report Path Sanitizer for Nikon Z50II C1.03 QEMU.

Pure Python standard-library tool that recursively traverses JSON reports
(such as outputs from tools/m5_v11_full_verify.py, tools/m5_hud_audit.py, or
tools/m4_e2e_verify.py) and:
  1. Normalizes absolute paths under --repo-root to POSIX relative paths
     (e.g. '.local/runs/m5/report.json').
  2. Redacts external host absolute paths (Windows drive paths <DRIVE>:\\ / <DRIVE>:/,
     /home/<user>/, /Users/<user>/, /mnt/<drive>/) to
     '<REDACTED_PATH>/<basename>' (or '<REDACTED_PATH>' when no safe basename
     exists), eliminating host usernames and drive letters while preserving
     filenames for debugging.
  3. Preserves all non-path values (numbers, booleans, nulls, SHA-256 digests,
     URLs, relative paths, and JSON structure) unchanged.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import posixpath
import re
import sys
from typing import Any, Sequence

REDACTED_PREFIX = "<REDACTED_PATH>"

_WIN_DRIVE_RE = re.compile(r"^([A-Za-z]):[\\/](.*)$")
_WSL_MNT_RE = re.compile(r"^/mnt/([A-Za-z])(?:/(.*))?$", re.IGNORECASE)

# Bare sensitive roots that must NOT leak the final segment (username or drive)
_SENSITIVE_BARE_ROOT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^[A-Za-z]:/?$"),
    re.compile(r"^[A-Za-z]:/users(?:/[^/]+)?/?$", re.IGNORECASE),
    re.compile(r"^/home(?:/[^/]+)?/?$", re.IGNORECASE),
    re.compile(r"^/users(?:/[^/]+)?/?$", re.IGNORECASE),
    re.compile(r"^/mnt(?:/[A-Za-z])?/?$", re.IGNORECASE),
)

_EXTERNAL_STANDALONE_RE = re.compile(
    r"^(?:[A-Za-z]:[\\/]|/(?:home|users|mnt)(?:/|$))",
    re.IGNORECASE,
)

_SECOND_PATH_HINT_RE = re.compile(
    r"\s(?:[A-Za-z]:[\\/]|/(?:home|users|mnt)/)",
    re.IGNORECASE,
)

_EMBEDDED_EXTERNAL_RE = re.compile(
    r"(?:(?<![A-Za-z0-9_])[A-Za-z]:[\\/][^\s\"'<>|;,)]*"
    r"|(?<![A-Za-z0-9._:/-])/(?:home|users|mnt)(?:/[^\s\"'<>|;,)]*|(?=$|[\s\"'<>|;,)])))",
    re.IGNORECASE,
)


def _norm_windows_posix(drive: str, rest: str) -> str:
    """Normalize a Windows path to '<DRIVE>:/a/b' POSIX form without OS dependency."""
    cleaned = rest.replace("\\", "/")
    norm_rest = posixpath.normpath("/" + cleaned).lstrip("/")
    if norm_rest in ("", "."):
        return f"{drive}:/"
    return f"{drive}:/{norm_rest}"


def _norm_posix(path_str: str) -> str:
    """Normalize a POSIX absolute path without OS dependency."""
    cleaned = path_str.replace("\\", "/")
    norm = posixpath.normpath(cleaned)
    # Collapse leading '//' that posixpath preserves per POSIX spec
    while norm.startswith("//"):
        norm = norm[1:]
    return norm


def normalize_repo_roots(repo_root: str | Path | None = None) -> list[tuple[str, bool]]:
    """Return canonical (prefix_posix, case_insensitive) forms for repo_root.

    Supports cross-platform matching between Windows drive paths (e.g.
    '<DRIVE>:\\<dir>\\...') and WSL mount paths ('/mnt/<drive>/<dir>/...'), as well as
    native POSIX paths (e.g. '/tmp/repo').
    """
    raw = str(repo_root) if repo_root is not None else str(Path.cwd().resolve())
    raw = raw.strip()
    if not raw:
        raw = str(Path.cwd().resolve())

    candidates: list[tuple[str, bool]] = []

    def _add(prefix: str, case_insensitive: bool) -> None:
        trimmed = prefix.rstrip("/") if prefix != "/" else "/"
        if not trimmed or trimmed == "/":
            return
        entry = (trimmed, case_insensitive)
        key = (trimmed.lower() if case_insensitive else trimmed, case_insensitive)
        existing_keys = {
            (p.lower() if ci else p, ci) for p, ci in candidates
        }
        if key not in existing_keys:
            candidates.append(entry)

    def _register_path_str(p_str: str) -> None:
        win_m = _WIN_DRIVE_RE.match(p_str)
        if win_m:
            drive = win_m.group(1).lower()
            norm_win = _norm_windows_posix(drive, win_m.group(2))
            _add(norm_win, True)
            # Also add WSL mount equivalent: /mnt/<drive>/<rest>
            rest = norm_win[3:]  # after 'x:/'
            wsl_equiv = f"/mnt/{drive}/{rest}" if rest else f"/mnt/{drive}"
            _add(wsl_equiv, True)
            return

        if p_str.startswith("/"):
            norm_p = _norm_posix(p_str)
            wsl_m = _WSL_MNT_RE.match(norm_p)
            if wsl_m:
                drive = wsl_m.group(1).lower()
                rest = (wsl_m.group(2) or "").strip("/")
                _add(norm_p, True)
                win_equiv = f"{drive}:/{rest}" if rest else f"{drive}:/"
                _add(win_equiv, True)
            else:
                _add(norm_p, False)
            return

        # Relative path: resolve against current working directory
        resolved = str(Path(p_str).resolve())
        _register_path_str(resolved)

    _register_path_str(raw)

    # If the path exists on the current host and resolves differently (e.g. symlink),
    # register the resolved form too so both symlink and real paths normalize.
    if not _WIN_DRIVE_RE.match(raw) or sys.platform.startswith("win"):
        try:
            resolved_str = str(Path(raw).resolve())
            if resolved_str != raw:
                _register_path_str(resolved_str)
        except OSError:
            pass

    candidates.sort(key=lambda item: len(item[0]), reverse=True)
    return candidates


def _match_repo_relative(
    raw_path: str,
    repo_roots: Sequence[tuple[str, bool]],
) -> str | None:
    """If raw_path falls under any repo_root, return POSIX relative path; else None."""
    win_m = _WIN_DRIVE_RE.match(raw_path)
    if win_m:
        norm_orig = _norm_windows_posix(win_m.group(1), win_m.group(2))
    elif raw_path.startswith("/"):
        norm_orig = _norm_posix(raw_path)
    else:
        return None

    norm_lower = norm_orig.lower()

    for root_prefix, case_insensitive in repo_roots:
        cmp_text = norm_lower if case_insensitive else norm_orig
        cmp_root = root_prefix.lower() if case_insensitive else root_prefix
        if cmp_text == cmp_root:
            return "."
        if cmp_text.startswith(cmp_root + "/"):
            rel = norm_orig[len(cmp_root) + 1 :]
            return rel if rel else "."
    return None


def _redact_external_path(raw_path: str) -> str:
    """Redact an external host absolute path to '<REDACTED_PATH>/<basename>'."""
    win_m = _WIN_DRIVE_RE.match(raw_path)
    if win_m:
        norm = _norm_windows_posix(win_m.group(1), win_m.group(2))
    else:
        norm = _norm_posix(raw_path)

    stripped = norm.rstrip("/")
    for bare_re in _SENSITIVE_BARE_ROOT_PATTERNS:
        if bare_re.match(stripped) or bare_re.match(norm):
            return REDACTED_PREFIX

    basename = stripped.rsplit("/", 1)[-1] if "/" in stripped else ""
    if not basename or basename in (".", "..") or basename.endswith(":"):
        return REDACTED_PREFIX
    return f"{REDACTED_PREFIX}/{basename}"


def _build_embedded_repo_regex(
    repo_roots: Sequence[tuple[str, bool]],
) -> re.Pattern[str] | None:
    """Build a compiled regex matching any repo_root prefix embedded in text."""
    if not repo_roots:
        return None
    parts: list[str] = []
    for prefix, _case_insensitive in repo_roots:
        # Allow either '/' or '\\' between segments inside the repo root
        escaped = re.escape(prefix).replace(r"\/", r"[\\/]").replace("/", r"[\\/]")
        if _WIN_DRIVE_RE.match(prefix):
            parts.append(r"(?<![A-Za-z0-9_])" + escaped + r"(?:[\\/][^\s\"'<>|;,)]*)?")
        else:
            parts.append(r"(?<![A-Za-z0-9._:/-])" + escaped + r"(?:[\\/][^\s\"'<>|;,)]*)?")
    # Always match case-insensitively at the regex level; _match_repo_relative enforces
    # exact case sensitivity for POSIX roots.
    return re.compile("|".join(parts), re.IGNORECASE)


def _looks_like_standalone_path(
    text: str,
    repo_roots: Sequence[tuple[str, bool]],
) -> bool:
    """Return True if text appears to be a single path (possibly with spaces)."""
    if not text or any(ch in text for ch in ("\n", "\r", "\t", '"', "'")):
        return False
    if " --" in text or " -" in text:
        return False
    if _SECOND_PATH_HINT_RE.search(text):
        return False
    if _EXTERNAL_STANDALONE_RE.match(text):
        return True
    if _match_repo_relative(text, repo_roots) is not None:
        return True
    return False


def sanitize_string(
    text: str,
    repo_roots: Sequence[tuple[str, bool]],
    embedded_repo_re: re.Pattern[str] | None = None,
) -> tuple[str, str | None]:
    """Sanitize a single string value.

    Returns (new_text, action) where action is None if unchanged, or one of
    'normalized_repo_path', 'redacted_external_path', 'sanitized_embedded'.
    """
    if not text:
        return text, None

    if _looks_like_standalone_path(text, repo_roots):
        rel = _match_repo_relative(text, repo_roots)
        if rel is not None:
            return rel, ("normalized_repo_path" if rel != text else None)
        if _EXTERNAL_STANDALONE_RE.match(text):
            redacted = _redact_external_path(text)
            return redacted, ("redacted_external_path" if redacted != text else None)

    result = text
    changed = False

    if embedded_repo_re is not None:
        def _replace_repo(match: re.Match[str]) -> str:
            nonlocal changed
            token = match.group(0)
            trailing = ""
            while token and token[-1] in (":", ".") and not token.endswith(".."):
                # Preserve trailing ':' only when it's punctuation after a path (e.g. 'foo.img:')
                if token[-1] == ":":
                    trailing = token[-1] + trailing
                    token = token[:-1]
                else:
                    break
            rel = _match_repo_relative(token, repo_roots)
            if rel is not None and rel != token:
                changed = True
                return rel + trailing
            return match.group(0)

        result = embedded_repo_re.sub(_replace_repo, result)

    def _replace_external(match: re.Match[str]) -> str:
        nonlocal changed
        token = match.group(0)
        trailing = ""
        while token and token[-1] == ":":
            trailing = ":" + trailing
            token = token[:-1]
        # Re-check repo root first in case an embedded match started at a drive/mnt
        rel = _match_repo_relative(token, repo_roots)
        if rel is not None:
            if rel != token:
                changed = True
            return rel + trailing
        redacted = _redact_external_path(token)
        if redacted != token:
            changed = True
        return redacted + trailing

    result = _EMBEDDED_EXTERNAL_RE.sub(_replace_external, result)

    if changed and result != text:
        return result, "sanitized_embedded"
    return text, None


def sanitize_data(
    data: Any,
    repo_root: str | Path | None = None,
) -> tuple[Any, list[dict[str, str]]]:
    """Recursively sanitize all strings (values and dict keys) in a JSON structure.

    Returns (sanitized_data, changes) without mutating the input object.
    """
    repo_roots = normalize_repo_roots(repo_root)
    embedded_repo_re = _build_embedded_repo_regex(repo_roots)
    changes: list[dict[str, str]] = []

    def _walk(node: Any, json_path: str) -> Any:
        if isinstance(node, str):
            new_val, action = sanitize_string(node, repo_roots, embedded_repo_re)
            if action is not None:
                changes.append(
                    {
                        "json_path": json_path,
                        "action": action,
                        "sanitized": new_val,
                    }
                )
            return new_val
        if isinstance(node, dict):
            new_dict: dict[Any, Any] = {}
            for key, value in node.items():
                key_str = str(key)
                child_path = f"{json_path}.{key_str}" if json_path else key_str
                new_key = key
                if isinstance(key, str):
                    sanitized_key, key_action = sanitize_string(
                        key, repo_roots, embedded_repo_re
                    )
                    if key_action is not None:
                        changes.append(
                            {
                                "json_path": f"{child_path}[key]",
                                "action": key_action,
                                "sanitized": sanitized_key,
                            }
                        )
                        new_key = sanitized_key
                new_dict[new_key] = _walk(value, child_path)
            return new_dict
        if isinstance(node, list):
            return [_walk(item, f"{json_path}[{idx}]") for idx, item in enumerate(node)]
        # Preserve int, float, bool, None unchanged
        return node

    sanitized = _walk(data, "$")
    return sanitized, changes


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="m5_report_sanitizer.py",
        description=(
            "Recursively normalize repo-internal paths to POSIX relative paths "
            "and redact external host absolute paths in M5 JSON reports."
        ),
    )
    parser.add_argument(
        "--in",
        dest="input_path",
        type=Path,
        required=True,
        help="Input JSON report file path.",
    )
    parser.add_argument(
        "--out",
        dest="output_path",
        type=Path,
        default=None,
        help=(
            "Output JSON file path (may equal --in for in-place sanitization; "
            "prints to stdout when omitted unless --check-only is set)."
        ),
    )
    parser.add_argument(
        "--repo-root",
        dest="repo_root",
        type=str,
        default=None,
        help="Repository root directory for relative path normalization (default: current directory).",
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Read-only check mode: exit 1 if unsanitized host paths are found, 0 if clean.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    input_path: Path = args.input_path
    try:
        if not input_path.is_file():
            sys.stderr.write(f"m5_report_sanitizer.py: input file does not exist: {input_path.name}\n")
            return 2
        raw_text = input_path.read_text(encoding="utf-8")
        payload = json.loads(raw_text)
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        sys.stderr.write(f"m5_report_sanitizer.py: failed to read JSON: {exc}\n")
        return 2

    sanitized, changes = sanitize_data(payload, repo_root=args.repo_root)

    if args.check_only:
        if changes:
            sys.stderr.write(
                f"m5_report_sanitizer.py: found {len(changes)} unsanitized path(s) in {input_path.name}\n"
            )
            return 1
        return 0

    rendered = json.dumps(sanitized, indent=2, ensure_ascii=False) + "\n"
    try:
        if args.output_path is not None:
            args.output_path.parent.mkdir(parents=True, exist_ok=True)
            args.output_path.write_text(rendered, encoding="utf-8")
        else:
            sys.stdout.write(rendered)
    except OSError as exc:
        sys.stderr.write(f"m5_report_sanitizer.py: failed to write output: {exc}\n")
        return 2

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
