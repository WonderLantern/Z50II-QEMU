#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Parse and distill mixed z63log-c103 and QEMU stderr trace logs.

Turns high-volume Z50II C1.03 emulation logs (EG/MCU heartbeats, Z502_FRAME,
Z63_LENS / Z502_LENS_TRACE, Z502_SHUTTER / Z63_SHUTTER, SD traces, UNMODELLED,
Z63_STOP, I2C 0x38 NACK, and camera Err codes) into a folded event timeline
with milestone summaries, anomaly gating, and JSON/Markdown exports.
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

# z63log-c103 lines: "<seq> <us> cpu<n> <kind> ..."
RE_Z63LOG = re.compile(
    r"^(?P<seq>\d+)\s+(?P<us>\d+)\s+cpu(?P<cpu>\d+)\s+(?P<kind>log|syslog|mcu|error|call)\b\s*(?P<rest>.*)$"
)
RE_KV_HEX = re.compile(r"\b(?P<key>[A-Za-z_][A-Za-z0-9_]*)=(?P<val>0x[0-9a-fA-F]+|\d+)\b")

# Z502_FRAME line from qemu/mcu-0058.patch:
# Z502_FRAME dir=EX->EG bytes=256 spi=4 sio=1 family=4 route=2 kind=19 len=96 count=1 index=1 sum=ok
RE_Z502_FRAME = re.compile(
    r"\bZ502_FRAME\b"
    r"(?=.*\bdir=(?P<dir>EX->EG|EG->EX|\S+))"
    r"(?=.*\bfamily=(?P<family>\d+))"
    r"(?=.*\broute=(?P<route>\d+))"
    r"(?=.*\bkind=(?P<kind>\d+))"
    r"(?=.*\blen=(?P<len>\d+))"
    r"(?:(?=.*\bspi=(?P<spi>\d+)))?"
    r"(?:(?=.*\bsio=(?P<sio>\d+)))?"
    r"(?:(?=.*\bbytes=(?P<bytes>\d+)))?"
    r"(?:(?=.*\bcount=(?P<count>\d+)))?"
    r"(?:(?=.*\bindex=(?P<index>\d+)))?"
    r"(?:(?=.*\bsum=(?P<sum>\S+)))?"
)

# Lens & shutter traces
RE_LENS_VALID = re.compile(r"\bZ63_LENS:\s*#\d+\s+cmd\b")
RE_LENS_UNPOWERED = re.compile(
    r"(?:\bZ63_LENS:\s*request\s+on\s*\([^)]*(?:unpowered|off)[^)]*\))"
    r"|(?:\bZ502_LENS_TRACE:.*\bevent=req\b.*\bpowered=0\b)"
    r"|(?:\bZ63_LENS\b.*\bunpowered\b)",
    re.IGNORECASE,
)
RE_LENS_ANY = re.compile(r"\b(?:Z63_LENS|Z502_LENS_TRACE)\b")
RE_SHUTTER_ANY = re.compile(r"\b(?:Z502_SHUTTER|Z63_SHUTTER|Z502_SHUTTER_TRACE)\b")

# Anomalies
RE_UNMODELLED = re.compile(r"\bunmodell?ed\b", re.IGNORECASE)
RE_Z63_STOP = re.compile(r"\bZ63_STOP\b", re.IGNORECASE)
RE_I2C_0X38_NACK = re.compile(
    r"(?:\b0x38\b[^\n]*\bNACK\b)|(?:\bNACK\b[^\n]*\b0x38\b)",
    re.IGNORECASE,
)

# SD read/write traces
RE_SD_WRITE_BLOCK = re.compile(r"\bsdcard_write_block\b")
RE_SD_READ_BLOCK = re.compile(r"\bsdcard_read_block\b")
RE_SD_WRITE_CMD = re.compile(r"\bsdhci_send_command\s+CMD2[45]\b")
RE_SD_READ_CMD = re.compile(r"\bsdhci_send_command\s+CMD1[78]\b")

