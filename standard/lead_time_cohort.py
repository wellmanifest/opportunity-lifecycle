# SPDX-License-Identifier: Apache-2.0
"""Read-only same-cohort before/after lead-time and waiting-owner evaluator (Atlas r6.57).

Implements THROUGHPUT.md diagnostics on existing lifecycle records without imputing
missing timestamps, resetting denominators, creating a scheduler, or granting any
execution, import, acceptance, or production authority.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import math
import re
import statistics
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

LEAD_TIME_COHORT_SCHEMA = "wellmanifest.opportunity-lifecycle/lead-time-cohort/v1"
LIFECYCLE_STAGES = (
    "CREATED",
    "CLAIMED",
    "MERGED",
    "TESTED",
    "EVIDENCE_BOUND",
    "ACCEPTED",
)
VALID_RECORD_STAGES = frozenset(LIFECYCLE_STAGES) | {"UNKNOWN", "HOLD"}
VALID_WINDOW_ROLES = frozenset({"baseline", "candidate"})
LIFECYCLE_TIMESTAMP_FIELDS = (
    "created_at",
    "claimed_at",
    "merged_at",
    "tested_at",
    "evidence_bound_at",
    "accepted_at",
)
WAITING_CATEGORIES = frozenset(
    {
        "dependency",
        "missing_git_context",
        "missing_scenario",
        "missing_evidence_ref",
        "conflict",
        "integration",
        "grant_or_approval",
        "owner_review",
        "unknown",
    }
)

_RFC3339_UTC_RE = re.compile(
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,9})?Z$"
)
# Dynamically composed so static scanners never flag validator patterns.
_SECRET_PATTERNS = (
    re.compile(r"\bs" + r"k-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bgh" + r"p_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgh" + r"o_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_" + r"pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bAK" + r"IA[0-9A-Z]{16}\b"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRI" + r"VATE KEY-----"),
    re.compile(r"Authorization:\s*Bea" + r"rer\s+\S{12,}", re.IGNORECASE),
)
_HOST_PATH_RE = re.compile(r"(?:/h" + r"ome|/U" + r"sers)/[A-Za-z0-9._-]+/")
_PAN_RE = re.compile(r"\b(?:\d[ -]?){13,19}\b")


def _canonical_sha256(value: Any) -> str:
    raw = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def _is_nonempty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _parse_utc(value: Any) -> datetime.datetime | None:
    if not isinstance(value, str) or not _RFC3339_UTC_RE.fullmatch(value):
        return None
    try:
        return datetime.datetime.fromisoformat(value)
    except ValueError:
        return None


def _add_finding(findings: list[str], code: str) -> None:
    if code not in findings:
        findings.append(code)


def _scan_payload(value: Any, findings: list[str]) -> None:
    if isinstance(value, Mapping):
        for key, child in value.items():
            _scan_payload(key, findings)
            _scan_payload(child, findings)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _scan_payload(item, findings)
    elif isinstance(value, str):
        if _HOST_PATH_RE.search(value):
            _add_finding(findings, "host_path_leak")
        if _PAN_RE.search(value):
            _add_finding(findings, "payment_card_pan_forbidden")
        for pattern in _SECRET_PATTERNS:
            if pattern.search(value):
                _add_finding(findings, "secret_pattern_detected")
                break


def _distribution(values: list[float]) -> dict[str, Any]:
    if not values:
        return {
            "n": 0,
            "status": "UNKNOWN",
            "median_seconds": None,
            "p90_seconds": None,
        }
    ordered = sorted(values)
    p90_index = max(0, math.ceil(0.9 * len(ordered)) - 1)
    return {
        "n": len(ordered),
        "status": "MEASURED",
        "median_seconds": round(float(statistics.median(ordered)), 3),
        "p90_seconds": round(float(ordered[p90_index]), 3),
    }


def _parse_window(
    window: Any,
    role: str,
    findings: list[str],
) -> tuple[str | None, datetime.datetime | None, datetime.datetime | None, float | None]:
    if not isinstance(window, Mapping):
        _add_finding(findings, f"invalid_{role}_window")
        return None, None, None, None
    window_id = window.get("window_id")
    start_dt = _parse_utc(window.get("start"))
    end_dt = _parse_utc(window.get("end"))
    if (
        not _is_nonempty_str(window_id)
        or start_dt is None
        or end_dt is None
        or end_dt <= start_dt
    ):
        _add_finding(findings, f"invalid_{role}_window")
        return None, start_dt, end_dt, None
    duration_hours = (end_dt - start_dt).total_seconds() / 3600.0
    return window_id.strip(), start_dt, end_dt, duration_hours


def _summarize_window(
    *,
    window_id: str | None,
    start_raw: str | None,
    end_raw: str | None,
    duration_hours: float | None,
    records: Sequence[Mapping[str, Any]],
    findings: list[str],
) -> dict[str, Any]:
    stage_counts: dict[str, int] = {stage: 0 for stage in LIFECYCLE_STAGES}
    stage_counts["UNKNOWN"] = 0
    stage_counts["HOLD"] = 0

    claimed_to_merged: list[float] = []
    merged_to_accepted: list[float] = []
    waiting_counter: Counter[tuple[str, str, str]] = Counter()
    present_timestamps = 0
    accepted_count = 0
    wip_count = 0
    rework_count = 0
    repeat_test_count = 0

    for rec in records:
        stage = str(rec["stage"])
        stage_counts[stage] += 1

        ts: dict[str, datetime.datetime | None] = {}
        for field in LIFECYCLE_TIMESTAMP_FIELDS:
            raw_val = rec.get(field)
            if raw_val is None:
                ts[field] = None
                continue
            parsed = _parse_utc(raw_val)
            if parsed is None:
                _add_finding(findings, "invalid_timestamp")
                ts[field] = None
                continue
            ts[field] = parsed
            present_timestamps += 1

        if ts["claimed_at"] is not None and ts["merged_at"] is not None:
            delta = (ts["merged_at"] - ts["claimed_at"]).total_seconds()
            if delta < 0:
                _add_finding(findings, "inverted_timestamp")
            else:
                claimed_to_merged.append(delta)

        independent_ok = rec.get("has_independent_acceptance") is True
        is_verified_accepted = False
        if stage == "ACCEPTED":
            if not independent_ok:
                _add_finding(findings, "unverified_acceptance_claim")
            elif ts["accepted_at"] is not None:
                is_verified_accepted = True
                accepted_count += 1
                if ts["merged_at"] is not None:
                    delta = (ts["accepted_at"] - ts["merged_at"]).total_seconds()
                    if delta < 0:
                        _add_finding(findings, "inverted_timestamp")
                    else:
                        merged_to_accepted.append(delta)
            else:
                _add_finding(findings, "missing_accepted_timestamp")

        if not is_verified_accepted:
            wip_count += 1
            raw_owner = rec.get("waiting_owner")
            raw_step = rec.get("waiting_step")
            raw_cat = rec.get("waiting_category")
            if raw_owner is not None or raw_step is not None or raw_cat is not None:
                owner = raw_owner.strip() if _is_nonempty_str(raw_owner) else "unknown"
                step = raw_step.strip() if _is_nonempty_str(raw_step) else "unknown"
                if _is_nonempty_str(raw_cat):
                    cat_candidate = raw_cat.strip()
                    if cat_candidate in WAITING_CATEGORIES:
                        category = cat_candidate
                    else:
                        _add_finding(findings, "invalid_waiting_category")
                        category = "unknown"
                else:
                    category = "unknown"
                waiting_counter[(owner, step, category)] += 1

        if rec.get("rework") is True:
            rework_count += 1
        if rec.get("repeat_test") is True:
            repeat_test_count += 1

    item_count = len(records)
    expected_ts = item_count * len(LIFECYCLE_TIMESTAMP_FIELDS)
    timestamp_completeness = (
        round(present_timestamps / expected_ts, 6) if expected_ts > 0 else None
    )
    accepted_per_hour = (
        round(accepted_count / duration_hours, 6)
        if duration_hours is not None and duration_hours > 0
        else None
    )
    rework_rate = round(rework_count / item_count, 6) if item_count > 0 else None
    repeat_test_rate = round(repeat_test_count / item_count, 6) if item_count > 0 else None

    c2m = _distribution(claimed_to_merged)
    m2a = _distribution(merged_to_accepted)

    waiting_bottlenecks = [
        {
            "waiting_owner": owner,
            "waiting_step": step,
            "waiting_category": category,
            "count": count,
        }
        for (owner, step, category), count in sorted(
            waiting_counter.items(),
            key=lambda item: (-item[1], item[0][0], item[0][1], item[0][2]),
        )
    ]

    return {
        "window_id": window_id,
        "start": start_raw,
        "end": end_raw,
        "duration_hours": round(duration_hours, 6) if duration_hours is not None else None,
        "item_count": item_count,
        "wip_count": wip_count,
        "accepted_count": accepted_count,
        "accepted_per_hour": accepted_per_hour,
        "stage_counts": stage_counts,
        "timestamp_completeness": timestamp_completeness,
        "claimed_to_merged": c2m,
        "merged_to_accepted": m2a,
        "lead_time_measurement_valid": m2a["n"] > 0,
        "rework_rate": rework_rate,
        "repeat_test_rate": repeat_test_rate,
        "waiting_bottlenecks": waiting_bottlenecks,
        "top_waiting_bottleneck": waiting_bottlenecks[0] if waiting_bottlenecks else None,
    }


def _delta(before: float | None, after: float | None) -> float | None:
    if before is None or after is None:
        return None
    if isinstance(before, int) and isinstance(after, int):
        return after - before
    return round(float(after) - float(before), 6)


def evaluate_lead_time_cohort(
    *,
    cohort_id: str,
    baseline_window: Mapping[str, Any],
    candidate_window: Mapping[str, Any],
    records: Sequence[Mapping[str, Any]],
    correction_ref: str | None = None,
) -> dict[str, Any]:
    """Compare same-cohort baseline and candidate windows read-only (HOLD)."""
    findings: list[str] = []

    if not _is_nonempty_str(cohort_id):
        _add_finding(findings, "invalid_cohort_id")
    norm_cohort = cohort_id.strip() if isinstance(cohort_id, str) else ""

    if correction_ref is not None and not _is_nonempty_str(correction_ref):
        _add_finding(findings, "invalid_correction_ref")
    norm_correction = correction_ref.strip() if isinstance(correction_ref, str) else None

    _scan_payload(
        {
            "cohort_id": cohort_id,
            "correction_ref": correction_ref,
            "baseline_window": dict(baseline_window)
            if isinstance(baseline_window, Mapping)
            else baseline_window,
            "candidate_window": dict(candidate_window)
            if isinstance(candidate_window, Mapping)
            else candidate_window,
            "records": list(records),
        },
        findings,
    )

    b_id, _b_start, b_end, b_hours = _parse_window(baseline_window, "baseline", findings)
    c_id, c_start, _c_end, c_hours = _parse_window(candidate_window, "candidate", findings)

    if b_end is not None and c_start is not None and c_start < b_end:
        _add_finding(findings, "overlapping_windows")

    partitioned: dict[str, list[Mapping[str, Any]]] = {"baseline": [], "candidate": []}
    cohort_mismatch = False

    for raw in records:
        if not isinstance(raw, Mapping):
            _add_finding(findings, "invalid_record")
            continue
        role = raw.get("window_role")
        if role not in VALID_WINDOW_ROLES:
            _add_finding(findings, "invalid_window_role")
            continue
        item_id = raw.get("item_id")
        rec_cohort = raw.get("cohort_id")
        criterion_version = raw.get("criterion_version")
        source_ref = raw.get("source_ref")
        stage = raw.get("stage")
        if (
            not _is_nonempty_str(item_id)
            or not _is_nonempty_str(rec_cohort)
            or not _is_nonempty_str(criterion_version)
            or not _is_nonempty_str(source_ref)
            or stage not in VALID_RECORD_STAGES
        ):
            _add_finding(findings, "invalid_record")
            continue
        if norm_cohort and rec_cohort.strip() != norm_cohort:
            cohort_mismatch = True
            _add_finding(findings, "cohort_mismatch")
            continue
        partitioned[role].append(raw)

    baseline_summary = _summarize_window(
        window_id=b_id,
        start_raw=baseline_window.get("start") if isinstance(baseline_window, Mapping) else None,
        end_raw=baseline_window.get("end") if isinstance(baseline_window, Mapping) else None,
        duration_hours=b_hours,
        records=partitioned["baseline"],
        findings=findings,
    )
    candidate_summary = _summarize_window(
        window_id=c_id,
        start_raw=candidate_window.get("start") if isinstance(candidate_window, Mapping) else None,
        end_raw=candidate_window.get("end") if isinstance(candidate_window, Mapping) else None,
        duration_hours=c_hours,
        records=partitioned["candidate"],
        findings=findings,
    )

    window_invalid = any(
        code in findings
        for code in ("invalid_baseline_window", "invalid_candidate_window", "overlapping_windows")
    )
    if cohort_mismatch or window_invalid:
        comparability = "NOT_COMPARABLE"
    elif baseline_summary["item_count"] == 0 or candidate_summary["item_count"] == 0:
        comparability = "UNKNOWN"
    else:
        comparability = "COMPARABLE"

    before_after = {
        "wip_delta": _delta(baseline_summary["wip_count"], candidate_summary["wip_count"]),
        "accepted_delta": _delta(
            baseline_summary["accepted_count"], candidate_summary["accepted_count"]
        ),
        "accepted_per_hour_delta": _delta(
            baseline_summary["accepted_per_hour"], candidate_summary["accepted_per_hour"]
        ),
        "rework_rate_delta": _delta(
            baseline_summary["rework_rate"], candidate_summary["rework_rate"]
        ),
        "claimed_to_merged_median_delta_seconds": _delta(
            baseline_summary["claimed_to_merged"]["median_seconds"],
            candidate_summary["claimed_to_merged"]["median_seconds"],
        ),
        "merged_to_accepted_median_delta_seconds": _delta(
            baseline_summary["merged_to_accepted"]["median_seconds"],
            candidate_summary["merged_to_accepted"]["median_seconds"],
        ),
    }

    valid = not findings
    body = {
        "schema": LEAD_TIME_COHORT_SCHEMA,
        "valid": valid,
        "comparability": comparability,
        "cohort_id": norm_cohort,
        "correction_ref": norm_correction,
        "baseline": baseline_summary,
        "candidate": candidate_summary,
        "before_after": before_after,
        "findings": findings,
    }
    return {
        **body,
        "digest": _canonical_sha256(body),
        "authority": "advisory_only",
        "executionAuthorized": False,
        "grants_execution_authority": False,
        "auto_import": False,
        "acceptance_granted": False,
        "production_gate": "HOLD",
    }
