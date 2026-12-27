#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Virtual-clock pre-capture timing and buffer-lifetime auditor (M4-5y v2).

Pure Python standard-library engineering tool that audits single-clock
(QEMU ``virtual_ns``) pre-capture traces against the M4-5y v2 invariants:

1. Full-trigger route validation and cutoff bracketing
   (``pre_cutoff_ns = min(request_ns)``, ``post_cutoff_ns = max(consumer_ns)``).
2. Strict temporal bracketing for ``history`` vs ``current`` frames, rejecting
   any DMA completion inside ``[pre_cutoff_ns, post_cutoff_ns]`` as
   ``ambiguous_trigger_interval``.
3. Strict FIFO enqueue ordering: ``history`` frames enqueued in strictly
   increasing ``dma_complete_ns`` order and before all ``current`` frames.
4. Non-overlapping ``buffer_id`` lifetime from ``dma_complete_ns`` until
   ``min(writer_complete_ns, evicted_ns)`` (or ``+inf`` if neither is set).
5. Distinct ``sha256`` content digests across all saved frames.
6. Optional scenario count gate (``1+1``, ``3+1``, ``15+3``, ``cancel``,
   ``early-full``, ``wrap``).
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import math
from pathlib import Path
import sys
from typing import Any, Mapping, Sequence


SCHEMA_VERSION = "m4-5y-v2"
VALID_TRIGGER_ROUTES = frozenset({"gpio", "mcu_frame"})
VALID_FRAME_ROLES = frozenset({"history", "current"})


@dataclass(frozen=True)
class ScenarioCountSpec:
    name: str
    exact_history: int | None = None
    exact_current: int | None = None
    min_history: int = 0
    min_current: int = 0
    min_total: int = 0
    allow_empty_triggers: bool = False
    description: str = ""


SCENARIO_SPECS: dict[str, ScenarioCountSpec] = {
    "1+1": ScenarioCountSpec(
        name="1+1",
        exact_history=1,
        exact_current=1,
        min_history=1,
        min_current=1,
        min_total=2,
        description="1 history + 1 current saved frame",
    ),
    "3+1": ScenarioCountSpec(
        name="3+1",
        exact_history=3,
        exact_current=1,
        min_history=3,
        min_current=1,
        min_total=4,
        description="3 history + 1 current saved frame",
    ),
    "15+3": ScenarioCountSpec(
        name="15+3",
        exact_history=15,
        exact_current=3,
        min_history=15,
        min_current=3,
        min_total=18,
        description="15 history + 3 current saved frames",
    ),
    "cancel": ScenarioCountSpec(
        name="cancel",
        exact_history=0,
        exact_current=0,
        min_history=0,
        min_current=0,
        min_total=0,
        allow_empty_triggers=True,
        description="half-press cancel without full-press: 0 saved frames",
    ),
    "early-full": ScenarioCountSpec(
        name="early-full",
        exact_history=None,
        exact_current=None,
        min_history=0,
        min_current=1,
        min_total=1,
        description="early full-press before ring fills: >=0 history, >=1 current",
    ),
    "wrap": ScenarioCountSpec(
        name="wrap",
        exact_history=None,
        exact_current=None,
        min_history=1,
        min_current=1,
        min_total=2,
        description="ring wraparound: >=1 history, >=1 current (>=2 saved frames)",
    ),
}


@dataclass(frozen=True)
class _ParsedTrigger:
    index: int
    route: str
    request_ns: int
    consumer_ns: int


@dataclass(frozen=True)
class _ParsedFrame:
    index: int
    frame_id: str
    role: str
    buffer_id: str
    dma_complete_ns: int
    enqueue_ns: int
    writer_complete_ns: int | None
    evicted_ns: int | None
    sha256: str

    @property
    def is_evicted_only(self) -> bool:
        return self.evicted_ns is not None and self.writer_complete_ns is None

    @property
    def is_saved(self) -> bool:
        return not self.is_evicted_only

    @property
    def release_ns(self) -> int | float:
        candidates = [
            value
            for value in (self.writer_complete_ns, self.evicted_ns)
            if value is not None
        ]
        if not candidates:
            return math.inf
        return min(candidates)