# Camera error / Err codes (0x34, 0x35, 0x39, 0x0, or any hex Err code)
RE_ERR_CODE = re.compile(
    r"(?:\b(?:camera[_\s-]*)?err(?:or)?(?:[_\s-]*code)?\s*(?:=|:|\s)\s*(?P<hex1>0x[0-9a-fA-F]+))"
    r"|(?:\bErr(?P<hex2>0x[0-9a-fA-F]+)\b)",
    re.IGNORECASE,
)

# Timestamps on non-z63log lines
RE_VIRTUAL_NS = re.compile(r"\bvirtual_ns=(?P<ns>\d+)\b")
RE_KV_TS = re.compile(
    r"(?:^|[\s\[])(?:ts|t|time)=(?P<val>\d+(?:\.\d+)?)(?P<unit>ns|us|ms|s)?\b",
    re.IGNORECASE,
)
RE_BRACKET_HMS = re.compile(
    r"^\s*\[(?P<h>\d{1,2}):(?P<m>\d{2}):(?P<s>\d{2}(?:\.\d+)?)\]"
)
RE_BRACKET_NUM = re.compile(
    r"^\s*\[\s*(?P<val>\d+(?:\.\d+)?)\s*(?P<unit>ns|us|ms|s)?\s*\]",
    re.IGNORECASE,
)
RE_LEADING_SEC = re.compile(r"^\s*(?P<val>\d+(?:\.\d+)?)s\s+")
RE_QEMU_PREFIX = re.compile(r"^\s*(?:qemu-system-[A-Za-z0-9_-]+:\s*)")


def _unit_scale(unit: str | None) -> float:
    if not unit:
        return 1.0
    u = unit.lower()
    if u == "ms":
        return 1e-3
    if u == "us":
        return 1e-6
    if u == "ns":
        return 1e-9
    return 1.0


def normalize_hex_code(raw: str) -> str:
    """Normalize a hex error code string (e.g., '0x0034' -> '0x34', '0x00' -> '0x0')."""
    try:
        return hex(int(raw, 16))
    except ValueError:
        return raw.lower()


def extract_timestamp(line: str, z63_match: re.Match[str] | None = None) -> float | None:
    """Extract timestamp in seconds from a log line, or None if unavailable."""
    if z63_match is not None:
        return int(z63_match.group("us")) / 1_000_000.0

    m = RE_VIRTUAL_NS.search(line)
    if m:
        return int(m.group("ns")) / 1_000_000_000.0

    m = RE_BRACKET_HMS.match(line)
    if m:
        return int(m.group("h")) * 3600 + int(m.group("m")) * 60 + float(m.group("s"))

    m = RE_BRACKET_NUM.match(line)
    if m:
        return float(m.group("val")) * _unit_scale(m.group("unit"))

    m = RE_KV_TS.search(line)
    if m:
        return float(m.group("val")) * _unit_scale(m.group("unit"))

    m = RE_LEADING_SEC.match(line)
    if m:
        return float(m.group("val"))

    return None


def _strip_leading_ts(line: str) -> str:
    """Strip leading timestamp/prefix so identical heartbeat messages share a template."""
    s = line.strip()
    s = RE_BRACKET_HMS.sub("", s).strip()
    s = RE_BRACKET_NUM.sub("", s).strip()
    s = RE_LEADING_SEC.sub("", s).strip()
    s = RE_KV_TS.sub("", s, count=1).strip()
    s = RE_QEMU_PREFIX.sub("", s).strip()
    s = RE_VIRTUAL_NS.sub("virtual_ns=<ts>", s)
    return s


