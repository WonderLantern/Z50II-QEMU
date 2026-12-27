#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Cross-Pipeline Contract & End-to-End Dry-Run Integration Verifier (M5-4b).

Chains the real verification tools in dry-run / synthetic mode and validates
every cross-tool schema contract, verdict propagation rule, privacy redaction
guarantee, and zip bundle integrity check with zero drift:

  Stage 1 (m4_e2e_verify)      — tools/m4_e2e_verify.py --dry-run --mode combo
  Stage 2 (m5_v11_full_verify) — tools/m5_v11_full_verify.py --dry-run
                                 --scenarios 1+1,3+1,15+3,cancel
  Stage 3 (parse_z63log)       — tools/parse_z63log.py --fold-heartbeats
                                 --fail-on-anomaly on a realistic multi-stream
                                 synthetic z63log (100 heartbeats + lens + SD + shutter)
  Stage 4 (release_bundle)     — tools/release_bundle.py --zip --strict-privacy
                                 ingesting the three REAL generated JSON reports

Exit 0 iff every chained stage and every cross-contract assertion passes;
exit 1 otherwise.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any, Sequence
import zipfile


SCHEMA_VERSION = "z502-c103-pipeline-contract/1"
REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT_DIR = Path(".local") / "runs" / "pipeline-contract"
DEFAULT_M5_SCENARIOS = "1+1,3+1,15+3,cancel"
ZIP_FILENAME = "z502-c103-acceptance-bundle.zip"

FORBIDDEN_EXTENSIONS: frozenset[str] = frozenset(
    {".bi", ".bin", ".rom", ".raw", ".img", ".qcow2", ".zplugin"}
)