def _is_non_negative_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _add_violation(
    violations: list[dict[str, Any]],
    *,
    check: str,
    code: str,
    message: str,
    frame_ids: Sequence[str] = (),
    details: Mapping[str, Any] | None = None,
) -> None:
    entry: dict[str, Any] = {
        "check": check,
        "code": code,
        "message": message,
        "frame_ids": list(frame_ids),
    }
    if details:
        entry["details"] = dict(details)
    violations.append(entry)


def _parse_triggers(
    trace: Mapping[str, Any],
    *,
    allow_empty: bool,
    violations: list[dict[str, Any]],
) -> list[_ParsedTrigger]:
    raw_triggers = trace.get("full_triggers")
    if not isinstance(raw_triggers, list):
        _add_violation(
            violations,
            check="triggers",
            code="invalid_triggers_type",
            message="Trace field 'full_triggers' must be a list.",
        )
        return []

    if not raw_triggers:
        if not allow_empty:
            _add_violation(
                violations,
                check="triggers",
                code="empty_full_triggers",
                message="Trace contains no full_triggers; cannot establish pre/post cutoffs.",
            )
        return []

    parsed: list[_ParsedTrigger] = []
    for idx, item in enumerate(raw_triggers):
        if not isinstance(item, Mapping):
            _add_violation(
                violations,
                check="triggers",
                code="invalid_trigger_entry",
                message=f"full_triggers[{idx}] must be a JSON object.",
                details={"index": idx},
            )
            continue

        route = item.get("route")
        request_ns = item.get("request_ns")
        consumer_ns = item.get("consumer_ns")
        ok = True

        if not isinstance(route, str) or route not in VALID_TRIGGER_ROUTES:
            _add_violation(
                violations,
                check="triggers",
                code="invalid_trigger_route",
                message=(
                    f"full_triggers[{idx}].route={route!r} must be one of "
                    f"{sorted(VALID_TRIGGER_ROUTES)}."
                ),
                details={"index": idx, "route": route},
            )
            ok = False

        if not _is_non_negative_int(request_ns):
            _add_violation(
                violations,
                check="triggers",
                code="invalid_trigger_timestamp",
                message=f"full_triggers[{idx}].request_ns must be a non-negative integer.",
                details={"index": idx, "field": "request_ns", "value": request_ns},
            )
            ok = False

        if not _is_non_negative_int(consumer_ns):
            _add_violation(
                violations,
                check="triggers",
                code="invalid_trigger_timestamp",
                message=f"full_triggers[{idx}].consumer_ns must be a non-negative integer.",
                details={"index": idx, "field": "consumer_ns", "value": consumer_ns},
            )
            ok = False

        if ok and consumer_ns < request_ns:
            _add_violation(
                violations,
                check="triggers",
                code="inverted_trigger_window",
                message=(
                    f"full_triggers[{idx}] ({route}) has consumer_ns ({consumer_ns}) "
                    f"< request_ns ({request_ns})."
                ),
                details={
                    "index": idx,
                    "route": route,
                    "request_ns": request_ns,
                    "consumer_ns": consumer_ns,
                },
            )
            ok = False

        if ok:
            parsed.append(
                _ParsedTrigger(
                    index=idx,
                    route=route,
                    request_ns=request_ns,
                    consumer_ns=consumer_ns,
                )
            )

    return parsed