@dataclass
class LogEvent:
    file_index: int
    source_file: str
    line_no: int
    ts: float | None
    stream: str
    template: str
    raw: str
    is_anomaly: bool = False
    is_error: bool = False
    anomaly_kinds: tuple[str, ...] = ()
    err_code: str | None = None
    frame: dict[str, Any] | None = None
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class TimelineEntry:
    template: str
    stream: str
    count: int
    first_ts: float | None
    last_ts: float | None
    first_line: int
    last_line: int
    source_file: str
    folded: bool
    is_anomaly: bool
    is_error: bool
    sample: str
    family: int | None = None
    err_code: str | None = None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "template": self.template,
            "stream": self.stream,
            "count": self.count,
            "first_ts": round(self.first_ts, 6) if self.first_ts is not None else None,
            "last_ts": round(self.last_ts, 6) if self.last_ts is not None else None,
            "first_line": self.first_line,
            "last_line": self.last_line,
            "source_file": self.source_file,
            "folded": self.folded,
            "is_anomaly": self.is_anomaly,
            "is_error": self.is_error,
            "sample": self.sample,
        }
        if self.family is not None:
            d["family"] = self.family
        if self.err_code is not None:
            d["err_code"] = self.err_code
        return d


def parse_line(
    raw_line: str,
    *,
    file_index: int,
    source_file: str,
    line_no: int,
) -> LogEvent | None:
    """Parse a single raw log line into a structured LogEvent."""
    line = raw_line.rstrip("\r\n")
    if not line.strip():
        return None

    z63_m = RE_Z63LOG.match(line)
    ts = extract_timestamp(line, z63_m)

    anomalies: list[str] = []
    if RE_UNMODELLED.search(line):
        anomalies.append("UNMODELLED")
    if RE_Z63_STOP.search(line):
        anomalies.append("Z63_STOP")
    if RE_I2C_0X38_NACK.search(line):
        anomalies.append("i2c_0x38_nack")

    err_code: str | None = None
    err_m = RE_ERR_CODE.search(line)
    if err_m:
        raw_hex = err_m.group("hex1") or err_m.group("hex2")
        if raw_hex:
            err_code = normalize_hex_code(raw_hex)

    is_anomaly = bool(anomalies)
    is_error = is_anomaly or (err_code is not None and err_code != "0x0")

    # 1. z63log-c103 structured lines
    if z63_m is not None:
        kind = z63_m.group("kind")
        cpu = int(z63_m.group("cpu"))
        rest = z63_m.group("rest")
        kvs = {m.group("key"): m.group("val") for m in RE_KV_HEX.finditer(rest)}

        if kind == "log":
            stream = "eg_log"
            mod = kvs.get("mod", "?")
            lvl = kvs.get("lvl", "?")
            code = kvs.get("code", "?")
            frm = kvs.get("from", "?")
            template = f"eg_log mod={mod} lvl={lvl} code={code} from={frm}"
        elif kind == "syslog":
            stream = "eg_syslog"
            prio = kvs.get("prio", "?")
            fmt_m = re.search(r'fmt="([^"]*)"', rest)
            fmt = fmt_m.group(1) if fmt_m else ""
            template = f'eg_syslog prio={prio} fmt="{fmt}"'
        elif kind == "mcu":
            stream = "mcu_log"
            code = kvs.get("code", "?")
            val = kvs.get("value", "?")
            frm = kvs.get("from", "?")
            template = f"mcu_log code={code} value={val} from={frm}"
        elif kind == "error":
            stream = "camera_error"
            if "code" in kvs:
                c_raw = kvs["code"]
                err_code = normalize_hex_code(c_raw) if c_raw.lower().startswith("0x") else hex(int(c_raw))
                is_error = is_anomaly or (err_code != "0x0")
            frm = kvs.get("from", "?")
            template = f"camera_error code={err_code or '?'} from={frm}"
        else:
            stream = "call_trace"
            pc = kvs.get("pc", "?")
            frm = kvs.get("from", "?")
            template = f"call pc={pc} from={frm}"

        return LogEvent(
            file_index=file_index,
            source_file=source_file,
            line_no=line_no,
            ts=ts,
            stream=stream,
            template=template,
            raw=line,
            is_anomaly=is_anomaly,
            is_error=is_error,
            anomaly_kinds=tuple(anomalies),
            err_code=err_code,
            meta={"cpu": cpu, "seq": int(z63_m.group("seq")), **kvs},
        )

    # 2. Z502_FRAME lines
    frame_m = RE_Z502_FRAME.search(line)
    if frame_m is not None:
        family = int(frame_m.group("family"))
        route = int(frame_m.group("route"))
        kind_i = int(frame_m.group("kind"))
        length = int(frame_m.group("len"))
        direction = frame_m.group("dir")
        spi = int(frame_m.group("spi")) if frame_m.group("spi") is not None else None
        sio = int(frame_m.group("sio")) if frame_m.group("sio") is not None else None
        checksum = frame_m.group("sum") or "unknown"
        frame_info: dict[str, Any] = {
            "dir": direction,
            "family": family,
            "route": route,
            "kind": kind_i,
            "len": length,
            "checksum": checksum,
        }
        if spi is not None:
            frame_info["spi"] = spi
        if sio is not None:
            frame_info["sio"] = sio
        if frame_m.group("bytes") is not None:
            frame_info["bytes"] = int(frame_m.group("bytes"))
        if frame_m.group("count") is not None:
            frame_info["count"] = int(frame_m.group("count"))
        if frame_m.group("index") is not None:
            frame_info["index"] = int(frame_m.group("index"))

        template = (
            f"Z502_FRAME dir={direction} family={family} route={route} "
            f"kind={kind_i} len={length} sum={checksum}"
        )
        return LogEvent(
            file_index=file_index,
            source_file=source_file,
            line_no=line_no,
            ts=ts,
            stream="z502_frame",
            template=template,
            raw=line,
            is_anomaly=is_anomaly,
            is_error=is_error,
            anomaly_kinds=tuple(anomalies),
            err_code=err_code,
            frame=frame_info,
        )

    # 3. Lens events
    if RE_LENS_ANY.search(line):
        meta: dict[str, Any] = {}
        if RE_LENS_VALID.search(line):
            meta["lens_valid_frame"] = True
        if RE_LENS_UNPOWERED.search(line):
            meta["lens_unpowered_req"] = True
        template = _strip_leading_ts(line)
        return LogEvent(
            file_index=file_index,
            source_file=source_file,
            line_no=line_no,
            ts=ts,
            stream="lens",
            template=template,
            raw=line,
            is_anomaly=is_anomaly,
            is_error=is_error,
            anomaly_kinds=tuple(anomalies),
            err_code=err_code,
            meta=meta,
        )

    # 4. Shutter events
    if RE_SHUTTER_ANY.search(line):
        template = _strip_leading_ts(line)
        return LogEvent(
            file_index=file_index,
            source_file=source_file,
            line_no=line_no,
            ts=ts,
            stream="shutter",
            template=template,
            raw=line,
            is_anomaly=is_anomaly,
            is_error=is_error,
            anomaly_kinds=tuple(anomalies),
            err_code=err_code,
        )

    # 5. SD trace events
    sd_meta: dict[str, Any] = {}
    if RE_SD_WRITE_BLOCK.search(line):
        sd_meta["sd_write"] = True
    if RE_SD_READ_BLOCK.search(line):
        sd_meta["sd_read"] = True
    if RE_SD_WRITE_CMD.search(line):
        sd_meta["sd_write_cmd"] = True
    if RE_SD_READ_CMD.search(line):
        sd_meta["sd_read_cmd"] = True
    if sd_meta:
        template = _strip_leading_ts(line)
        return LogEvent(
            file_index=file_index,
            source_file=source_file,
            line_no=line_no,
            ts=ts,
            stream="sd",
            template=template,
            raw=line,
            is_anomaly=is_anomaly,
            is_error=is_error,
            anomaly_kinds=tuple(anomalies),
            err_code=err_code,
            meta=sd_meta,
        )

    # 6. Explicit anomaly / error / comment / generic line
    stripped = _strip_leading_ts(line)
    if line.lstrip().startswith("#"):
        stream = "meta"
    elif is_anomaly:
        stream = "anomaly"
    elif err_code is not None:
        stream = "camera_error"
    else:
        stream = "other"

    return LogEvent(
        file_index=file_index,
        source_file=source_file,
        line_no=line_no,
        ts=ts,
        stream=stream,
        template=stripped,
        raw=line,
        is_anomaly=is_anomaly,
        is_error=is_error,
        anomaly_kinds=tuple(anomalies),
        err_code=err_code,
    )


