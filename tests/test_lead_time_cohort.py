# SPDX-License-Identifier: Apache-2.0
"""Unit tests for read-only same-cohort lead-time and waiting-owner evaluator (Atlas r6.57)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STANDARD_DIR = ROOT / "standard"
if str(STANDARD_DIR) not in sys.path:
    sys.path.insert(0, str(STANDARD_DIR))

from lead_time_cohort import LEAD_TIME_COHORT_SCHEMA, evaluate_lead_time_cohort

BASELINE = {
    "window_id": "w-baseline",
    "start": "2026-12-29T10:00:00Z",
    "end": "2026-12-29T12:00:00Z",
}
CANDIDATE = {
    "window_id": "w-candidate",
    "start": "2026-12-29T12:00:00Z",
    "end": "2026-12-29T14:00:00Z",
}


def _rec(item_id: str, window_role: str, **overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "item_id": item_id,
        "window_role": window_role,
        "cohort_id": "cohort-r657",
        "criterion_version": "v1",
        "source_ref": f"uribus:{item_id}",
        "stage": "MERGED",
        "created_at": "2026-12-29T10:00:00Z",
        "claimed_at": "2026-12-29T10:10:00Z",
        "merged_at": "2026-12-29T10:40:00Z",
        "tested_at": None,
        "evidence_bound_at": None,
        "accepted_at": None,
        "has_independent_acceptance": False,
        "waiting_owner": None,
        "waiting_step": None,
        "waiting_category": None,
        "rework": False,
        "repeat_test": False,
    }
    base.update(overrides)
    return base


def _assert_hold(test: unittest.TestCase, result: dict[str, object]) -> None:
    test.assertEqual(result["schema"], LEAD_TIME_COHORT_SCHEMA)
    test.assertEqual(result["authority"], "advisory_only")
    test.assertIs(result["executionAuthorized"], False)
    test.assertIs(result["grants_execution_authority"], False)
    test.assertIs(result["auto_import"], False)
    test.assertIs(result["acceptance_granted"], False)
    test.assertEqual(result["production_gate"], "HOLD")
    test.assertTrue(str(result["digest"]).startswith("sha256:"))


class LeadTimeCohortTests(unittest.TestCase):
    def test_same_cohort_before_after_with_valid_timestamps(self) -> None:
        records = [
            _rec(
                "b-1",
                "baseline",
                stage="ACCEPTED",
                claimed_at="2026-12-29T10:00:00Z",
                merged_at="2026-12-29T10:30:00Z",
                tested_at="2026-12-29T10:45:00Z",
                evidence_bound_at="2026-12-29T11:00:00Z",
                accepted_at="2026-12-29T11:30:00Z",
                has_independent_acceptance=True,
                rework=True,
            ),
            _rec(
                "b-2",
                "baseline",
                stage="TESTED",
                claimed_at="2026-12-29T10:00:00Z",
                merged_at="2026-12-29T11:00:00Z",
                waiting_owner="validator",
                waiting_step="evidence_bind",
                waiting_category="missing_evidence_ref",
            ),
            _rec(
                "c-1",
                "candidate",
                stage="ACCEPTED",
                claimed_at="2026-12-29T12:00:00Z",
                merged_at="2026-12-29T12:15:00Z",
                tested_at="2026-12-29T12:25:00Z",
                evidence_bound_at="2026-12-29T12:30:00Z",
                accepted_at="2026-12-29T12:45:00Z",
                has_independent_acceptance=True,
            ),
            _rec(
                "c-2",
                "candidate",
                stage="ACCEPTED",
                claimed_at="2026-12-29T12:00:00Z",
                merged_at="2026-12-29T12:30:00Z",
                tested_at="2026-12-29T12:40:00Z",
                evidence_bound_at="2026-12-29T12:45:00Z",
                accepted_at="2026-12-29T13:30:00Z",
                has_independent_acceptance=True,
            ),
        ]
        result = evaluate_lead_time_cohort(
            cohort_id="cohort-r657",
            baseline_window=BASELINE,
            candidate_window=CANDIDATE,
            records=records,
            correction_ref="corr://r657/single-change",
        )
        self.assertTrue(result["valid"])
        self.assertEqual(result["comparability"], "COMPARABLE")
        self.assertEqual(result["findings"], [])
        _assert_hold(self, result)

        base = result["baseline"]
        cand = result["candidate"]
        self.assertEqual(base["accepted_count"], 1)
        self.assertEqual(base["wip_count"], 1)
        self.assertEqual(base["accepted_per_hour"], 0.5)
        self.assertEqual(base["claimed_to_merged"]["median_seconds"], 2700.0)
        self.assertEqual(base["claimed_to_merged"]["p90_seconds"], 3600.0)
        self.assertEqual(base["merged_to_accepted"]["median_seconds"], 3600.0)
        self.assertTrue(base["lead_time_measurement_valid"])
        self.assertEqual(
            base["top_waiting_bottleneck"],
            {
                "waiting_owner": "validator",
                "waiting_step": "evidence_bind",
                "waiting_category": "missing_evidence_ref",
                "count": 1,
            },
        )

        self.assertEqual(cand["accepted_count"], 2)
        self.assertEqual(cand["wip_count"], 0)
        self.assertEqual(cand["accepted_per_hour"], 1.0)
        self.assertEqual(cand["claimed_to_merged"]["median_seconds"], 1350.0)
        self.assertEqual(cand["merged_to_accepted"]["median_seconds"], 2700.0)
        self.assertEqual(cand["merged_to_accepted"]["p90_seconds"], 3600.0)

        delta = result["before_after"]
        self.assertEqual(delta["wip_delta"], -1)
        self.assertEqual(delta["accepted_delta"], 1)
        self.assertEqual(delta["accepted_per_hour_delta"], 0.5)
        self.assertEqual(delta["rework_rate_delta"], -0.5)
        self.assertEqual(delta["claimed_to_merged_median_delta_seconds"], -1350.0)
        self.assertEqual(delta["merged_to_accepted_median_delta_seconds"], -900.0)

        replay = evaluate_lead_time_cohort(
            cohort_id="cohort-r657",
            baseline_window=BASELINE,
            candidate_window=CANDIDATE,
            records=records,
            correction_ref="corr://r657/single-change",
        )
        self.assertEqual(result["digest"], replay["digest"])

    def test_zero_accepted_sample_reports_unknown_without_imputation(self) -> None:
        # Mirrors Atlas r6.57: WIP 13 -> 14, accepted 0 -> 0, n == 0 for acceptance lead time.
        records = [
            _rec(f"b-{i}", "baseline", stage="CLAIMED", merged_at=None) for i in range(13)
        ] + [_rec(f"c-{i}", "candidate", stage="CLAIMED", merged_at=None) for i in range(14)]
        result = evaluate_lead_time_cohort(
            cohort_id="cohort-r657",
            baseline_window=BASELINE,
            candidate_window=CANDIDATE,
            records=records,
        )
        self.assertTrue(result["valid"])
        self.assertEqual(result["comparability"], "COMPARABLE")
        _assert_hold(self, result)
        for side in ("baseline", "candidate"):
            self.assertEqual(result[side]["accepted_count"], 0)
            self.assertFalse(result[side]["lead_time_measurement_valid"])
            self.assertEqual(result[side]["merged_to_accepted"]["n"], 0)
            self.assertEqual(result[side]["merged_to_accepted"]["status"], "UNKNOWN")
            self.assertIsNone(result[side]["merged_to_accepted"]["median_seconds"])
            self.assertIsNone(result[side]["merged_to_accepted"]["p90_seconds"])
        self.assertEqual(result["before_after"]["wip_delta"], 1)
        self.assertEqual(result["before_after"]["accepted_delta"], 0)
        self.assertIsNone(result["before_after"]["merged_to_accepted_median_delta_seconds"])

    def test_inverted_timestamp_fails_closed(self) -> None:
        records = [
            _rec(
                "b-inv",
                "baseline",
                claimed_at="2026-12-29T11:00:00Z",
                merged_at="2026-12-29T10:30:00Z",
            ),
            _rec("c-ok", "candidate"),
        ]
        result = evaluate_lead_time_cohort(
            cohort_id="cohort-r657",
            baseline_window=BASELINE,
            candidate_window=CANDIDATE,
            records=records,
        )
        self.assertFalse(result["valid"])
        self.assertIn("inverted_timestamp", result["findings"])
        self.assertEqual(result["baseline"]["claimed_to_merged"]["n"], 0)
        self.assertIsNone(result["baseline"]["claimed_to_merged"]["median_seconds"])
        _assert_hold(self, result)

    def test_cohort_mismatch_marks_not_comparable(self) -> None:
        records = [
            _rec("b-1", "baseline", cohort_id="cohort-r657"),
            _rec("c-1", "candidate", cohort_id="cohort-other"),
        ]
        result = evaluate_lead_time_cohort(
            cohort_id="cohort-r657",
            baseline_window=BASELINE,
            candidate_window=CANDIDATE,
            records=records,
        )
        self.assertFalse(result["valid"])
        self.assertEqual(result["comparability"], "NOT_COMPARABLE")
        self.assertIn("cohort_mismatch", result["findings"])
        _assert_hold(self, result)

    def test_unverified_acceptance_claim_not_counted(self) -> None:
        records = [
            _rec(
                "b-fake",
                "baseline",
                stage="ACCEPTED",
                accepted_at="2026-12-29T11:00:00Z",
                has_independent_acceptance=False,
            ),
            _rec("c-1", "candidate"),
        ]
        result = evaluate_lead_time_cohort(
            cohort_id="cohort-r657",
            baseline_window=BASELINE,
            candidate_window=CANDIDATE,
            records=records,
        )
        self.assertFalse(result["valid"])
        self.assertIn("unverified_acceptance_claim", result["findings"])
        self.assertEqual(result["baseline"]["accepted_count"], 0)
        self.assertEqual(result["baseline"]["wip_count"], 1)
        _assert_hold(self, result)

    def test_empty_window_reports_unknown_comparability(self) -> None:
        result = evaluate_lead_time_cohort(
            cohort_id="cohort-r657",
            baseline_window=BASELINE,
            candidate_window=CANDIDATE,
            records=[_rec("b-1", "baseline")],
        )
        self.assertTrue(result["valid"])
        self.assertEqual(result["comparability"], "UNKNOWN")
        self.assertIsNone(result["candidate"]["timestamp_completeness"])
        self.assertIsNone(result["candidate"]["rework_rate"])
        self.assertIsNone(result["candidate"]["repeat_test_rate"])
        _assert_hold(self, result)

    def test_overlapping_windows_fail_closed(self) -> None:
        overlapping_candidate = {
            "window_id": "w-overlap",
            "start": "2026-12-29T11:30:00Z",
            "end": "2026-12-29T13:30:00Z",
        }
        result = evaluate_lead_time_cohort(
            cohort_id="cohort-r657",
            baseline_window=BASELINE,
            candidate_window=overlapping_candidate,
            records=[_rec("b-1", "baseline"), _rec("c-1", "candidate")],
        )
        self.assertFalse(result["valid"])
        self.assertEqual(result["comparability"], "NOT_COMPARABLE")
        self.assertIn("overlapping_windows", result["findings"])
        _assert_hold(self, result)

    def test_secret_and_host_path_leak_fail_closed(self) -> None:
        synthetic_secret = "s" + "k-" + ("z" * 24)
        host_path = "/" + "home" + "/alice/project"
        records = [
            _rec("b-1", "baseline", source_ref=f"uribus:{synthetic_secret}"),
            _rec("c-1", "candidate", waiting_step=host_path),
        ]
        result = evaluate_lead_time_cohort(
            cohort_id="cohort-r657",
            baseline_window=BASELINE,
            candidate_window=CANDIDATE,
            records=records,
        )
        self.assertFalse(result["valid"])
        self.assertIn("secret_pattern_detected", result["findings"])
        self.assertIn("host_path_leak", result["findings"])
        _assert_hold(self, result)

    def test_rework_repeat_test_and_bottleneck_ranking(self) -> None:
        records = [
            _rec(
                "b-1",
                "baseline",
                waiting_owner="owner",
                waiting_step="review",
                waiting_category="owner_review",
                rework=True,
                repeat_test=True,
            ),
            _rec(
                "b-2",
                "baseline",
                waiting_owner="owner",
                waiting_step="review",
                waiting_category="owner_review",
                rework=False,
                repeat_test=True,
            ),
            _rec(
                "b-3",
                "baseline",
                waiting_owner="ci",
                waiting_step="wellman",
                waiting_category="missing_git_context",
            ),
            _rec("c-1", "candidate"),
        ]
        result = evaluate_lead_time_cohort(
            cohort_id="cohort-r657",
            baseline_window=BASELINE,
            candidate_window=CANDIDATE,
            records=records,
        )
        self.assertTrue(result["valid"])
        base = result["baseline"]
        self.assertEqual(base["rework_rate"], round(1 / 3, 6))
        self.assertEqual(base["repeat_test_rate"], round(2 / 3, 6))
        self.assertEqual(len(base["waiting_bottlenecks"]), 2)
        self.assertEqual(base["top_waiting_bottleneck"]["waiting_owner"], "owner")
        self.assertEqual(base["top_waiting_bottleneck"]["count"], 2)
        _assert_hold(self, result)


if __name__ == "__main__":
    unittest.main()