def _parse_frames(
    trace: Mapping[str, Any],
    *,
    violations: list[dict[str, Any]],
) -> list[_ParsedFrame]:
    raw_frames = trace.get("frames")
    if not isinstance(raw_frames, list):
        _add_violation(
            violations,
            check="frame_schema",
            code="invalid_frames_type",
            message="Trace field 'frames' must be a list.",
        )
        return []

    parsed: list[_ParsedFrame] = []
    seen_frame_ids: set[str] = set()

    for idx, item in enumerate(raw_frames):
        if not isinstance(item, Mapping):
            _add_violation(
                violations,
                check="frame_schema",
                code="invalid_frame_entry",
                message=f"frames[{idx}] must be a JSON object.",
                details={"index": idx},
            )
            continue

        frame_id = item.get("frame_id")
        role = item.get("role")
        buffer_id = item.get("buffer_id")
        dma_complete_ns = item.get("dma_complete_ns")
        enqueue_ns = item.get("enqueue_ns")
        writer_complete_ns = item.get("writer_complete_ns")
        evicted_ns = item.get("evicted_ns")
        sha256 = item.get("sha256")

        label = frame_id if isinstance(frame_id, str) and frame_id else f"frames[{idx}]"
        ok = True

        if not isinstance(frame_id, str) or not frame_id.strip():
            _add_violation(
                violations,
                check="frame_schema",
                code="invalid_frame_id",
                message=f"frames[{idx}].frame_id must be a non-empty string.",
                details={"index": idx},
            )
            ok = False
        elif frame_id in seen_frame_ids:
            _add_violation(
                violations,
                check="frame_schema",
                code="duplicate_frame_id",
                message=f"Duplicate frame_id {frame_id!r} in trace.",
                frame_ids=[frame_id],
            )
            ok = False
        else:
            seen_frame_ids.add(frame_id)

        if not isinstance(role, str) or role not in VALID_FRAME_ROLES:
            _add_violation(
                violations,
                check="frame_schema",
                code="invalid_frame_role",
                message=f"Frame {label} has invalid role {role!r}; expected 'history' or 'current'.",
                frame_ids=[label],
            )
            ok = False

        if not isinstance(buffer_id, str) or not buffer_id.strip():
            _add_violation(
                violations,
                check="frame_schema",
                code="invalid_buffer_id",
                message=f"Frame {label} must have a non-empty string buffer_id.",
                frame_ids=[label],
            )
            ok = False

        if not _is_non_negative_int(dma_complete_ns):
            _add_violation(
                violations,
                check="frame_schema",
                code="invalid_frame_timestamp",
                message=f"Frame {label} dma_complete_ns must be a non-negative integer.",
                frame_ids=[label],
                details={"field": "dma_complete_ns", "value": dma_complete_ns},
            )
            ok = False

        if not _is_non_negative_int(enqueue_ns):
            _add_violation(
                violations,
                check="frame_schema",
                code="invalid_frame_timestamp",
                message=f"Frame {label} enqueue_ns must be a non-negative integer.",
                frame_ids=[label],
                details={"field": "enqueue_ns", "value": enqueue_ns},
            )
            ok = False

        if writer_complete_ns is not None and not _is_non_negative_int(writer_complete_ns):
            _add_violation(
                violations,
                check="frame_schema",
                code="invalid_frame_timestamp",
                message=f"Frame {label} writer_complete_ns must be a non-negative integer or null.",
                frame_ids=[label],
                details={"field": "writer_complete_ns", "value": writer_complete_ns},
            )
            ok = False

        if evicted_ns is not None and not _is_non_negative_int(evicted_ns):
            _add_violation(
                violations,
                check="frame_schema",
                code="invalid_frame_timestamp",
                message=f"Frame {label} evicted_ns must be a non-negative integer or null.",
                frame_ids=[label],
                details={"field": "evicted_ns", "value": evicted_ns},
            )
            ok = False

        if not isinstance(sha256, str) or not sha256.strip():
            _add_violation(
                violations,
                check="frame_schema",
                code="invalid_sha256",
                message=f"Frame {label} must provide a non-empty sha256 string.",
                frame_ids=[label],
            )
            ok = False

        if not ok:
            continue

        if enqueue_ns < dma_complete_ns:
            _add_violation(
                violations,
                check="frame_schema",
                code="enqueue_before_dma",
                message=(
                    f"Frame {frame_id} has enqueue_ns ({enqueue_ns}) "
                    f"< dma_complete_ns ({dma_complete_ns})."
                ),
                frame_ids=[frame_id],
                details={"dma_complete_ns": dma_complete_ns, "enqueue_ns": enqueue_ns},
            )

        if writer_complete_ns is not None and writer_complete_ns < dma_complete_ns:
            _add_violation(
                violations,
                check="buffer_lifetime",
                code="release_before_dma",
                message=(
                    f"Frame {frame_id} has writer_complete_ns ({writer_complete_ns}) "
                    f"< dma_complete_ns ({dma_complete_ns})."
                ),
                frame_ids=[frame_id],
                details={
                    "dma_complete_ns": dma_complete_ns,
                    "writer_complete_ns": writer_complete_ns,
                },
            )

        if evicted_ns is not None and evicted_ns < dma_complete_ns:
            _add_violation(
                violations,
                check="buffer_lifetime",
                code="release_before_dma",
                message=(
                    f"Frame {frame_id} has evicted_ns ({evicted_ns}) "
                    f"< dma_complete_ns ({dma_complete_ns})."
                ),
                frame_ids=[frame_id],
                details={"dma_complete_ns": dma_complete_ns, "evicted_ns": evicted_ns},
            )

        parsed.append(
            _ParsedFrame(
                index=idx,
                frame_id=frame_id,
                role=role,
                buffer_id=buffer_id,
                dma_complete_ns=dma_complete_ns,
                enqueue_ns=enqueue_ns,
                writer_complete_ns=writer_complete_ns,
                evicted_ns=evicted_ns,
                sha256=sha256.strip().lower(),
            )
        )

    return parsed