def load_events(input_paths: Sequence[Path]) -> tuple[list[LogEvent], int]:
    """Read one or more log files with UTF-8 replacement and return merged sorted events."""
    events: list[LogEvent] = []
    total_lines = 0

    for file_index, path in enumerate(input_paths):
        source_name = path.name
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            for line_no, raw_line in enumerate(fh, start=1):
                total_lines += 1
                ev = parse_line(
                    raw_line,
                    file_index=file_index,
                    source_file=source_name,
                    line_no=line_no,
                )
                if ev is not None:
                    events.append(ev)

    # Deterministic merge-sort: timestamped events chronologically, then untimestamped in file/line order.
    events.sort(
        key=lambda e: (
            0 if e.ts is not None else 1,
            e.ts if e.ts is not None else 0.0,
            e.file_index,
            e.line_no,
        )
    )
    return events, total_lines


def filter_events(
    events: Iterable[LogEvent],
    *,
    t_start: float | None = None,
    t_end: float | None = None,
    errors_only: bool = False,
    families: Sequence[int] | None = None,
    grep_regex: re.Pattern[str] | None = None,
) -> list[LogEvent]:
    """Filter parsed events by time window, error status, Z502_FRAME family, and regex."""
    family_set = set(families) if families else None
    has_window = t_start is not None or t_end is not None
    result: list[LogEvent] = []

    for ev in events:
        if has_window:
            if ev.ts is None:
                continue
            if t_start is not None and ev.ts < t_start:
                continue
            if t_end is not None and ev.ts > t_end:
                continue
        if errors_only and not ev.is_error:
            continue
        if family_set is not None:
            if ev.frame is None or ev.frame.get("family") not in family_set:
                continue
        if grep_regex is not None:
            if not (grep_regex.search(ev.raw) or grep_regex.search(ev.template)):
                continue
        result.append(ev)

    return result


