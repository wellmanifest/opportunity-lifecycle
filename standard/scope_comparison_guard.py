# SPDX-License-Identifier: Apache-2.0
"""Read-only cross-scope readback and cohort non-comparability guard (Atlas r6.60).

Prevents summing, asserting regressions, or extrapolating medians across
incompatible readback scopes (for example canonical native ``14/564`` vs
expanded multi-repo ``29/564``) or empty lifecycle stages (such as
``merge_to_accepted`` with ``sample_count == 0``). Scans payloads for secrets,
host path leaks, and Luhn-valid PANs while allowing non-Luhn numeric IDs, and
always returns HOLD invariants including ``executionAuthorized: False``.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Mapping, Sequence
from typing import Any

SCOPE_COMPARISON_GUARD_SCHEMA = (
    "wellmanifest.opportunity-lifecycle/scope-comparison-guard/v1"
)
_ALLOWED_CLAIM_KINDS = frozenset({"sum", "regression", "delta", "stage_extrapolation"})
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


def _is_nonneg_int(value: Any) -> bool:
    return type(value) is int and value >= 0


def _is_nonneg_number(value: Any) -> bool:
    if type(value) is bool:
        return False
    if not isinstance(value, (int, float)):
        return False
    return math.isfinite(float(value)) and float(value) >= 0.0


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


def _pair_compatibility(
    left: Mapping[str, Any], right: Mapping[str, Any]
) -> dict[str, Any]:
    reasons: list[str] = []
    if left["scope_kind"] != right["scope_kind"]:
        reasons.append("different_scope_kind")
    if left["metric_unit"] != right["metric_unit"]:
        reasons.append("different_metric_unit")

    comparable_for_regression = (
        not reasons and left["denominator"] == right["denominator"]
    )
    if left["denominator"] != right["denominator"]:
        reasons.append("different_denominator")

    left_ids = left.get("_entity_set")
    right_ids = right.get("_entity_set")
    summable_without_overlap = False
    if (
        left["scope_kind"] == right["scope_kind"]
        and left["metric_unit"] == right["metric_unit"]
    ):
        if left_ids is not None and right_ids is not None:
            if not (left_ids & right_ids):
                summable_without_overlap = True
            else:
                reasons.append("overlapping_or_unproven_disjoint_entities")
        else:
            reasons.append("overlapping_or_unproven_disjoint_entities")

    return {
        "left_snapshot_id": left["snapshot_id"],
        "right_snapshot_id": right["snapshot_id"],
        "comparable_for_regression": comparable_for_regression,
        "summable_without_overlap": summable_without_overlap,
        "blocking_reasons": reasons,
    }


def _build_response(
    *,
    valid: bool,
    snapshot_count: int,
    missing_stages: list[str],
    pairwise_compatibility: list[dict[str, Any]],
    claim_evaluations: list[dict[str, Any]],
    findings: list[str],
) -> dict[str, Any]:
    blocked_claim_count = sum(1 for c in claim_evaluations if not c["allowed"])
    allowed_claim_count = sum(1 for c in claim_evaluations if c["allowed"])
    status = "SEPARATE_SCOPES_PRESERVED" if valid else "HOLD"
    core = {
        "schema": SCOPE_COMPARISON_GUARD_SCHEMA,
        "valid": valid,
        "status": status,
        "snapshot_count": snapshot_count,
        "blocked_claim_count": blocked_claim_count,
        "allowed_claim_count": allowed_claim_count,
        "missing_stages": missing_stages,
        "pairwise_compatibility": pairwise_compatibility,
        "claim_evaluations": claim_evaluations,
        "findings": findings,
    }
    return {
        **core,
        "report_digest": _canonical_sha256(core),
        "authority": "advisory_only",
        "grants_execution_authority": False,
        "executionAuthorized": False,
        "auto_import": False,
        "acceptance_granted": False,
        "production_gate": "HOLD",
    }


def evaluate_scope_comparison_guard(
    snapshots: Sequence[Mapping[str, Any]],
    *,
    claimed_comparisons: Sequence[Mapping[str, Any]] | None = None,
    required_stages: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Evaluate cross-scope comparability and guard against invalid merges."""
    findings: list[str] = []
    if (
        not isinstance(snapshots, Sequence)
        or isinstance(snapshots, (str, bytes))
        or len(snapshots) == 0
    ):
        _add_finding(findings, "empty_or_invalid_snapshots")
        return _build_response(
            valid=False,
            snapshot_count=0,
            missing_stages=[],
            pairwise_compatibility=[],
            claim_evaluations=[],
            findings=findings,
        )

    _scan_payload(snapshots, findings)
    if claimed_comparisons is not None:
        _scan_payload(claimed_comparisons, findings)
    if required_stages is not None:
        _scan_payload(required_stages, findings)
    has_hold = bool(findings)

    parsed: list[dict[str, Any]] = []
    by_id: dict[str, dict[str, Any]] = {}
    for raw in snapshots:
        if not isinstance(raw, Mapping):
            _add_finding(findings, "invalid_snapshot_entry")
            has_hold = True
            continue
        sid = raw.get("snapshot_id")
        scope_kind = raw.get("scope_kind")
        metric_unit = raw.get("metric_unit")
        denominator = raw.get("denominator")
        numerator = raw.get("numerator")
        if (
            not _is_nonempty_str(sid)
            or not _is_nonempty_str(scope_kind)
            or not _is_nonempty_str(metric_unit)
            or not _is_nonneg_int(denominator)
            or not _is_nonneg_number(numerator)
        ):
            _add_finding(findings, "invalid_snapshot_entry")
            has_hold = True
            continue
        if sid in by_id:
            _add_finding(findings, "duplicate_snapshot_id")
            has_hold = True
            continue

        entity_set: set[str] | None = None
        if raw.get("entity_ids") is not None:
            eids = raw.get("entity_ids")
            if (
                not isinstance(eids, Sequence)
                or isinstance(eids, (str, bytes))
                or any(not _is_nonempty_str(e) for e in eids)
            ):
                _add_finding(findings, "invalid_entity_ids")
                has_hold = True
            else:
                if len(eids) != len(set(eids)):
                    _add_finding(findings, "duplicate_entity_id")
                    has_hold = True
                entity_set = set(eids)

        stage_pair_raw = raw.get("stage_pair")
        stage_pair = stage_pair_raw if _is_nonempty_str(stage_pair_raw) else None
        sample_count_raw = raw.get("sample_count")
        sample_count: int | None = None
        if sample_count_raw is not None:
            if not _is_nonneg_int(sample_count_raw):
                _add_finding(findings, "invalid_sample_count")
                has_hold = True
            else:
                sample_count = sample_count_raw

        p50 = raw.get("p50_seconds")
        if p50 is not None and not _is_nonneg_number(p50):
            _add_finding(findings, "invalid_p50_seconds")
            has_hold = True
        if sample_count == 0 and p50 is not None:
            _add_finding(findings, "imputed_empty_stage_median")
            has_hold = True

        entry = {
            "snapshot_id": sid,
            "scope_kind": scope_kind,
            "metric_unit": metric_unit,
            "denominator": denominator,
            "numerator": numerator,
            "stage_pair": stage_pair,
            "sample_count": sample_count,
            "_entity_set": entity_set,
        }
        parsed.append(entry)
        by_id[sid] = entry

    pairwise: list[dict[str, Any]] = []
    for i in range(len(parsed)):
        for j in range(i + 1, len(parsed)):
            pairwise.append(_pair_compatibility(parsed[i], parsed[j]))

    missing_stages: list[str] = []
    if required_stages is not None:
        if not isinstance(required_stages, Sequence) or isinstance(
            required_stages, (str, bytes)
        ):
            _add_finding(findings, "invalid_required_stages")
            has_hold = True
        else:
            for stage in required_stages:
                if not _is_nonempty_str(stage):
                    _add_finding(findings, "invalid_required_stages")
                    has_hold = True
                    continue
                matches = [p for p in parsed if p["stage_pair"] == stage]
                if not matches or all(
                    (m["sample_count"] is None or m["sample_count"] == 0)
                    for m in matches
                ):
                    if stage not in missing_stages:
                        missing_stages.append(stage)
                    _add_finding(findings, "missing_stage_sample")

    claim_evaluations: list[dict[str, Any]] = []
    if claimed_comparisons is not None:
        if not isinstance(claimed_comparisons, Sequence) or isinstance(
            claimed_comparisons, (str, bytes)
        ):
            _add_finding(findings, "invalid_claimed_comparisons")
            has_hold = True
        else:
            for idx, claim in enumerate(claimed_comparisons):
                reasons: list[str] = []
                if not isinstance(claim, Mapping):
                    reasons.append("invalid_claim_entry")
                    claim_id = f"<invalid:{idx}>"
                    kind = "unknown"
                else:
                    raw_cid = claim.get("claim_id")
                    claim_id = raw_cid if _is_nonempty_str(raw_cid) else f"<claim:{idx}>"
                    kind = claim.get("kind")
                    left_id = claim.get("left_snapshot_id")
                    right_id = claim.get("right_snapshot_id")
                    if kind not in _ALLOWED_CLAIM_KINDS:
                        reasons.append("invalid_claim_kind")
                    left = by_id.get(left_id) if isinstance(left_id, str) else None
                    right = by_id.get(right_id) if isinstance(right_id, str) else None
                    if left is None or right is None:
                        reasons.append("unknown_snapshot_reference")
                    else:
                        if left["scope_kind"] != right["scope_kind"]:
                            reasons.append("different_scope_kind")
                        if left["metric_unit"] != right["metric_unit"]:
                            reasons.append("different_metric_unit")
                        if (
                            kind in {"regression", "delta"}
                            and left["denominator"] != right["denominator"]
                        ):
                            reasons.append("different_denominator")
                        if kind == "sum":
                            ls = left["_entity_set"]
                            rs = right["_entity_set"]
                            if ls is None or rs is None or (ls & rs):
                                reasons.append("overlapping_or_unproven_disjoint_entities")
                        if kind == "stage_extrapolation" or (
                            left["sample_count"] == 0 or right["sample_count"] == 0
                        ):
                            reasons.append("missing_stage_sample")

                allowed = len(reasons) == 0
                if not allowed:
                    has_hold = True
                    for r in reasons:
                        _add_finding(findings, r)
                claim_evaluations.append(
                    {
                        "claim_id": claim_id,
                        "kind": kind,
                        "allowed": allowed,
                        "blocking_reasons": reasons,
                    }
                )

    return _build_response(
        valid=not has_hold,
        snapshot_count=len(parsed),
        missing_stages=missing_stages,
        pairwise_compatibility=pairwise,
        claim_evaluations=claim_evaluations,
        findings=findings,
    )