def _check_temporal_bracketing(
    frames: Sequence[_ParsedFrame],
    pre_cutoff_ns: int,
    post_cutoff_ns: int,
    violations: list[dict[str, Any]],
) -> None:
    for frame in frames:
        if pre_cutoff_ns <= frame.dma_complete_ns <= post_cutoff_ns:
            _add_violation(
                violations,
                check="temporal_bracketing",
                code="ambiguous_trigger_interval",
                message=(
                    f"Frame {frame.frame_id} ({frame.role}) dma_complete_ns="
                    f"{frame.dma_complete_ns} falls inside ambiguous trigger interval "
                    f"[{pre_cutoff_ns}, {post_cutoff_ns}]."
                ),
                frame_ids=[frame.frame_id],
                details={
                    "role": frame.role,
                    "dma_complete_ns": frame.dma_complete_ns,
                    "pre_cutoff_ns": pre_cutoff_ns,
                    "post_cutoff_ns": post_cutoff_ns,
                },
            )
            continue

        if frame.role == "history":
            if frame.dma_complete_ns >= pre_cutoff_ns:
                _add_violation(
                    violations,
                    check="temporal_bracketing",
                    code="late_history_dma",
                    message=(
                        f"History frame {frame.frame_id} dma_complete_ns="
                        f"{frame.dma_complete_ns} must be < pre_cutoff_ns ({pre_cutoff_ns})."
                    ),
                    frame_ids=[frame.frame_id],
                    details={
                        "dma_complete_ns": frame.dma_complete_ns,
                        "pre_cutoff_ns": pre_cutoff_ns,
                    },
                )
            if frame.enqueue_ns >= pre_cutoff_ns:
                _add_violation(
                    violations,
                    check="temporal_bracketing",
                    code="late_history_enqueue",
                    message=(
                        f"History frame {frame.frame_id} enqueue_ns="
                        f"{frame.enqueue_ns} must be < pre_cutoff_ns ({pre_cutoff_ns})."
                    ),
                    frame_ids=[frame.frame_id],
                    details={
                        "enqueue_ns": frame.enqueue_ns,
                        "pre_cutoff_ns": pre_cutoff_ns,
                    },
                )
        elif frame.role == "current":
            if frame.dma_complete_ns <= post_cutoff_ns:
                _add_violation(
                    violations,
                    check="temporal_bracketing",
                    code="early_current_dma",
                    message=(
                        f"Current frame {frame.frame_id} dma_complete_ns="
                        f"{frame.dma_complete_ns} must be > post_cutoff_ns ({post_cutoff_ns})."
                    ),
                    frame_ids=[frame.frame_id],
                    details={
                        "dma_complete_ns": frame.dma_complete_ns,
                        "post_cutoff_ns": post_cutoff_ns,
                    },
                )