def build_timeline(events: Sequence[LogEvent], *, fold_heartbeats: bool = True) -> list[TimelineEntry]:
    """Build timeline entries, optionally collapsing consecutive identical templates."""
    timeline: list[TimelineEntry] = []

    for ev in events:
        family = ev.frame.get("family") if ev.frame else None
        if (
            fold_heartbeats
            and timeline
            and not ev.is_anomaly
            and not timeline[-1].is_anomaly
            and timeline[-1].template == ev.template
            and timeline[-1].stream == ev.stream
        ):
            prev = timeline[-1]
            prev.count += 1
            prev.folded = True
            if ev.ts is not None:
                if prev.first_ts is None or ev.ts < prev.first_ts:
                    prev.first_ts = ev.ts
                if prev.last_ts is None or ev.ts > prev.last_ts:
                    prev.last_ts = ev.ts
            prev.last_line = ev.line_no
        else:
            timeline.append(
                TimelineEntry(
                    template=ev.template,
                    stream=ev.stream,
                    count=1,
                    first_ts=ev.ts,
                    last_ts=ev.ts,
                    first_line=ev.line_no,
                    last_line=ev.line_no,
                    source_file=ev.source_file,
                    folded=False,
                    is_anomaly=ev.is_anomaly,
                    is_error=ev.is_error,
                    sample=ev.raw[:240],
                    family=family,
                    err_code=ev.err_code,
                )
            )

    return timeline


