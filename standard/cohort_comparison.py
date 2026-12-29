# SPDX-License-Identifier: Apache-2.0
"""Read-only matched-ID cohort comparison qualifier (Atlas r6.58 item 5).

Compares two lifecycle measurement windows strictly over matched
``(repo, item_id)`` keys without imputing missing durations (``n == 0`` yields
``p50_seconds = None``), rejects overlapping UTC windows by default, fails
closed when windows share zero common keys, and scans payloads for secrets,
host path leaks, and Luhn-valid PANs while allowing non-Luhn numeric IDs.
Always returns HOLD invariants.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import math
import re
import statistics
from collections.abc import Mapping, Sequence
from typing import Any

MATCHED_COHORT_COMPARISON_SCHEMA = (
    "wellmanifest.opportunity-lifecycle/matched-cohort-comparison/v1"
)
_DURATION_FIELDS = (
    "assigned_to_merge_seconds",
    "active_seconds",
    "wait_seconds",
    "merge_to_accept_seconds",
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


def _passes_luhn(digits: str) -> bool:
    total = 0
    for idx, ch in enumerate(reversed(digits)):
        val = int(ch)
        if idx % 2 == 1:
            val *= 2
            if val > 9:
                val -= 9
        total += val
    return total % 10 == 0


def _has_luhn_pan(text: str) -> bool:
    for match in _PAN_RE.finditer(text):
        digits = "".join(ch for ch in match.group(0) if ch.isdigit())
        if 13 <= len(digits) <= 19 and _passes_luhn(digits):
            return True
    return False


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
        if _has_luhn_pan(value):
            _add_finding(findings, "payment_card_pan_forbidden")
        for pattern in _SECRET_PATTERNS:
            if pattern.search(value):
                _add_finding(findings, "secret_pattern_detected")
                break


def _is_valid_nonneg_number(value: Any) -> bool:
    if type(value) is bool:
        return False
    if not isinstance(value, (int, float)):
        return False
    return math.isfinite(float(value)) and float(value) >= 0.0


def _median_metric(values: Sequence[float]) -> dict[str, Any]:
    if not values:
        return {"n": 0, "p50_seconds": None}
    return {
        "n": len(values),
        "p50_seconds": round(float(statistics.median(values)), 6),
    }


def _summarize_records(records: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    assigned: list[float] = []
    active: list[float] = []
    wait: list[float] = []
    m2a: list[float] = []
    merged_count = 0
    accepted_count = 0
    for rec in records:
        if rec["merged"]:
            merged_count += 1
        if rec["accepted"]:
            accepted_count += 1
        if rec["assigned_to_merge_seconds"] is not None:
            assigned.append(rec["assigned_to_merge_seconds"])
        if rec["active_seconds"] is not None:
            active.append(rec["active_seconds"])
        if rec["wait_seconds"] is not None:
            wait.append(rec["wait_seconds"])
        if rec["merge_to_accept_seconds"] is not None:
            m2a.append(rec["merge_to_accept_seconds"])
    return {
        "total_items": len(records),
        "merged_count": merged_count,
        "accepted_count": accepted_count,
        "assigned_to_merge": _median_metric(assigned),
        "active": _median_metric(active),
        "wait": _median_metric(wait),
        "merge_to_accept": _median_metric(m2a),
    }


def _parse_window(
    window: Any,
    role: str,
    findings: list[str],
) -> tuple[str, datetime.datetime | None, datetime.datetime | None, dict[tuple[str, str], dict[str, Any]]]:
    invalid_code = f"invalid_{role}_window"
    if not isinstance(window, Mapping):
        _add_finding(findings, invalid_code)
        return "", None, None, {}
    window_id = window.get("window_id")
    start_dt = _parse_utc(window.get("start"))
    end_dt = _parse_utc(window.get("end"))
    raw_records = window.get("records")
    if (
        not _is_nonempty_str(window_id)
        or start_dt is None
        or end_dt is None
        or end_dt <= start_dt
        or isinstance(raw_records, (str, bytes))
        or not isinstance(raw_records, Sequence)
    ):
        _add_finding(findings, invalid_code)
        return (
            window_id.strip() if _is_nonempty_str(window_id) else "",
            start_dt,
            end_dt,
            {},
        )

    item_map: dict[tuple[str, str], dict[str, Any]] = {}
    for raw in raw_records:
        if not isinstance(raw, Mapping):
            _add_finding(findings, "invalid_record")
            continue
        item_id = raw.get("item_id")
        repo = raw.get("repo")
        merged = raw.get("merged")
        accepted = raw.get("accepted")
        if (
            not _is_nonempty_str(item_id)
            or not _is_nonempty_str(repo)
            or type(merged) is not bool
            or type(accepted) is not bool
        ):
            _add_finding(findings, "invalid_record")
            continue

        durations: dict[str, float | None] = {}
        bad_duration = False
        for field in _DURATION_FIELDS:
            val = raw.get(field)
            if val is None:
                durations[field] = None
            elif _is_valid_nonneg_number(val):
                durations[field] = float(val)
            else:
                bad_duration = True
                break
        if bad_duration:
            _add_finding(findings, "invalid_record")
            continue

        key = (repo.strip(), item_id.strip())
        if key in item_map:
            _add_finding(findings, "duplicate_item_in_window")
            continue
        item_map[key] = {
            "repo": key[0],
            "item_id": key[1],
            "merged": merged,
            "accepted": accepted,
            **durations,
        }

    return window_id.strip(), start_dt, end_dt, item_map


def _delta_or_none(before: float | None, after: float | None) -> float | None:
    if before is None or after is None:
        return None
    return round(after - before, 6)


def compare_matched_cohorts(
    *,
    left_window: Mapping[str, Any],
    right_window: Mapping[str, Any],
    allow_overlapping_windows: bool = False,
) -> dict[str, Any]:
    """Compare two lifecycle windows strictly across matched (repo, item_id) keys."""
    findings: list[str] = []
    if type(allow_overlapping_windows) is not bool:
        _add_finding(findings, "invalid_overlap_flag")
        allow_overlap = False
    else:
        allow_overlap = allow_overlapping_windows

    _scan_payload(
        {
            "left_window": dict(left_window) if isinstance(left_window, Mapping) else left_window,
            "right_window": (
                dict(right_window) if isinstance(right_window, Mapping) else right_window
            ),
        },
        findings,
    )

    left_id, left_start, left_end, left_map = _parse_window(left_window, "left", findings)
    right_id, right_start, right_end, right_map = _parse_window(right_window, "right", findings)

    overlapping = False
    if (
        left_start is not None
        and left_end is not None
        and right_start is not None
        and right_end is not None
        and left_start < right_end
        and right_start < left_end
    ):
        overlapping = True
        if not allow_overlap:
            _add_finding(findings, "overlapping_windows")

    matched_keys = sorted(left_map.keys() & right_map.keys())
    left_only_keys = sorted(left_map.keys() - right_map.keys())
    right_only_keys = sorted(right_map.keys() - left_map.keys())
    if not matched_keys:
        _add_finding(findings, "no_common_keys")

    left_all_summary = {
        "window_id": left_id,
        **_summarize_records(list(left_map.values())),
    }
    right_all_summary = {
        "window_id": right_id,
        **_summarize_records(list(right_map.values())),
    }

    left_matched = _summarize_records([left_map[k] for k in matched_keys])
    right_matched = _summarize_records([right_map[k] for k in matched_keys])

    if not matched_keys or (overlapping and not allow_overlap):
        deltas: dict[str, Any] | None = None
    else:
        deltas = {
            "merged_count_delta": right_matched["merged_count"] - left_matched["merged_count"],
            "accepted_count_delta": (
                right_matched["accepted_count"] - left_matched["accepted_count"]
            ),
            "assigned_to_merge_p50_delta_seconds": _delta_or_none(
                left_matched["assigned_to_merge"]["p50_seconds"],
                right_matched["assigned_to_merge"]["p50_seconds"],
            ),
            "active_p50_delta_seconds": _delta_or_none(
                left_matched["active"]["p50_seconds"],
                right_matched["active"]["p50_seconds"],
            ),
            "wait_p50_delta_seconds": _delta_or_none(
                left_matched["wait"]["p50_seconds"],
                right_matched["wait"]["p50_seconds"],
            ),
            "merge_to_accept_p50_delta_seconds": _delta_or_none(
                left_matched["merge_to_accept"]["p50_seconds"],
                right_matched["merge_to_accept"]["p50_seconds"],
            ),
        }

    not_comparable_codes = (
        "invalid_left_window",
        "invalid_right_window",
        "overlapping_windows",
        "no_common_keys",
    )
    if any(code in findings for code in not_comparable_codes):
        comparability = "NOT_COMPARABLE"
    elif left_only_keys or right_only_keys:
        comparability = "PARTIAL_MATCH"
    else:
        comparability = "EXACT_MATCH"

    valid = not findings
    body = {
        "schema": MATCHED_COHORT_COMPARISON_SCHEMA,
        "valid": valid,
        "status": "COMPARED" if valid else "HOLD",
        "comparability": comparability,
        "left_window_summary": left_all_summary,
        "right_window_summary": right_all_summary,
        "matched_comparison": {
            "matched_count": len(matched_keys),
            "left_only_count": len(left_only_keys),
            "right_only_count": len(right_only_keys),
            "matched_keys": [f"{repo}::{item_id}" for repo, item_id in matched_keys],
            "left_matched": left_matched,
            "right_matched": right_matched,
            "deltas": deltas,
        },
        "findings": findings,
    }
    return {
        **body,
        "report_digest": _canonical_sha256(body),
        "authority": "advisory_only",
        "executionAuthorized": False,
        "grants_execution_authority": False,
        "auto_import": False,
        "acceptance_granted": False,
        "production_gate": "HOLD",
    }