def _check_fifo_ordering(
    frames: Sequence[_ParsedFrame],
    violations: list[dict[str, Any]],
) -> None:
    history_frames = [frame for frame in frames if frame.role == "history"]
    current_frames = [frame for frame in frames if frame.role == "current"]

    # History frames ordered by enqueue time must have strictly increasing dma_complete_ns.
    history_by_enqueue = sorted(history_frames, key=lambda f: (f.enqueue_ns, f.index))
    for prev, curr in zip(history_by_enqueue, history_by_enqueue[1:]):
        if curr.dma_complete_ns <= prev.dma_complete_ns:
            _add_violation(
                violations,
                check="fifo_ordering",
                code="history_fifo_order",
                message=(
                    f"History frames enqueued out of DMA order: {prev.frame_id} "
                    f"(dma={prev.dma_complete_ns}, enqueue={prev.enqueue_ns}) before "
                    f"{curr.frame_id} (dma={curr.dma_complete_ns}, enqueue={curr.enqueue_ns})."
                ),
                frame_ids=[prev.frame_id, curr.frame_id],
                details={
                    "prev_dma_complete_ns": prev.dma_complete_ns,
                    "prev_enqueue_ns": prev.enqueue_ns,
                    "curr_dma_complete_ns": curr.dma_complete_ns,
                    "curr_enqueue_ns": curr.enqueue_ns,
                },
            )

    if history_frames and current_frames:
        last_history = max(history_frames, key=lambda f: (f.enqueue_ns, f.index))
        first_current = min(current_frames, key=lambda f: (f.enqueue_ns, f.index))
        if last_history.enqueue_ns >= first_current.enqueue_ns:
            _add_violation(
                violations,
                check="fifo_ordering",
                code="history_enqueued_after_current",
                message=(
                    f"History frame {last_history.frame_id} (enqueue_ns={last_history.enqueue_ns}) "
                    f"was not enqueued before current frame {first_current.frame_id} "
                    f"(enqueue_ns={first_current.enqueue_ns})."
                ),
                frame_ids=[last_history.frame_id, first_current.frame_id],
                details={
                    "history_enqueue_ns": last_history.enqueue_ns,
                    "current_enqueue_ns": first_current.enqueue_ns,
                },
            )


def _check_buffer_lifetimes(
    frames: Sequence[_ParsedFrame],
    violations: list[dict[str, Any]],
) -> None:
    by_buffer: dict[str, list[_ParsedFrame]] = {}
    for frame in frames:
        by_buffer.setdefault(frame.buffer_id, []).append(frame)

    for buffer_id, group in sorted(by_buffer.items()):
        if len(group) < 2:
            continue
        ordered = sorted(group, key=lambda f: (f.dma_complete_ns, f.release_ns, f.index))
        active_holder = ordered[0]
        active_release = active_holder.release_ns

        for curr in ordered[1:]:
            if curr.dma_complete_ns < active_release or curr.dma_complete_ns == active_holder.dma_complete_ns:
                release_repr: int | str = "inf" if math.isinf(active_release) else int(active_release)
                _add_violation(
                    violations,
                    check="buffer_lifetime",
                    code="overlapping_buffer_reuse",
                    message=(
                        f"Buffer {buffer_id!r} reused by {curr.frame_id} at "
                        f"dma_complete_ns={curr.dma_complete_ns} while still reserved by "
                        f"{active_holder.frame_id} [{active_holder.dma_complete_ns}, {release_repr})."
                    ),
                    frame_ids=[active_holder.frame_id, curr.frame_id],
                    details={
                        "buffer_id": buffer_id,
                        "holder_frame_id": active_holder.frame_id,
                        "holder_start_ns": active_holder.dma_complete_ns,
                        "holder_release_ns": release_repr,
                        "reuser_frame_id": curr.frame_id,
                        "reuser_start_ns": curr.dma_complete_ns,
                    },
                )
            if curr.release_ns > active_release:
                active_holder = curr
                active_release = curr.release_ns


def _check_distinct_sha256(
    frames: Sequence[_ParsedFrame],
    violations: list[dict[str, Any]],
) -> int:
    digest_to_frames: dict[str, list[str]] = {}
    for frame in frames:
        if not frame.is_saved:
            continue
        digest_to_frames.setdefault(frame.sha256, []).append(frame.frame_id)

    for digest, frame_ids in sorted(digest_to_frames.items()):
        if len(frame_ids) > 1:
            _add_violation(
                violations,
                check="distinct_sha256",
                code="duplicate_sha256",
                message=(
                    f"Duplicate sha256 {digest!r} shared across saved frames: "
                    f"{', '.join(frame_ids)}."
                ),
                frame_ids=frame_ids,
                details={"sha256": digest, "count": len(frame_ids)},
            )

    return len(digest_to_frames)