def compute_summary(
    all_events: Sequence[LogEvent],
    filtered_events: Sequence[LogEvent],
    timeline: Sequence[TimelineEntry],
    total_lines: int,
) -> dict[str, Any]:
    """Compute milestone, anomaly, SD, lens, frame family histogram, and error code metrics."""
    unmodelled = 0
    z63_stop = 0
    i2c_nack = 0
    lens_valid = 0
    lens_unpowered = 0
    sd_writes = 0
    sd_reads = 0
    sd_write_cmds = 0
    family_counts: Counter[int] = Counter()
    err_counts: Counter[str] = Counter()
    stream_counts: Counter[str] = Counter()
    timestamps: list[float] = []

    for ev in filtered_events:
        stream_counts[ev.stream] += 1
        if ev.ts is not None:
            timestamps.append(ev.ts)
        if "UNMODELLED" in ev.anomaly_kinds:
            unmodelled += 1
        if "Z63_STOP" in ev.anomaly_kinds:
            z63_stop += 1
        if "i2c_0x38_nack" in ev.anomaly_kinds:
            i2c_nack += 1
        if ev.meta.get("lens_valid_frame"):
            lens_valid += 1
        if ev.meta.get("lens_unpowered_req"):
            lens_unpowered += 1
        if ev.meta.get("sd_write"):
            sd_writes += 1
        if ev.meta.get("sd_read"):
            sd_reads += 1
        if ev.meta.get("sd_write_cmd"):
            sd_write_cmds += 1
        if ev.frame is not None and "family" in ev.frame:
            family_counts[int(ev.frame["family"])] += 1
        if ev.err_code is not None:
            err_counts[ev.err_code] += 1

    first_ts = min(timestamps) if timestamps else None
    last_ts = max(timestamps) if timestamps else None
    duration_s = round(last_ts - first_ts, 6) if (first_ts is not None and last_ts is not None) else None

    return {
        "total_lines": total_lines,
        "parsed_events": len(all_events),
        "filtered_events": len(filtered_events),
        "timeline_entries": len(timeline),
        "UNMODELLED": unmodelled,
        "Z63_STOP": z63_stop,
        "i2c_0x38_nack": i2c_nack,
        "anomaly_count": unmodelled + z63_stop + i2c_nack,
        "lens_valid_frames": lens_valid,
        "lens_unpowered_req": lens_unpowered,
        "sd_writes": sd_writes,
        "sd_reads": sd_reads,
        "sd_write_cmds": sd_write_cmds,
        "frame_family_histogram": {
            str(k): family_counts[k] for k in sorted(family_counts)
        },
        "err_codes": {k: err_counts[k] for k in sorted(err_counts)},
        "stream_counts": {k: stream_counts[k] for k in sorted(stream_counts)},
        "time_range": {
            "first_ts": round(first_ts, 6) if first_ts is not None else None,
            "last_ts": round(last_ts, 6) if last_ts is not None else None,
            "duration_s": duration_s,
        },
    }


def _fmt_ts(ts: float | None) -> str:
    return f"{ts:.6f}s" if ts is not None else "-"


def format_stdout(report: dict[str, Any], max_events: int = 100) -> str:
    """Render a concise human-readable summary and timeline for stdout."""
    s = report["summary"]
    lines: list[str] = [
        "=== z63log / QEMU Trace Summary ===",
        f"Inputs: {', '.join(report['inputs'])}",
        (
            f"Lines: {s['total_lines']} | Parsed: {s['parsed_events']} | "
            f"Filtered: {s['filtered_events']} | Timeline entries: {s['timeline_entries']}"
        ),
        (
            f"Anomalies: UNMODELLED={s['UNMODELLED']}, Z63_STOP={s['Z63_STOP']}, "
            f"i2c_0x38_nack={s['i2c_0x38_nack']}"
        ),
        (
            f"Lens: valid_frames={s['lens_valid_frames']}, unpowered_req={s['lens_unpowered_req']} | "
            f"SD: writes={s['sd_writes']}, reads={s['sd_reads']}, cmd24/25={s['sd_write_cmds']}"
        ),
        f"Frame family histogram: {s['frame_family_histogram'] or '{}'}",
        f"Err codes: {s['err_codes'] or '{}'}",
        f"Time range: {_fmt_ts(s['time_range']['first_ts'])} .. {_fmt_ts(s['time_range']['last_ts'])}",
        "",
        "=== Timeline ===",
    ]

    timeline = report["timeline"]
    shown = timeline if max_events <= 0 else timeline[:max_events]
    for entry in shown:
        ts_str = _fmt_ts(entry["first_ts"])
        if entry["folded"] and entry["last_ts"] is not None and entry["last_ts"] != entry["first_ts"]:
            ts_str = f"{_fmt_ts(entry['first_ts'])}..{_fmt_ts(entry['last_ts'])}"
        count_tag = f" [x{entry['count']}]" if entry["count"] > 1 else ""
        flag = " [!]" if entry["is_anomaly"] else (" [ERR]" if entry["is_error"] else "")
        lines.append(f"[{ts_str}] ({entry['stream']}){flag}{count_tag} {entry['template']}")

    if max_events > 0 and len(timeline) > max_events:
        lines.append(f"... ({len(timeline) - max_events} more timeline entries omitted; use --json-out or --md-out)")

    return "\n".join(lines) + "\n"


