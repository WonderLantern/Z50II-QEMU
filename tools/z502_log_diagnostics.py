#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""QEMU co-simulation log diagnostics and regression diff tool for Nikon Z50II C1.03.

Parses Z50II QEMU 10.2.4 stderr/trace logs using only the Python standard library,
extracting structured counts and first/last samples for hard faults, capture/display
pipelines, lens/MCU/DSP/SD telemetry, strict fault gating, and two-log regression
diffs with JSON and Markdown export.
"""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import sys
from typing import Any, Iterable, Sequence


SCHEMA_VERSION = "1.0"

# Hard fault markers
RE_UNMODELLED = re.compile(r"\bunmodell?ed\b", re.IGNORECASE)
RE_UNMODELLED_ADDR = re.compile(
    r"(?:\b(?:addr|address|mmio|offset|pa|va)\s*[:=]\s*(?P<a1>0x[0-9a-fA-F]+))"
    r"|(?:@\s*(?P<a2>0x[0-9a-fA-F]+))"
    r"|(?:\b(?:read|write|access)\s+(?:at\s+)?(?P<a3>0x[0-9a-fA-F]+))",
    re.IGNORECASE,
)
RE_UNMODELLED_PC = re.compile(
    r"\b(?:pc|rip|eip|elr)\s*[:=]\s*(?P<pc>0x[0-9a-fA-F]+)",
    re.IGNORECASE,
)
RE_Z63_STOP = re.compile(r"\bZ63_STOP\b", re.IGNORECASE)
RE_I2C_0X38_NACK = re.compile(
    r"(?:\b0x38\b[^\n]*\bNACK\b)|(?:\bNACK\b[^\n]*\b0x38\b)",
    re.IGNORECASE,
)
RE_I2C_BANK = re.compile(r"\bbank\s*(?P<bank>\d+)\b", re.IGNORECASE)
RE_SIO_NO_PEER = re.compile(
    r"\bZ63_SIO\b[^\n]*\binstance\s*(?:=|\s)\s*(?P<inst>\d+)\b"
    r"[^\n]*\bhas\s+TX\s+words\s+and\s+no\s+peer\b",
    re.IGNORECASE,
)

# Capture & display pipeline
RE_STATISTICS_DMA = re.compile(r"\bZ9_STATISTICS_DMA\b")
RE_D980 = re.compile(r"\bZ9_D980\b")
RE_RAW_1514 = re.compile(r"\bRAW[\s_]+1514\b", re.IGNORECASE)
RE_MIPU_LV = re.compile(r"\bMIPU_LV\b")
RE_TENC = re.compile(r"\bZ9_TENC\b")
RE_TENC_WRITE = re.compile(r"\b(?:write|wr|w32|w16|w8)\b", re.IGNORECASE)
RE_TENC_READ = re.compile(r"\bread\b", re.IGNORECASE)
RE_JPEG = re.compile(r"\bZ9_JPEG\b")

# Lens & MCU
RE_LENS_VALID = re.compile(
    r"(?:\bZ63_LENS:\s*#\d+\s+cmd\b)|(?:\bZ63_LENS\b[^\n]*\bvalid\s+frame\b)",
    re.IGNORECASE,
)
RE_LENS_UNPOWERED = re.compile(
    r"(?:\bZ63_LENS:\s*request\s+on\s*\([^)]*(?:unpowered|off)[^)]*\))"
    r"|(?:\bZ63_LENS\b[^\n]*\bunpowered\b)"
    r"|(?:\bZ502_LENS_TRACE:[^\n]*\bevent=req\b[^\n]*\bpowered=0\b)",
    re.IGNORECASE,
)
RE_Z502_FRAME = re.compile(r"\bZ502_FRAME\b")
RE_FAMILY = re.compile(r"\bfamily=(?P<family>\d+)\b")

# DSP mailbox
RE_DSP_LINE = re.compile(r"\b(?:[A-Z0-9_]*DSP[A-Z0-9_]*|DSP)\b", re.IGNORECASE)
RE_DSP_CODES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("dsp_mailbox_0x1a", re.compile(r"\b0x0*1a\b", re.IGNORECASE)),
    ("dsp_mailbox_0x1b", re.compile(r"\b0x0*1b\b", re.IGNORECASE)),
    ("dsp_mailbox_0x19", re.compile(r"\b0x0*19\b", re.IGNORECASE)),
    ("dsp_mailbox_0xffffffff", re.compile(r"\b0xffffffff\b", re.IGNORECASE)),
)

# SD read/write blocks
RE_SD_READ = re.compile(
    r"(?:\bsdcard_read_block\b)"
    r"|(?:\bsdhci_send_command\s+CMD1[78]\b)"
    r"|(?:\b(?:Z63_SD|Z502_SD|SD|SDHCI)\b[^\n]*\bread\b[^\n]*\b(?:block|blk|sector)s?\b)",
    re.IGNORECASE,
)
RE_SD_WRITE = re.compile(
    r"(?:\bsdcard_write_block\b)"
    r"|(?:\bsdhci_send_command\s+CMD2[45]\b)"
    r"|(?:\b(?:Z63_SD|Z502_SD|SD|SDHCI)\b[^\n]*\bwrite\b[^\n]*\b(?:block|blk|sector)s?\b)",
    re.IGNORECASE,
)
RE_SD_BLOCK_COUNT = re.compile(
    r"(?:\b(?:blocks|nblocks|blk_cnt|block_count|count|sectors)\s*[:=]\s*(?P<n1>\d+)\b)"
    r"|(?:\b(?P<n2>\d+)\s+(?:blocks|blks|sectors)\b)",
    re.IGNORECASE,
)


METRIC_SPECS: tuple[tuple[str, str, str], ...] = (
    # (key, category, human_label)
    ("unmodelled", "hard_faults", "UNMODELLED"),
    ("z63_stop", "hard_faults", "Z63_STOP"),
    ("i2c_0x38_nack", "hard_faults", "I2C 0x38 NACK (total)"),
    ("i2c_bank0_0x38_nack", "hard_faults", "I2C bank 0 0x38 NACK"),
    ("i2c_bank3_0x38_nack", "hard_faults", "I2C bank 3 0x38 NACK"),
    ("sio_no_peer", "hard_faults", "SIO TX words no peer"),
    ("statistics_dma_frames", "capture_display", "Z9_STATISTICS_DMA frames"),
    ("d980_lines", "capture_display", "Z9_D980 lines"),
    ("raw_1514_lines", "capture_display", "RAW 1514 lines"),
    ("mipu_lv_lines", "capture_display", "MIPU_LV lines"),
    ("tenc_writes", "capture_display", "Z9_TENC writes"),
    ("jpeg_jobs", "capture_display", "Z9_JPEG jobs"),
    ("lens_valid_frames", "lens_mcu_dsp_sd", "Z63_LENS valid frames"),
    ("lens_unpowered_req", "lens_mcu_dsp_sd", "Z63_LENS unpowered REQ"),
    ("z502_frame_total", "lens_mcu_dsp_sd", "Z502_FRAME total"),
    ("z502_frame_family9", "lens_mcu_dsp_sd", "Z502_FRAME family=9"),
    ("dsp_mailbox_0x1a", "lens_mcu_dsp_sd", "DSP mailbox 0x1a"),
    ("dsp_mailbox_0x1b", "lens_mcu_dsp_sd", "DSP mailbox 0x1b"),
    ("dsp_mailbox_0x19", "lens_mcu_dsp_sd", "DSP mailbox 0x19"),
    ("dsp_mailbox_0xffffffff", "lens_mcu_dsp_sd", "DSP mailbox 0xffffffff"),
    ("sd_read_blocks", "lens_mcu_dsp_sd", "SD read blocks"),
    ("sd_write_blocks", "lens_mcu_dsp_sd", "SD write blocks"),
)

METRIC_KEYS: tuple[str, ...] = tuple(spec[0] for spec in METRIC_SPECS)
METRIC_LABELS: dict[str, str] = {spec[0]: spec[2] for spec in METRIC_SPECS}


def normalize_hex(raw: str | None) -> str:
    """Normalize a hex string such as '0x001020' to lowercase '0x1020'."""
    if not raw:
        return "unknown"
    try:
        return hex(int(raw, 16))
    except ValueError:
        return raw.lower()


def _extract_sd_blocks(line: str) -> int:
    m = RE_SD_BLOCK_COUNT.search(line)
    if m:
        val = m.group("n1") or m.group("n2")
        if val is not None:
            parsed = int(val)
            if parsed > 0:
                return parsed
    return 1


@dataclass
class MetricRecord:
    count: int = 0
    first_sample: dict[str, Any] | None = None
    last_sample: dict[str, Any] | None = None

    def record(self, line_no: int, line: str, amount: int = 1) -> None:
        self.count += amount
        sample = {"line_no": line_no, "line": line}
        if self.first_sample is None:
            self.first_sample = sample
        self.last_sample = sample

    def to_dict(self) -> dict[str, Any]:
        return {
            "count": self.count,
            "first_sample": self.first_sample,
            "last_sample": self.last_sample,
        }


@dataclass
class UnmodelledSite:
    address: str
    pc: str
    count: int = 0
    first_line: int = 0
    last_line: int = 0
    sample: str = ""

    @property
    def key(self) -> str:
        return f"{self.address}@{self.pc}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "address": self.address,
            "pc": self.pc,
            "count": self.count,
            "first_line": self.first_line,
            "last_line": self.last_line,
            "sample": self.sample,
        }


@dataclass
class LogDiagnostics:
    source: str
    total_lines: int
    metrics: dict[str, MetricRecord] = field(default_factory=dict)
    unmodelled_sites: list[UnmodelledSite] = field(default_factory=list)
    sio_no_peer_instances: dict[str, int] = field(default_factory=dict)
    z502_frame_families: dict[str, int] = field(default_factory=dict)

    def metric_count(self, key: str) -> int:
        rec = self.metrics.get(key)
        return rec.count if rec is not None else 0

    @property
    def strict_passed(self) -> bool:
        return (
            self.metric_count("unmodelled") == 0
            and self.metric_count("z63_stop") == 0
            and self.metric_count("i2c_0x38_nack") == 0
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "mode": "single",
            "source": self.source,
            "total_lines": self.total_lines,
            "strict_passed": self.strict_passed,
            "counts": {k: self.metric_count(k) for k in METRIC_KEYS},
            "metrics": {k: self.metrics[k].to_dict() for k in METRIC_KEYS},
            "unmodelled_sites": [site.to_dict() for site in self.unmodelled_sites],
            "sio_no_peer_instances": dict(sorted(self.sio_no_peer_instances.items(), key=lambda kv: int(kv[0]))),
            "z502_frame_families": dict(sorted(self.z502_frame_families.items(), key=lambda kv: int(kv[0]))),
        }


def analyze_lines(lines: Iterable[str], source: str = "<memory>") -> LogDiagnostics:
    """Analyze an iterable of QEMU log lines into structured diagnostics."""
    metrics: dict[str, MetricRecord] = {k: MetricRecord() for k in METRIC_KEYS}
    unmodelled_map: dict[tuple[str, str], UnmodelledSite] = {}
    sio_instances: Counter[int] = Counter()
    frame_families: Counter[int] = Counter()
    total_lines = 0

    for line_no, raw_line in enumerate(lines, start=1):
        total_lines += 1
        line = raw_line.rstrip("\r\n")
        if not line.strip():
            continue

        # --- Hard fault markers ---
        if RE_UNMODELLED.search(line):
            metrics["unmodelled"].record(line_no, line)
            addr_m = RE_UNMODELLED_ADDR.search(line)
            raw_addr = None
            if addr_m:
                raw_addr = addr_m.group("a1") or addr_m.group("a2") or addr_m.group("a3")
            pc_m = RE_UNMODELLED_PC.search(line)
            raw_pc = pc_m.group("pc") if pc_m else None
            addr = normalize_hex(raw_addr)
            pc = normalize_hex(raw_pc)
            site_key = (addr, pc)
            site = unmodelled_map.get(site_key)
            if site is None:
                unmodelled_map[site_key] = UnmodelledSite(
                    address=addr,
                    pc=pc,
                    count=1,
                    first_line=line_no,
                    last_line=line_no,
                    sample=line,
                )
            else:
                site.count += 1
                site.last_line = line_no

        if RE_Z63_STOP.search(line):
            metrics["z63_stop"].record(line_no, line)

        if RE_I2C_0X38_NACK.search(line):
            metrics["i2c_0x38_nack"].record(line_no, line)
            bank_m = RE_I2C_BANK.search(line)
            if bank_m:
                bank_num = int(bank_m.group("bank"))
                if bank_num == 0:
                    metrics["i2c_bank0_0x38_nack"].record(line_no, line)
                elif bank_num == 3:
                    metrics["i2c_bank3_0x38_nack"].record(line_no, line)

        sio_m = RE_SIO_NO_PEER.search(line)
        if sio_m:
            metrics["sio_no_peer"].record(line_no, line)
            sio_instances[int(sio_m.group("inst"))] += 1

        # --- Capture & display pipeline ---
        if RE_STATISTICS_DMA.search(line):
            metrics["statistics_dma_frames"].record(line_no, line)
        if RE_D980.search(line):
            metrics["d980_lines"].record(line_no, line)
        if RE_RAW_1514.search(line):
            metrics["raw_1514_lines"].record(line_no, line)
        if RE_MIPU_LV.search(line):
            metrics["mipu_lv_lines"].record(line_no, line)
        if RE_TENC.search(line):
            if RE_TENC_WRITE.search(line) or not RE_TENC_READ.search(line):
                metrics["tenc_writes"].record(line_no, line)
        if RE_JPEG.search(line):
            metrics["jpeg_jobs"].record(line_no, line)

        # --- Lens & MCU ---
        if RE_LENS_VALID.search(line):
            metrics["lens_valid_frames"].record(line_no, line)
        if RE_LENS_UNPOWERED.search(line):
            metrics["lens_unpowered_req"].record(line_no, line)

        if RE_Z502_FRAME.search(line):
            metrics["z502_frame_total"].record(line_no, line)
            fam_m = RE_FAMILY.search(line)
            if fam_m:
                fam = int(fam_m.group("family"))
                frame_families[fam] += 1
                if fam == 9:
                    metrics["z502_frame_family9"].record(line_no, line)

        # --- DSP mailbox ---
        if RE_DSP_LINE.search(line):
            for metric_key, code_re in RE_DSP_CODES:
                if code_re.search(line):
                    metrics[metric_key].record(line_no, line)

        # --- SD read/write block totals ---
        if RE_SD_READ.search(line):
            metrics["sd_read_blocks"].record(line_no, line, amount=_extract_sd_blocks(line))
        if RE_SD_WRITE.search(line):
            metrics["sd_write_blocks"].record(line_no, line, amount=_extract_sd_blocks(line))

    sorted_sites = sorted(
        unmodelled_map.values(),
        key=lambda s: (s.address, s.pc),
    )

    return LogDiagnostics(
        source=source,
        total_lines=total_lines,
        metrics=metrics,
        unmodelled_sites=sorted_sites,
        sio_no_peer_instances={str(k): v for k, v in sorted(sio_instances.items())},
        z502_frame_families={str(k): v for k, v in sorted(frame_families.items())},
    )


def analyze_log_file(path: Path) -> LogDiagnostics:
    """Read and analyze a QEMU log file from disk."""
    if not path.exists():
        raise FileNotFoundError(f"Log file not found: {path}")
    if not path.is_file():
        raise IsADirectoryError(f"Log path is not a regular file: {path}")
    with path.open("r", encoding="utf-8", errors="replace") as fh:
        return analyze_lines(fh, source=str(path))


def format_delta(delta: int) -> str:
    if delta > 0:
        return f"+{delta}"
    return str(delta)


def compare_diagnostics(
    baseline: LogDiagnostics,
    candidate: LogDiagnostics,
) -> dict[str, Any]:
    """Compare baseline and candidate diagnostics and flag regressions."""
    deltas: dict[str, dict[str, Any]] = {}
    for key in METRIC_KEYS:
        base_val = baseline.metric_count(key)
        cand_val = candidate.metric_count(key)
        diff = cand_val - base_val
        deltas[key] = {
            "label": METRIC_LABELS[key],
            "baseline": base_val,
            "candidate": cand_val,
            "delta": diff,
            "delta_str": format_delta(diff),
        }

    base_sites = {(s.address, s.pc): s for s in baseline.unmodelled_sites}
    cand_sites = {(s.address, s.pc): s for s in candidate.unmodelled_sites}

    new_unmodelled_sites = [
        cand_sites[k].to_dict()
        for k in sorted(cand_sites.keys() - base_sites.keys())
    ]
    resolved_unmodelled_sites = [
        base_sites[k].to_dict()
        for k in sorted(base_sites.keys() - cand_sites.keys())
    ]

    regressions: list[dict[str, Any]] = []
    if new_unmodelled_sites:
        regressions.append(
            {
                "kind": "new_unmodelled_sites",
                "detail": f"{len(new_unmodelled_sites)} newly introduced UNMODELLED address+PC site(s)",
                "sites": new_unmodelled_sites,
            }
        )
    if deltas["unmodelled"]["delta"] > 0:
        regressions.append(
            {
                "kind": "unmodelled_count_increased",
                "baseline": deltas["unmodelled"]["baseline"],
                "candidate": deltas["unmodelled"]["candidate"],
                "delta": deltas["unmodelled"]["delta"],
                "detail": f"UNMODELLED count increased by {deltas['unmodelled']['delta_str']}",
            }
        )
    if deltas["z63_stop"]["delta"] > 0:
        regressions.append(
            {
                "kind": "z63_stop_increased",
                "baseline": deltas["z63_stop"]["baseline"],
                "candidate": deltas["z63_stop"]["candidate"],
                "delta": deltas["z63_stop"]["delta"],
                "detail": f"Z63_STOP count increased by {deltas['z63_stop']['delta_str']}",
            }
        )
    if deltas["i2c_0x38_nack"]["delta"] > 0:
        regressions.append(
            {
                "kind": "i2c_0x38_nack_increased",
                "baseline": deltas["i2c_0x38_nack"]["baseline"],
                "candidate": deltas["i2c_0x38_nack"]["candidate"],
                "delta": deltas["i2c_0x38_nack"]["delta"],
                "detail": f"I2C 0x38 NACK count increased by {deltas['i2c_0x38_nack']['delta_str']}",
            }
        )

    has_regression = bool(regressions)
    return {
        "schema_version": SCHEMA_VERSION,
        "mode": "diff",
        "baseline_source": baseline.source,
        "candidate_source": candidate.source,
        "has_regression": has_regression,
        "candidate_strict_passed": candidate.strict_passed,
        "regressions": regressions,
        "new_unmodelled_sites": new_unmodelled_sites,
        "resolved_unmodelled_sites": resolved_unmodelled_sites,
        "deltas": deltas,
        "baseline": baseline.to_dict(),
        "candidate": candidate.to_dict(),
    }


def render_single_markdown(diag: LogDiagnostics) -> str:
    """Render single-log diagnostics as a Markdown report."""
    lines: list[str] = [
        "# Z50II QEMU Log Diagnostics",
        "",
        f"- **Source**: `{diag.source}`",
        f"- **Total Lines**: {diag.total_lines}",
        f"- **Strict Fault Gate**: `{'PASS' if diag.strict_passed else 'FAIL'}`",
        "",
        "## Telemetry Metrics",
        "",
        "| Metric | Count | First Line | Last Line |",
        "| --- | ---: | ---: | ---: |",
    ]
    for key in METRIC_KEYS:
        rec = diag.metrics[key]
        first_ln = str(rec.first_sample["line_no"]) if rec.first_sample else "-"
        last_ln = str(rec.last_sample["line_no"]) if rec.last_sample else "-"
        lines.append(f"| {METRIC_LABELS[key]} | {rec.count} | {first_ln} | {last_ln} |")

    if diag.unmodelled_sites:
        lines.extend(
            [
                "",
                "## Unique UNMODELLED Sites (Address + PC)",
                "",
                "| Address | PC | Count | First Line | Last Line |",
                "| --- | --- | ---: | ---: | ---: |",
            ]
        )
        for site in diag.unmodelled_sites:
            lines.append(
                f"| `{site.address}` | `{site.pc}` | {site.count} | {site.first_line} | {site.last_line} |"
            )

    if diag.sio_no_peer_instances:
        lines.extend(["", "## SIO No-Peer Instances", ""])
        for inst, cnt in sorted(diag.sio_no_peer_instances.items(), key=lambda kv: int(kv[0])):
            lines.append(f"- `instance {inst}`: {cnt}")

    if diag.z502_frame_families:
        lines.extend(["", "## Z502_FRAME Families", ""])
        for fam, cnt in sorted(diag.z502_frame_families.items(), key=lambda kv: int(kv[0])):
            lines.append(f"- `family={fam}`: {cnt}")

    lines.append("")
    return "\n".join(lines)


def render_diff_markdown(diff: dict[str, Any]) -> str:
    """Render two-log regression diff as a Markdown report."""
    status = "REGRESSION" if diff["has_regression"] else "PASS"
    lines: list[str] = [
        "# Z50II QEMU Log Regression Diff",
        "",
        f"- **Baseline**: `{diff['baseline_source']}`",
        f"- **Candidate**: `{diff['candidate_source']}`",
        f"- **Regression Gate**: `{status}`",
        f"- **Candidate Strict Gate**: `{'PASS' if diff['candidate_strict_passed'] else 'FAIL'}`",
        "",
        "## Metric Deltas",
        "",
        "| Metric | Baseline | Candidate | Delta |",
        "| --- | ---: | ---: | ---: |",
    ]
    for key in METRIC_KEYS:
        row = diff["deltas"][key]
        lines.append(
            f"| {row['label']} | {row['baseline']} | {row['candidate']} | {row['delta_str']} |"
        )

    lines.extend(["", "## Regressions", ""])
    if diff["regressions"]:
        for reg in diff["regressions"]:
            lines.append(f"- **{reg['kind']}**: {reg['detail']}")
    else:
        lines.append("- None")

    if diff["new_unmodelled_sites"]:
        lines.extend(
            [
                "",
                "## Newly Introduced UNMODELLED Sites",
                "",
                "| Address | PC | Count | First Line |",
                "| --- | --- | ---: | ---: |",
            ]
        )
        for site in diff["new_unmodelled_sites"]:
            lines.append(
                f"| `{site['address']}` | `{site['pc']}` | {site['count']} | {site['first_line']} |"
            )

    if diff["resolved_unmodelled_sites"]:
        lines.extend(
            [
                "",
                "## Resolved UNMODELLED Sites",
                "",
                "| Address | PC | Baseline Count |",
                "| --- | --- | ---: |",
            ]
        )
        for site in diff["resolved_unmodelled_sites"]:
            lines.append(
                f"| `{site['address']}` | `{site['pc']}` | {site['count']} |"
            )

    lines.append("")
    return "\n".join(lines)


def render_single_text(diag: LogDiagnostics) -> str:
    """Render compact human-readable terminal summary for a single log."""
    lines = [
        f"Log: {diag.source} ({diag.total_lines} lines)",
        (
            f"Hard faults: UNMODELLED={diag.metric_count('unmodelled')} "
            f"(unique_sites={len(diag.unmodelled_sites)}), "
            f"Z63_STOP={diag.metric_count('z63_stop')}, "
            f"i2c_0x38_nack={diag.metric_count('i2c_0x38_nack')} "
            f"(bank0={diag.metric_count('i2c_bank0_0x38_nack')}, "
            f"bank3={diag.metric_count('i2c_bank3_0x38_nack')}), "
            f"sio_no_peer={diag.metric_count('sio_no_peer')}"
        ),
        (
            f"Capture/Display: Z9_STATISTICS_DMA={diag.metric_count('statistics_dma_frames')}, "
            f"Z9_D980={diag.metric_count('d980_lines')}, "
            f"RAW_1514={diag.metric_count('raw_1514_lines')}, "
            f"MIPU_LV={diag.metric_count('mipu_lv_lines')}, "
            f"Z9_TENC_writes={diag.metric_count('tenc_writes')}, "
            f"Z9_JPEG={diag.metric_count('jpeg_jobs')}"
        ),
        (
            f"Lens/MCU/DSP/SD: lens_valid={diag.metric_count('lens_valid_frames')}, "
            f"lens_unpowered_req={diag.metric_count('lens_unpowered_req')}, "
            f"Z502_FRAME={diag.metric_count('z502_frame_total')} "
            f"(family9={diag.metric_count('z502_frame_family9')}), "
            f"DSP[0x1a={diag.metric_count('dsp_mailbox_0x1a')}, "
            f"0x1b={diag.metric_count('dsp_mailbox_0x1b')}, "
            f"0x19={diag.metric_count('dsp_mailbox_0x19')}, "
            f"0xffffffff={diag.metric_count('dsp_mailbox_0xffffffff')}], "
            f"SD[read={diag.metric_count('sd_read_blocks')}, "
            f"write={diag.metric_count('sd_write_blocks')}]"
        ),
        f"Strict gate: {'PASS' if diag.strict_passed else 'FAIL'}",
    ]
    return "\n".join(lines)


def render_diff_text(diff: dict[str, Any]) -> str:
    """Render compact human-readable terminal summary for a two-log diff."""
    d = diff["deltas"]
    lines = [
        f"Baseline:  {diff['baseline_source']}",
        f"Candidate: {diff['candidate_source']}",
        (
            f"Fault deltas: UNMODELLED={d['unmodelled']['delta_str']} "
            f"(new_sites={len(diff['new_unmodelled_sites'])}), "
            f"Z63_STOP={d['z63_stop']['delta_str']}, "
            f"i2c_0x38_nack={d['i2c_0x38_nack']['delta_str']}, "
            f"sio_no_peer={d['sio_no_peer']['delta_str']}"
        ),
        f"Regression gate: {'REGRESSION' if diff['has_regression'] else 'PASS'}",
    ]
    for reg in diff["regressions"]:
        lines.append(f"  - [{reg['kind']}] {reg['detail']}")
    return "\n".join(lines)


def _write_output(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="z502_log_diagnostics.py",
        description="Nikon Z50II QEMU co-simulation log diagnostics and regression diff tool.",
    )
    parser.add_argument(
        "--log",
        type=Path,
        help="Path to a single QEMU stderr/trace log to analyze.",
    )
    parser.add_argument(
        "--baseline",
        type=Path,
        help="Path to baseline QEMU log for two-log regression diff.",
    )
    parser.add_argument(
        "--candidate",
        type=Path,
        help="Path to candidate QEMU log for two-log regression diff.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 if UNMODELLED > 0, Z63_STOP > 0, or i2c_0x38_nack > 0.",
    )
    parser.add_argument(
        "--fail-on-regression",
        action="store_true",
        help="In diff mode, exit 1 if new UNMODELLED, Z63_STOP, or i2c_0x38_nack appear in candidate.",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        help="Write structured diagnostics or diff report to this JSON file.",
    )
    parser.add_argument(
        "--md-out",
        type=Path,
        help="Write formatted diagnostics or diff report to this Markdown file.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    single_mode = args.log is not None
    diff_mode = args.baseline is not None or args.candidate is not None

    if single_mode and diff_mode:
        parser.error("--log cannot be combined with --baseline/--candidate")
    if not single_mode and not diff_mode:
        parser.error("Provide either --log <qemu.log> or both --baseline <a.log> --candidate <b.log>")
    if diff_mode and (args.baseline is None or args.candidate is None):
        parser.error("--baseline and --candidate must be provided together")

    try:
        if single_mode:
            diag = analyze_log_file(args.log)
            payload = diag.to_dict()
            if args.json_out is not None:
                _write_output(args.json_out, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
            if args.md_out is not None:
                _write_output(args.md_out, render_single_markdown(diag))
            print(render_single_text(diag))
            if args.strict and not diag.strict_passed:
                return 1
            return 0

        baseline = analyze_log_file(args.baseline)
        candidate = analyze_log_file(args.candidate)
        diff = compare_diagnostics(baseline, candidate)
        if args.json_out is not None:
            _write_output(args.json_out, json.dumps(diff, indent=2, ensure_ascii=False) + "\n")
        if args.md_out is not None:
            _write_output(args.md_out, render_diff_markdown(diff))
        print(render_diff_text(diff))
        if args.fail_on_regression and diff["has_regression"]:
            return 1
        if args.strict and not candidate.strict_passed:
            return 1
        return 0
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