def _check_scenario_count_gate(
    scenario: str,
    saved_history_count: int,
    saved_current_count: int,
    violations: list[dict[str, Any]],
) -> None:
    spec = SCENARIO_SPECS[scenario]
    saved_total = saved_history_count + saved_current_count
    problems: list[str] = []

    if spec.exact_history is not None and saved_history_count != spec.exact_history:
        problems.append(f"expected history={spec.exact_history}, got {saved_history_count}")
    elif saved_history_count < spec.min_history:
        problems.append(f"expected history>={spec.min_history}, got {saved_history_count}")

    if spec.exact_current is not None and saved_current_count != spec.exact_current:
        problems.append(f"expected current={spec.exact_current}, got {saved_current_count}")
    elif saved_current_count < spec.min_current:
        problems.append(f"expected current>={spec.min_current}, got {saved_current_count}")

    if saved_total < spec.min_total:
        problems.append(f"expected total>={spec.min_total}, got {saved_total}")

    if problems:
        _add_violation(
            violations,
            check="scenario_count_gate",
            code="scenario_count_mismatch",
            message=f"Scenario {scenario!r} count gate failed: {'; '.join(problems)}.",
            details={
                "scenario": scenario,
                "saved_history_frames": saved_history_count,
                "saved_current_frames": saved_current_count,
                "saved_total_frames": saved_total,
            },
        )


def audit_trace(
    trace: Mapping[str, Any],
    *,
    scenario: str | None = None,
) -> dict[str, Any]:
    """Audit a single-clock virtual-ns pre-capture trace against M4-5y v2 invariants."""
    if scenario is not None and scenario not in SCENARIO_SPECS:
        raise ValueError(
            f"Unsupported scenario {scenario!r}; expected one of {sorted(SCENARIO_SPECS)}."
        )

    violations: list[dict[str, Any]] = []
    if not isinstance(trace, Mapping):
        _add_violation(
            violations,
            check="frame_schema",
            code="invalid_trace_root",
            message="Trace root must be a JSON object.",
        )
        trace = {}

    allow_empty_triggers = bool(
        scenario is not None and SCENARIO_SPECS[scenario].allow_empty_triggers
    )
    triggers = _parse_triggers(
        trace,
        allow_empty=allow_empty_triggers,
        violations=violations,
    )
    frames = _parse_frames(trace, violations=violations)

    pre_cutoff_ns: int | None = None
    post_cutoff_ns: int | None = None
    trigger_window_ns: int | None = None
    if triggers:
        pre_cutoff_ns = min(t.request_ns for t in triggers)
        post_cutoff_ns = max(t.consumer_ns for t in triggers)
        trigger_window_ns = post_cutoff_ns - pre_cutoff_ns

    temporal_skipped = pre_cutoff_ns is None or post_cutoff_ns is None
    if not temporal_skipped:
        assert pre_cutoff_ns is not None and post_cutoff_ns is not None
        _check_temporal_bracketing(frames, pre_cutoff_ns, post_cutoff_ns, violations)

    _check_fifo_ordering(frames, violations)
    _check_buffer_lifetimes(frames, violations)
    unique_saved_sha256 = _check_distinct_sha256(frames, violations)

    saved_frames = [f for f in frames if f.is_saved]
    evicted_frames = [f for f in frames if f.is_evicted_only]
    history_frames = [f for f in frames if f.role == "history"]
    current_frames = [f for f in frames if f.role == "current"]
    saved_history_frames = [f for f in saved_frames if f.role == "history"]
    saved_current_frames = [f for f in saved_frames if f.role == "current"]

    if scenario is not None:
        _check_scenario_count_gate(
            scenario,
            len(saved_history_frames),
            len(saved_current_frames),
            violations,
        )

    failed_checks = {v["check"] for v in violations}
    checks = {
        "triggers": "FAIL" if "triggers" in failed_checks else "PASS",
        "frame_schema": "FAIL" if "frame_schema" in failed_checks else "PASS",
        "temporal_bracketing": (
            "SKIP"
            if temporal_skipped
            else ("FAIL" if "temporal_bracketing" in failed_checks else "PASS")
        ),
        "fifo_ordering": "FAIL" if "fifo_ordering" in failed_checks else "PASS",
        "buffer_lifetime": "FAIL" if "buffer_lifetime" in failed_checks else "PASS",
        "distinct_sha256": "FAIL" if "distinct_sha256" in failed_checks else "PASS",
        "scenario_count_gate": (
            "SKIP"
            if scenario is None
            else ("FAIL" if "scenario_count_gate" in failed_checks else "PASS")
        ),
    }

    passed = len(violations) == 0
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "PASS" if passed else "FAIL",
        "passed": passed,
        "scenario": scenario,
        "clock_domain": "virtual_ns",
        "cutoffs": {
            "pre_cutoff_ns": pre_cutoff_ns,
            "post_cutoff_ns": post_cutoff_ns,
            "trigger_window_ns": trigger_window_ns,
            "trigger_count": len(triggers),
            "trigger_routes": sorted({t.route for t in triggers}),
        },
        "counts": {
            "total_frames": len(frames),
            "saved_frames": len(saved_frames),
            "evicted_frames": len(evicted_frames),
            "history_frames": len(history_frames),
            "current_frames": len(current_frames),
            "saved_history_frames": len(saved_history_frames),
            "saved_current_frames": len(saved_current_frames),
            "unique_saved_sha256": unique_saved_sha256,
        },
        "checks": checks,
        "violations": violations,
    }