def _md_escape(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ").replace("\r", "")


def format_markdown(report: dict[str, Any]) -> str:
    """Render a structured Markdown report with summary metrics and timeline table."""
    s = report["summary"]
    out: list[str] = [
        "# z63log & QEMU Trace Timeline Report",
        "",
        f"- **Inputs**: {', '.join(f'`{p}`' for p in report['inputs'])}",
        f"- **Time Range**: `{_fmt_ts(s['time_range']['first_ts'])}` .. `{_fmt_ts(s['time_range']['last_ts'])}`",
        f"- **Fold Heartbeats**: `{report['filters']['fold_heartbeats']}`",
        "",
        "## Milestone & Anomaly Summary",
        "",
        "| Metric | Value |",
        "| --- | ---: |",
        f"| Total lines | {s['total_lines']} |",
        f"| Parsed events | {s['parsed_events']} |",
        f"| Filtered events | {s['filtered_events']} |",
        f"| Timeline entries | {s['timeline_entries']} |",
        f"| UNMODELLED | {s['UNMODELLED']} |",
        f"| Z63_STOP | {s['Z63_STOP']} |",
        f"| i2c_0x38_nack | {s['i2c_0x38_nack']} |",
        f"| lens_valid_frames | {s['lens_valid_frames']} |",
        f"| lens_unpowered_req | {s['lens_unpowered_req']} |",
        f"| sd_writes | {s['sd_writes']} |",
        f"| sd_reads | {s['sd_reads']} |",
        "",
    ]

    if s["frame_family_histogram"]:
        out.extend([
            "## Frame Family Histogram",
            "",
            "| Family | Count |",
            "| --- | ---: |",
        ])
        for fam, cnt in s["frame_family_histogram"].items():
            out.append(f"| {fam} | {cnt} |")
        out.append("")

    if s["err_codes"]:
        out.extend([
            "## Detected Err Codes",
            "",
            "| Err Code | Count |",
            "| --- | ---: |",
        ])
        for code, cnt in s["err_codes"].items():
            out.append(f"| `{code}` | {cnt} |")
        out.append("")

    out.extend([
        "## Timeline",
        "",
        "| First TS | Last TS | Stream | Count | Source | Template |",
        "| --- | --- | --- | ---: | --- | --- |",
    ])
    for entry in report["timeline"]:
        out.append(
            f"| {_fmt_ts(entry['first_ts'])} | {_fmt_ts(entry['last_ts'])} | "
            f"`{_md_escape(entry['stream'])}` | {entry['count']} | "
            f"`{_md_escape(entry['source_file'])}` | `{_md_escape(entry['template'])}` |"
        )
    out.append("")
    return "\n".join(out)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Parse mixed z63log-c103 and QEMU stderr logs into a distilled timeline."
    )
    parser.add_argument(
        "--input",
        dest="inputs",
        action="append",
        default=[],
        help="Input log file path (repeatable for multi-file merge).",
    )
    parser.add_argument(
        "positional_inputs",
        nargs="*",
        help="Optional positional input log file paths.",
    )
    parser.add_argument(
        "--fold-heartbeats",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Collapse consecutive identical/template heartbeat lines (default: on).",
    )
    parser.add_argument(
        "--t-start",
        type=float,
        default=None,
        help="Include only events with timestamp >= T_START (seconds).",
    )
    parser.add_argument(
        "--t-end",
        type=float,
        default=None,
        help="Include only events with timestamp <= T_END (seconds).",
    )
    parser.add_argument(
        "--errors-only",
        action="store_true",
        help="Keep only anomalies (UNMODELLED, Z63_STOP, 0x38 NACK) and non-zero Err codes.",
    )
    parser.add_argument(
        "--family",
        type=int,
        action="append",
        default=None,
        help="Filter to Z502_FRAME events matching this family integer (repeatable).",
    )
    parser.add_argument(
        "--grep",
        type=str,
        default=None,
        help="Filter events matching this regular expression.",
    )
    parser.add_argument(
        "--fail-on-anomaly",
        action="store_true",
        help="Exit 1 if UNMODELLED > 0, Z63_STOP > 0, or i2c_0x38_nack > 0.",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        default=None,
        help="Optional output path for structured JSON report.",
    )
    parser.add_argument(
        "--md-out",
        type=Path,
        default=None,
        help="Optional output path for Markdown timeline report.",
    )
    parser.add_argument(
        "--max-stdout-events",
        type=int,
        default=100,
        help="Maximum timeline entries printed to stdout (0 for unlimited; default: 100).",
    )
    return parser