# Host absolute path leak detectors (aligned with tools/release_bundle.py).
_WIN_DRIVE_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_])([A-Za-z]:(?:\\|/)[^\s\"'<>|;,\]\)]*)"
)
_WSL_MOUNT_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_])(/mnt/[A-Za-z]/[^\s\"'<>|;,\]\)]*)"
)
_UNIX_HOME_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_])(/(?:home|Users)/[^/\s\"'<>|;,\]\)]+(?:/[^\s\"'<>|;,\]\)]*)?)"
)
_EXPLICIT_HOST_MARKERS: tuple[str, ...] = (
    "C:\\Users\\",  # audit:ignore-sample-path
    "C:/Users/",  # audit:ignore-sample-path
    "F:\\qwen3.8\\",  # audit:ignore-sample-path
    "F:/qwen3.8/",  # audit:ignore-sample-path
    "/mnt/f/",
)


def synthesize_z63log(
    dest_path: Path,
    *,
    heartbeat_count: int = 100,
    extra_lines: Sequence[str] = (),
) -> Path:
    """Write a realistic multi-stream synthetic z63log sample (zero anomalies by default).

    Includes:
      - ``heartbeat_count`` consecutive EG heartbeat lines (foldable under --fold-heartbeats)
      - Valid lens command frame (Z63_LENS)
      - SD write command + write/read block traces
      - Shutter release trace (Z502_SHUTTER)
      - Z502_FRAME telemetry line
      - Any caller-supplied ``extra_lines`` (e.g. for negative anomaly tests)
    """
    lines: list[str] = [
        "# synthetic z63log-c103 + QEMU stderr multi-stream sample",
    ]
    seq = 1
    ts_us = 100_000

    # 100 consecutive identical-template EG heartbeats (folds to 1 timeline entry).
    for _ in range(heartbeat_count):
        lines.append(
            f"{seq} {ts_us} cpu0 log mod=0x10 lvl=0x1 code=0x0001 from=0x80001234"
        )
        seq += 1
        ts_us += 1_000

    # Multi-stream hardware milestones following the heartbeat burst.
    base_s = ts_us / 1_000_000.0
    lines.extend(
        [
            f"[{base_s + 0.010:.6f}] Z63_LENS: #1 cmd=0x01 len=8",
            f"[{base_s + 0.020:.6f}] Z502_FRAME dir=EX->EG bytes=256 spi=4 sio=1 family=4 route=2 kind=19 len=96 count=1 index=1 sum=ok",
            f"[{base_s + 0.030:.6f}] Z502_SHUTTER: half_press -> full_release seq=1",
            f"[{base_s + 0.040:.6f}] sdhci_send_command CMD24 arg=0x00001000",
            f"[{base_s + 0.045:.6f}] sdcard_write_block addr=0x00001000 len=512",
            f"[{base_s + 0.050:.6f}] sdcard_read_block addr=0x00001000 len=512",
            f"[{base_s + 0.060:.6f}] Z502_SHUTTER: liveview_recover seq=1",
        ]
    )

    for extra in extra_lines:
        lines.append(str(extra))

    dest_path.parent.mkdir(parents=True, exist_ok=True)
    dest_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return dest_path


def find_host_path_leaks(text: str) -> list[str]:
    """Return any leaked host absolute paths found in ``text``."""
    leaks: list[str] = []
    for regex in (_WIN_DRIVE_PATH_RE, _WSL_MOUNT_PATH_RE, _UNIX_HOME_PATH_RE):
        for match in regex.finditer(text):
            leaks.append(match.group(0))
    lowered = text.lower()
    for marker in _EXPLICIT_HOST_MARKERS:
        if marker.lower() in lowered and marker not in leaks:
            leaks.append(marker)
    return leaks


def _run_tool(
    cmd: Sequence[str],
    *,
    cwd: Path,
    timeout: float = 120.0,
) -> dict[str, Any]:
    """Execute a tool subprocess and capture returncode, timing, and trimmed output."""
    started = time.monotonic()
    try:
        proc = subprocess.run(
            list(cmd),
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
        duration_s = round(time.monotonic() - started, 4)
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "duration_s": duration_s,
            "stdout_tail": proc.stdout[-1500:] if proc.stdout else "",
            "stderr_tail": proc.stderr[-1500:] if proc.stderr else "",
        }
    except (OSError, subprocess.SubprocessError) as exc:
        return {
            "ok": False,
            "returncode": -1,
            "duration_s": round(time.monotonic() - started, 4),
            "stdout_tail": "",
            "stderr_tail": str(exc),
        }


def _load_json(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    if not path.is_file():
        return None, f"missing JSON file: {path.name}"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return None, f"invalid JSON in {path.name}: {exc}"
    if not isinstance(data, dict):
        return None, f"JSON root in {path.name} is not an object"
    return data, None


def _validate_m4_contract(
    data: dict[str, Any] | None,
    md_path: Path,
) -> tuple[bool, list[str]]:
    errors: list[str] = []
    if data is None:
        return False, ["m4_e2e report JSON unavailable"]

    required_keys = (
        "schema",
        "mode",
        "dry_run",
        "M4_DOD_PASS",
        "pass",
        "verdict",
        "stages",
        "files",
        "jpg_count",
        "nef_count",
        "errors",
    )
    missing = [k for k in required_keys if k not in data]
    if missing:
        errors.append(f"m4_e2e missing schema keys: {', '.join(missing)}")
    if data.get("schema") != "z502-c103-m4-e2e-verify/1":
        errors.append(f"m4_e2e unexpected schema: {data.get('schema')!r}")
    if data.get("M4_DOD_PASS") is not True or data.get("pass") is not True:
        errors.append(
            f"m4_e2e pass flags not True (M4_DOD_PASS={data.get('M4_DOD_PASS')!r}, pass={data.get('pass')!r})"
        )
    if data.get("verdict") != "M4_DOD_PASS":
        errors.append(f"m4_e2e expected verdict 'M4_DOD_PASS', got {data.get('verdict')!r}")
    if int(data.get("jpg_count", 0)) < 3 or int(data.get("nef_count", 0)) < 3:
        errors.append(
            f"m4_e2e insufficient media counts: jpg={data.get('jpg_count')}, nef={data.get('nef_count')}"
        )
    if not md_path.is_file() or "M4_DOD_PASS" not in md_path.read_text(encoding="utf-8"):
        errors.append("m4_e2e Markdown report missing or lacks M4_DOD_PASS verdict")

    return len(errors) == 0, errors


def _validate_m5_contract(
    data: dict[str, Any] | None,
    md_path: Path,
    expected_scenarios: Sequence[str],
) -> tuple[bool, list[str]]:
    errors: list[str] = []
    if data is None:
        return False, ["m5_v11 report JSON unavailable"]

    required_keys = (
        "schema",
        "verdict",
        "M5_DOD_PASS",
        "pass",
        "dry_run",
        "scenarios",
        "stages",
        "summary_matrix",
        "errors",
    )
    missing = [k for k in required_keys if k not in data]
    if missing:
        errors.append(f"m5_v11 missing schema keys: {', '.join(missing)}")
    if data.get("schema") != "z502-c103-m5-v11-full-verify/1":
        errors.append(f"m5_v11 unexpected schema: {data.get('schema')!r}")
    if data.get("M5_DOD_PASS") is not True or data.get("pass") is not True:
        errors.append(
            f"m5_v11 pass flags not True (M5_DOD_PASS={data.get('M5_DOD_PASS')!r}, pass={data.get('pass')!r})"
        )
    if data.get("verdict") != "M5_DOD_PASS":
        errors.append(f"m5_v11 expected verdict 'M5_DOD_PASS', got {data.get('verdict')!r}")
    if list(data.get("scenarios") or []) != list(expected_scenarios):
        errors.append(
            f"m5_v11 scenarios mismatch: expected {list(expected_scenarios)}, got {data.get('scenarios')!r}"
        )
    if not md_path.is_file() or "M5_DOD_PASS" not in md_path.read_text(encoding="utf-8"):
        errors.append("m5_v11 Markdown report missing or lacks M5_DOD_PASS verdict")

    return len(errors) == 0, errors


def _validate_z63log_contract(
    data: dict[str, Any] | None,
    md_path: Path,
    expected_heartbeats: int,
) -> tuple[bool, list[str]]:
    errors: list[str] = []
    if data is None:
        return False, ["parse_z63log report JSON unavailable"]

    required_keys = ("schema_version", "inputs", "filters", "summary", "timeline")
    missing = [k for k in required_keys if k not in data]
    if missing:
        errors.append(f"z63log missing schema keys: {', '.join(missing)}")
    if data.get("schema_version") != "1.0":
        errors.append(f"z63log unexpected schema_version: {data.get('schema_version')!r}")

    summary = data.get("summary")
    if not isinstance(summary, dict):
        errors.append("z63log summary is not an object")
        return False, errors

    if int(summary.get("anomaly_count", -1)) != 0:
        errors.append(f"z63log reported non-zero anomaly_count={summary.get('anomaly_count')}")
    if int(summary.get("UNMODELLED", -1)) != 0:
        errors.append(f"z63log reported UNMODELLED={summary.get('UNMODELLED')}")
    if int(summary.get("lens_valid_frames", 0)) < 1:
        errors.append("z63log expected at least 1 lens_valid_frames")
    if int(summary.get("sd_writes", 0)) < 1:
        errors.append("z63log expected at least 1 sd_writes")
    stream_counts = summary.get("stream_counts") or {}
    if int(stream_counts.get("shutter", 0)) < 1:
        errors.append("z63log expected at least 1 shutter stream event")

    timeline = data.get("timeline")
    if not isinstance(timeline, list) or not timeline:
        errors.append("z63log timeline is empty")
    else:
        folded_hb = any(
            isinstance(entry, dict)
            and entry.get("folded") is True
            and int(entry.get("count", 0)) >= expected_heartbeats
            for entry in timeline
        )
        if not folded_hb:
            errors.append(
                f"z63log heartbeat folding check failed (expected folded entry with count>={expected_heartbeats})"
            )

    if not md_path.is_file() or not md_path.read_text(encoding="utf-8").strip():
        errors.append("z63log Markdown report missing or empty")

    return len(errors) == 0, errors


def _validate_bundle_contracts(
    bundle_dir: Path,
    expected_kinds: Sequence[str],
) -> dict[str, dict[str, Any]]:
    """Validate release_bundle schema, verdict propagation, privacy, and zip integrity."""
    summary_json_path = bundle_dir / "summary.json"
    summary_md_path = bundle_dir / "summary.md"
    index_html_path = bundle_dir / "index.html"
    zip_path = bundle_dir / ZIP_FILENAME

    # 1. Schema check
    schema_errors: list[str] = []
    bundle_data, load_err = _load_json(summary_json_path)
    if load_err:
        schema_errors.append(load_err)
    if bundle_data is not None:
        required_keys = (
            "schema",
            "generated_at",
            "project",
            "roadmap",
            "patch_stack",
            "reports",
            "privacy",
        )
        missing = [k for k in required_keys if k not in bundle_data]
        if missing:
            schema_errors.append(f"summary.json missing keys: {', '.join(missing)}")
        if bundle_data.get("schema") != "z502-c103-release-bundle/1":
            schema_errors.append(f"unexpected release_bundle schema: {bundle_data.get('schema')!r}")
        priv = bundle_data.get("privacy") or {}
        if priv.get("strict_privacy") is not True or priv.get("passed") is not True:
            schema_errors.append(f"bundle privacy flag not PASS: {priv!r}")
        if int(priv.get("residual_path_leaks", -1)) != 0:
            schema_errors.append(
                f"bundle reported residual_path_leaks={priv.get('residual_path_leaks')}"
            )

    summary_md_text = ""
    if summary_md_path.is_file():
        summary_md_text = summary_md_path.read_text(encoding="utf-8")
        if not summary_md_text.strip():
            schema_errors.append("summary.md is empty")
    else:
        schema_errors.append("summary.md not generated")

    index_html_text = ""
    if index_html_path.is_file():
        index_html_text = index_html_path.read_text(encoding="utf-8")
        if not index_html_text.strip():
            schema_errors.append("index.html is empty")
    else:
        schema_errors.append("index.html not generated")

    # 2. Verdict propagation check
    verdict_errors: list[str] = []
    if bundle_data is None:
        verdict_errors.append("cannot verify verdict propagation without summary.json")
    else:
        reports_block = bundle_data.get("reports") or {}
        items = reports_block.get("items") or []
        by_kind = {
            item.get("kind"): item for item in items if isinstance(item, dict) and item.get("kind")
        }

        if int(reports_block.get("total", -1)) != len(expected_kinds):
            verdict_errors.append(
                f"expected {len(expected_kinds)} ingested reports, got {reports_block.get('total')}"
            )
        if int(reports_block.get("failed", 0)) > 0:
            verdict_errors.append(
                f"release_bundle recorded failed={reports_block.get('failed')} report(s)"
            )
        overall_verdict = str(reports_block.get("overall_verdict", ""))
        if overall_verdict in ("FAIL", "NO_REPORTS", ""):
            verdict_errors.append(f"release_bundle overall_verdict is {overall_verdict!r}")

        for kind in expected_kinds:
            if kind not in by_kind:
                verdict_errors.append(f"report kind {kind!r} missing from summary.json")
                continue
            item = by_kind[kind]
            verdict = str(item.get("verdict", ""))
            if verdict == "FAIL":
                verdict_errors.append(
                    f"report kind {kind!r} propagated FAIL verdict (raw={item.get('raw_verdict')!r})"
                )
            elif kind == "m4":
                if verdict != "PASS" or item.get("raw_verdict") != "M4_DOD_PASS":
                    verdict_errors.append(
                        f"m4 verdict propagation mismatch: verdict={verdict!r}, raw={item.get('raw_verdict')!r}"
                    )
            elif kind == "m5":
                if verdict != "PASS" or item.get("raw_verdict") != "M5_DOD_PASS":
                    verdict_errors.append(
                        f"m5 verdict propagation mismatch: verdict={verdict!r}, raw={item.get('raw_verdict')!r}"
                    )
            elif kind == "z63log":
                # parse_z63log JSON uses summary.anomaly_count=0 without a top-level verdict field
                # (so release_bundle marks it UNKNOWN unless extended); ensure it never reports FAIL
                # and verify the bundled z63log copy preserves anomaly_count == 0.
                if verdict not in ("PASS", "UNKNOWN"):
                    verdict_errors.append(f"z63log unexpected verdict: {verdict!r}")
                bundled_z63_path = bundle_dir / str(item.get("bundle_file", ""))
                bundled_z63, z63_err = _load_json(bundled_z63_path)
                if z63_err or bundled_z63 is None:
                    verdict_errors.append(f"bundled z63log unreadable: {z63_err}")
                elif int((bundled_z63.get("summary") or {}).get("anomaly_count", -1)) != 0:
                    verdict_errors.append("bundled z63log has non-zero anomaly_count")

            if summary_md_text and kind not in summary_md_text:
                verdict_errors.append(f"report kind {kind!r} missing from summary.md")
            if index_html_text and kind not in index_html_text:
                verdict_errors.append(f"report kind {kind!r} missing from index.html")

        for token in ("PASS", "M4_DOD_PASS", "M5_DOD_PASS"):
            if summary_md_text and token not in summary_md_text:
                verdict_errors.append(f"token {token!r} missing from summary.md")
            if index_html_text and token not in index_html_text:
                verdict_errors.append(f"token {token!r} missing from index.html")

    # 3. Privacy & zero host path leak check (disk files + zip entries)
    privacy_errors: list[str] = []
    disk_targets: list[tuple[str, Path]] = [
        ("summary.json", summary_json_path),
        ("summary.md", summary_md_path),
        ("index.html", index_html_path),
    ]
    reports_dir = bundle_dir / "reports"
    if reports_dir.is_dir():
        for rep_file in sorted(reports_dir.glob("*.json")):
            disk_targets.append((f"reports/{rep_file.name}", rep_file))

    for label, path in disk_targets:
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        leaks = find_host_path_leaks(text)
        if leaks:
            privacy_errors.append(
                f"host path leak in {label}: {leaks[:3]}"
            )

    # 4. ZIP integrity + ZIP entry privacy check
    zip_errors: list[str] = []
    if not zip_path.is_file():
        zip_errors.append(f"missing zip archive: {ZIP_FILENAME}")
    elif not zipfile.is_zipfile(zip_path):
        zip_errors.append(f"invalid zip archive: {ZIP_FILENAME}")
    else:
        try:
            with zipfile.ZipFile(zip_path, "r") as zf:
                bad_member = zf.testzip()
                if bad_member is not None:
                    zip_errors.append(f"corrupt zip member: {bad_member}")

                names = set(zf.namelist())
                required_members = {"summary.json", "summary.md", "index.html"}
                if bundle_data is not None:
                    for item in (bundle_data.get("reports") or {}).get("items") or []:
                        if isinstance(item, dict) and item.get("bundle_file"):
                            required_members.add(str(item["bundle_file"]))
                missing_members = sorted(required_members - names)
                if missing_members:
                    zip_errors.append(f"zip missing expected members: {', '.join(missing_members)}")

                for member in sorted(names):
                    member_path = Path(member)
                    if any(s.lower() in FORBIDDEN_EXTENSIONS for s in member_path.suffixes):
                        privacy_errors.append(f"zip contains forbidden extension: {member}")
                    if find_host_path_leaks(member):
                        privacy_errors.append(f"zip member name leaks host path: {member}")

                    raw_bytes = zf.read(member)
                    text = raw_bytes.decode("utf-8", errors="replace")
                    leaks = find_host_path_leaks(text)
                    if leaks:
                        privacy_errors.append(f"zip member {member} leaks host path: {leaks[:3]}")

                # Verify disk-vs-zip parity for top-level artifacts
                for fname, disk_path in (
                    ("summary.json", summary_json_path),
                    ("summary.md", summary_md_path),
                    ("index.html", index_html_path),
                ):
                    if fname in names and disk_path.is_file():
                        if zf.read(fname) != disk_path.read_bytes():
                            zip_errors.append(f"zip member {fname} differs from disk copy")
        except (OSError, zipfile.BadZipFile) as exc:
            zip_errors.append(f"failed reading zip archive: {exc}")

    return {
        "bundle_schema": {"ok": len(schema_errors) == 0, "errors": schema_errors},
        "verdict_propagation": {"ok": len(verdict_errors) == 0, "errors": verdict_errors},
        "privacy_zero_leaks": {"ok": len(privacy_errors) == 0, "errors": privacy_errors},
        "zip_integrity": {"ok": len(zip_errors) == 0, "errors": zip_errors},
    }


def parse_extra_report_spec(spec: str) -> tuple[str, Path]:
    if "=" not in spec:
        raise ValueError(f"invalid --extra-report {spec!r}; expected KIND=JSON_PATH")
    kind, raw_path = spec.split("=", 1)
    kind = kind.strip()
    raw_path = raw_path.strip()
    if not kind or not raw_path:
        raise ValueError(f"invalid --extra-report {spec!r}; both KIND and JSON_PATH must be non-empty")
    return kind, Path(raw_path)


def run_all_pipelines(
    *,
    repo_root: Path = REPO_ROOT,
    out_dir: Path = DEFAULT_OUT_DIR,
    keep_artifacts: bool = False,
    m5_scenarios: str = DEFAULT_M5_SCENARIOS,
    heartbeat_count: int = 100,
    extra_z63log_lines: Sequence[str] = (),
    extra_reports: Sequence[str] = (),
    json_out: Path | None = None,
    md_out: Path | None = None,
) -> dict[str, Any]:
    """Execute the full chained dry-run contract verification and return the report."""
    started = time.monotonic()
    repo_root = Path(repo_root).resolve()
    resolved_out_dir = out_dir if Path(out_dir).is_absolute() else (repo_root / out_dir)
    resolved_out_dir = resolved_out_dir.resolve()

    tools_dir = repo_root / "tools"
    m4_script = tools_dir / "m4_e2e_verify.py"
    m5_script = tools_dir / "m5_v11_full_verify.py"
    z63_script = tools_dir / "parse_z63log.py"
    bundle_script = tools_dir / "release_bundle.py"

    temp_ctx: tempfile.TemporaryDirectory[str] | None = None
    if keep_artifacts:
        work_dir = resolved_out_dir
        work_dir.mkdir(parents=True, exist_ok=True)
    else:
        temp_ctx = tempfile.TemporaryDirectory(prefix="z502_pipeline_contract_")
        work_dir = Path(temp_ctx.name).resolve()

    stages: dict[str, dict[str, Any]] = {}
    checks: dict[str, dict[str, Any]] = {}
    errors: list[str] = []

    try:
        reports_dir = work_dir / "reports"
        reports_dir.mkdir(parents=True, exist_ok=True)

        m4_work = work_dir / "m4_work"
        m4_json = reports_dir / "m4_e2e.json"
        m4_md = reports_dir / "m4_e2e.md"

        m5_work = work_dir / "m5_work"
        m5_json = reports_dir / "m5_v11.json"
        m5_md = reports_dir / "m5_v11.md"

        z63_log = work_dir / "synthetic_z63.log"
        z63_json = reports_dir / "z63log.json"
        z63_md = reports_dir / "z63log.md"

        bundle_dir = work_dir / "bundle"

        # ------------------------------------------------------------------
        # Stage 1: tools/m4_e2e_verify.py --dry-run --mode combo
        # ------------------------------------------------------------------
        s1 = _run_tool(
            [
                sys.executable,
                str(m4_script),
                "--dry-run",
                "--mode",
                "combo",
                "--out-dir",
                str(m4_work),
                "--json-out",
                str(m4_json),
                "--md-out",
                str(m4_md),
            ],
            cwd=repo_root,
        )
        m4_data, m4_load_err = _load_json(m4_json)
        m4_ok, m4_errs = _validate_m4_contract(m4_data, m4_md)
        if m4_load_err:
            m4_errs.insert(0, m4_load_err)
        if not s1["ok"]:
            m4_errs.insert(0, f"m4_e2e_verify exited with code {s1['returncode']}")
        stages["m4_e2e_verify"] = {
            **s1,
            "contract_ok": s1["ok"] and m4_ok,
            "verdict": m4_data.get("verdict") if m4_data else None,
            "errors": m4_errs,
        }
        checks["m4_schema_and_verdict"] = {"ok": s1["ok"] and m4_ok, "errors": m4_errs}
        errors.extend(m4_errs)

        # ------------------------------------------------------------------
        # Stage 2: tools/m5_v11_full_verify.py --dry-run --scenarios ...
        # ------------------------------------------------------------------
        expected_scenarios = [s.strip() for s in m5_scenarios.split(",") if s.strip()]
        s2 = _run_tool(
            [
                sys.executable,
                str(m5_script),
                "--dry-run",
                "--scenarios",
                m5_scenarios,
                "--out-dir",
                str(m5_work),
                "--json-out",
                str(m5_json),
                "--md-out",
                str(m5_md),
            ],
            cwd=repo_root,
        )
        m5_data, m5_load_err = _load_json(m5_json)
        m5_ok, m5_errs = _validate_m5_contract(m5_data, m5_md, expected_scenarios)
        if m5_load_err:
            m5_errs.insert(0, m5_load_err)
        if not s2["ok"]:
            m5_errs.insert(0, f"m5_v11_full_verify exited with code {s2['returncode']}")
        stages["m5_v11_full_verify"] = {
            **s2,
            "contract_ok": s2["ok"] and m5_ok,
            "verdict": m5_data.get("verdict") if m5_data else None,
            "scenarios": expected_scenarios,
            "errors": m5_errs,
        }
        checks["m5_schema_and_verdict"] = {"ok": s2["ok"] and m5_ok, "errors": m5_errs}
        errors.extend(m5_errs)

        # ------------------------------------------------------------------
        # Stage 3: tools/parse_z63log.py --fold-heartbeats --fail-on-anomaly
        # ------------------------------------------------------------------
        synthesize_z63log(
            z63_log,
            heartbeat_count=heartbeat_count,
            extra_lines=extra_z63log_lines,
        )
        s3 = _run_tool(
            [
                sys.executable,
                str(z63_script),
                "--input",
                str(z63_log),
                "--fold-heartbeats",
                "--fail-on-anomaly",
                "--json-out",
                str(z63_json),
                "--md-out",
                str(z63_md),
            ],
            cwd=repo_root,
        )
        z63_data, z63_load_err = _load_json(z63_json)
        z63_ok, z63_errs = _validate_z63log_contract(z63_data, z63_md, heartbeat_count)
        if z63_load_err:
            z63_errs.insert(0, z63_load_err)
        if not s3["ok"]:
            z63_errs.insert(0, f"parse_z63log exited with code {s3['returncode']}")
        stages["parse_z63log"] = {
            **s3,
            "contract_ok": s3["ok"] and z63_ok,
            "anomaly_count": (
                (z63_data.get("summary") or {}).get("anomaly_count")
                if isinstance(z63_data, dict)
                else None
            ),
            "errors": z63_errs,
        }
        checks["z63log_schema_and_folding"] = {"ok": s3["ok"] and z63_ok, "errors": z63_errs}
        errors.extend(z63_errs)

        # ------------------------------------------------------------------
        # Stage 4: tools/release_bundle.py --zip --strict-privacy
        # ------------------------------------------------------------------
        report_args: list[str] = [
            f"m4={m4_json}",
            f"m5={m5_json}",
            f"z63log={z63_json}",
        ]
        expected_kinds: list[str] = ["m4", "m5", "z63log"]
        for spec in extra_reports:
            kind, path = parse_extra_report_spec(spec)
            resolved_extra = path if path.is_absolute() else (repo_root / path)
            report_args.append(f"{kind}={resolved_extra}")
            expected_kinds.append(kind)

        bundle_cmd = [
            sys.executable,
            str(bundle_script),
            "--repo-root",
            str(repo_root),
            "--zip",
            "--strict-privacy",
            "--out-dir",
            str(bundle_dir),
        ]
        for rarg in report_args:
            bundle_cmd.extend(["--report", rarg])

        s4 = _run_tool(bundle_cmd, cwd=repo_root)
        bundle_checks = _validate_bundle_contracts(bundle_dir, expected_kinds)
        bundle_errs: list[str] = []
        if not s4["ok"]:
            bundle_errs.append(f"release_bundle exited with code {s4['returncode']}")
        for chk_name, chk_res in bundle_checks.items():
            checks[chk_name] = chk_res
            bundle_errs.extend(chk_res["errors"])

        stages["release_bundle"] = {
            **s4,
            "contract_ok": s4["ok"] and all(c["ok"] for c in bundle_checks.values()),
            "ingested_reports": expected_kinds,
            "errors": bundle_errs,
        }
        errors.extend(bundle_errs)

        overall_pass = (
            all(st["ok"] and st["contract_ok"] for st in stages.values())
            and all(chk["ok"] for chk in checks.values())
            and len(errors) == 0
        )

        report: dict[str, Any] = {
            "schema": SCHEMA_VERSION,
            "pass": overall_pass,
            "verdict": "PIPELINE_CONTRACT_PASS" if overall_pass else "PIPELINE_CONTRACT_FAIL",
            "keep_artifacts": keep_artifacts,
            "artifacts_dir": str(work_dir) if keep_artifacts else None,
            "bundle_dir": str(bundle_dir) if keep_artifacts else None,
            "stages": stages,
            "checks": checks,
            "errors": errors,
            "duration_s": round(time.monotonic() - started, 4),
        }

        if json_out is not None:
            json_out.parent.mkdir(parents=True, exist_ok=True)
            json_out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        if md_out is not None:
            md_out.parent.mkdir(parents=True, exist_ok=True)
            md_out.write_text(render_markdown(report), encoding="utf-8")

        return report
    finally:
        if temp_ctx is not None:
            temp_ctx.cleanup()


def render_markdown(report: dict[str, Any]) -> str:
    """Render a concise Markdown summary of the cross-pipeline contract run."""
    verdict = str(report.get("verdict", "PIPELINE_CONTRACT_FAIL"))
    passed = bool(report.get("pass", False))
    lines: list[str] = [
        "# Cross-Pipeline Contract & E2E Dry-Run Verification Report",
        "",
        f"**VERDICT: {verdict}**",
        "",
        f"- **Schema**: `{report.get('schema', SCHEMA_VERSION)}`",
        f"- **Pass**: `{str(passed).lower()}`",
        f"- **Keep Artifacts**: `{str(bool(report.get('keep_artifacts'))).lower()}`",
        f"- **Duration**: `{report.get('duration_s', 0.0)}s`",
        "",
        "## Chained Pipeline Stages",
        "",
        "| Stage | Exit Code | Contract | Duration (s) |",
        "| --- | ---: | --- | ---: |",
    ]

    for stage_name, st in (report.get("stages") or {}).items():
        status = "PASS" if st.get("ok") and st.get("contract_ok") else "FAIL"
        lines.append(
            f"| `{stage_name}` | {st.get('returncode')} | **{status}** | {float(st.get('duration_s', 0.0)):.4f} |"
        )

    lines.extend(
        [
            "",
            "## Cross-Contract Checks",
            "",
            "| Check | Result | Errors |",
            "| --- | --- | ---: |",
        ]
    )
    for chk_name, chk in (report.get("checks") or {}).items():
        res = "PASS" if chk.get("ok") else "FAIL"
        lines.append(f"| `{chk_name}` | **{res}** | {len(chk.get('errors') or [])} |")

    errs = report.get("errors") or []
    lines.extend(["", "## Diagnostics", ""])
    if passed and not errs:
        lines.append("All chained dry-run stages and cross-pipeline contract assertions passed.")
    else:
        lines.append(f"Contract verification **FAILED** with `{len(errs)}` error(s):")
        lines.append("")
        for err in errs:
            clean = str(err).replace("\r", " ").replace("\n", " ")
            lines.append(f"- {clean}")

    return "\n".join(lines).rstrip() + "\n"


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Cross-pipeline contract verifier: chains m4_e2e_verify (--dry-run), "
            "m5_v11_full_verify (--dry-run), parse_z63log (--fold-heartbeats --fail-on-anomaly), "
            "and release_bundle (--zip --strict-privacy)."
        )
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=REPO_ROOT,
        help="Repository root directory (default: auto-detected repo root).",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=DEFAULT_OUT_DIR,
        help=f"Working/output directory when --keep-artifacts is set (default: {DEFAULT_OUT_DIR.as_posix()}/).",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        default=None,
        help="Write structured JSON contract report to this path.",
    )
    parser.add_argument(
        "--md-out",
        type=Path,
        default=None,
        help="Write Markdown contract report to this path.",
    )
    parser.add_argument(
        "--keep-artifacts",
        action="store_true",
        help="Preserve generated stage reports and release bundle under --out-dir (default: clean up temp workdir).",
    )
    parser.add_argument(
        "--m5-scenarios",
        type=str,
        default=DEFAULT_M5_SCENARIOS,
        help=f"Comma-separated M5 pre-capture scenarios (default: {DEFAULT_M5_SCENARIOS}).",
    )
    parser.add_argument(
        "--extra-report",
        action="append",
        default=[],
        metavar="KIND=JSON_PATH",
        help="Optional extra acceptance report(s) forwarded to release_bundle.py (repeatable).",
    )
    parser.add_argument(
        "--z63log-extra-line",
        action="append",
        default=[],
        help="Optional extra line(s) appended to the synthetic z63log input (repeatable).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    try:
        for spec in args.extra_report:
            parse_extra_report_spec(spec)
    except ValueError as exc:
        print(f"verify_all_pipelines: ERROR: {exc}", file=sys.stderr)
        return 1

    report = run_all_pipelines(
        repo_root=args.repo_root,
        out_dir=args.out_dir,
        keep_artifacts=args.keep_artifacts,
        m5_scenarios=args.m5_scenarios,
        extra_z63log_lines=args.z63log_extra_line,
        extra_reports=args.extra_report,
        json_out=args.json_out,
        md_out=args.md_out,
    )

    if args.json_out is None:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"verify_all_pipelines: {report['verdict']} "
            f"(stages={len(report['stages'])}, checks={len(report['checks'])}, "
            f"errors={len(report['errors'])}, duration={report['duration_s']}s)"
        )

    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