def render_markdown_report(report: Mapping[str, Any]) -> str:
    """Render an audit report dictionary as a concise Markdown summary."""
    cutoffs = report["cutoffs"]
    counts = report["counts"]
    checks = report["checks"]
    violations = report["violations"]

    lines: list[str] = [
        "# M5 Pre-Capture Virtual-Clock Timing Audit (M4-5y v2)",
        "",
        f"- **Status**: `{report['status']}`",
        f"- **Scenario**: `{report['scenario'] or 'unspecified'}`",
        f"- **Clock Domain**: `{report['clock_domain']}`",
        f"- **Cutoffs**: `pre_cutoff_ns={cutoffs['pre_cutoff_ns']}`, "
        f"`post_cutoff_ns={cutoffs['post_cutoff_ns']}`, "
        f"`trigger_window_ns={cutoffs['trigger_window_ns']}` "
        f"(routes: `{', '.join(cutoffs['trigger_routes']) or 'none'}`)",
        "",
        "## Frame Counts",
        "",
        "| Metric | Count |",
        "|---|---:|",
        f"| Total frames | {counts['total_frames']} |",
        f"| Saved frames | {counts['saved_frames']} |",
        f"| Evicted-only frames | {counts['evicted_frames']} |",
        f"| Saved history frames | {counts['saved_history_frames']} |",
        f"| Saved current frames | {counts['saved_current_frames']} |",
        f"| Unique saved SHA-256 | {counts['unique_saved_sha256']} |",
        "",
        "## Invariant Checks",
        "",
        "| Check | Result |",
        "|---|---|",
    ]
    for check_name, check_result in checks.items():
        lines.append(f"| `{check_name}` | `{check_result}` |")

    lines.extend(["", "## Violations", ""])
    if not violations:
        lines.append("None.")
    else:
        for item in violations:
            frame_suffix = ""
            if item.get("frame_ids"):
                frame_suffix = f" (frames: {', '.join(item['frame_ids'])})"
            lines.append(
                f"- **[{item['check']}:{item['code']}]** {item['message']}{frame_suffix}"
            )
    lines.append("")
    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Audit a QEMU virtual_ns pre-capture trace against M4-5y v2 "
            "timing, FIFO, buffer-lifetime, SHA-256, and scenario-count invariants."
        )
    )
    parser.add_argument(
        "--trace",
        required=True,
        type=Path,
        help="Path to the input virtual_ns JSON trace file.",
    )
    parser.add_argument(
        "--scenario",
        choices=tuple(SCENARIO_SPECS.keys()),
        default=None,
        help="Optional pre-capture scenario count gate.",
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
        help="Optional path to write the Markdown audit report.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    try:
        trace_data = json.loads(args.trace.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: failed to read trace {args.trace}: {exc}", file=sys.stderr)
        return 1

    report = audit_trace(trace_data, scenario=args.scenario)

    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    if args.md_out is not None:
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text(render_markdown_report(report), encoding="utf-8")

    scenario_label = report["scenario"] or "unspecified"
    print(
        f"[{report['status']}] scenario={scenario_label} "
        f"saved={report['counts']['saved_history_frames']}+"
        f"{report['counts']['saved_current_frames']} "
        f"violations={len(report['violations'])}"
    )
    for violation in report["violations"]:
        print(
            f"  - [{violation['check']}:{violation['code']}] {violation['message']}",
            file=sys.stderr,
        )

    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