def analyze_logs(
    input_paths: Sequence[Path],
    *,
    fold_heartbeats: bool = True,
    t_start: float | None = None,
    t_end: float | None = None,
    errors_only: bool = False,
    families: Sequence[int] | None = None,
    grep_pattern: str | None = None,
) -> dict[str, Any]:
    """Programmatic entry point returning the complete report dictionary."""
    grep_regex = re.compile(grep_pattern) if grep_pattern is not None else None
    all_events, total_lines = load_events(input_paths)
    filtered = filter_events(
        all_events,
        t_start=t_start,
        t_end=t_end,
        errors_only=errors_only,
        families=families,
        grep_regex=grep_regex,
    )
    timeline = build_timeline(filtered, fold_heartbeats=fold_heartbeats)
    summary = compute_summary(all_events, filtered, timeline, total_lines)

    return {
        "schema_version": SCHEMA_VERSION,
        "inputs": [str(p) for p in input_paths],
        "filters": {
            "fold_heartbeats": fold_heartbeats,
            "t_start": t_start,
            "t_end": t_end,
            "errors_only": errors_only,
            "family": list(families) if families else None,
            "grep": grep_pattern,
        },
        "summary": summary,
        "timeline": [entry.to_dict() for entry in timeline],
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    raw_inputs = list(args.inputs) + list(args.positional_inputs)
    if not raw_inputs:
        print("Error: at least one input log file is required (--input <path>).", file=sys.stderr)
        return 2

    input_paths = [Path(p) for p in raw_inputs]
    for path in input_paths:
        if not path.is_file():
            print(f"Error: input file not found: {path}", file=sys.stderr)
            return 2

    if args.grep is not None:
        try:
            re.compile(args.grep)
        except re.error as exc:
            print(f"Error: invalid --grep regex {args.grep!r}: {exc}", file=sys.stderr)
            return 2

    report = analyze_logs(
        input_paths,
        fold_heartbeats=args.fold_heartbeats,
        t_start=args.t_start,
        t_end=args.t_end,
        errors_only=args.errors_only,
        families=args.family,
        grep_pattern=args.grep,
    )

    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    if args.md_out is not None:
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text(format_markdown(report), encoding="utf-8")

    sys.stdout.write(format_stdout(report, max_events=args.max_stdout_events))

    if args.fail_on_anomaly and report["summary"]["anomaly_count"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
