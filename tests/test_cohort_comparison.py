# SPDX-License-Identifier: Apache-2.0
"""Tests for standard/cohort_comparison.py (Atlas r6.58 item 5)."""

from __future__ import annotations

import math
import unittest

from standard.cohort_comparison import (
    MATCHED_COHORT_COMPARISON_SCHEMA,
    compare_matched_cohorts,
)


def _rec(
    item_id: str,
    *,
    repo: str = "wellmanifest/urg",
    merged: bool = True,
    accepted: bool = False,
    assigned_to_merge_seconds: float | None = 250.5,
    active_seconds: float | None = 77.0,
    wait_seconds: float | None = 150.0,
    merge_to_accept_seconds: float | None = None,
) -> dict[str, object]:
    return {
        "item_id": item_id,
        "repo": repo,
        "merged": merged,
        "accepted": accepted,
        "assigned_to_merge_seconds": assigned_to_merge_seconds,
        "active_seconds": active_seconds,
        "wait_seconds": wait_seconds,
        "merge_to_accept_seconds": merge_to_accept_seconds,
    }


def _reactor_like_window(window_id: str, start: str, end: str, offset: float = 0.0) -> dict[str, object]:
    assigned = [200.5, 220.5, 240.5, 250.0, 251.0, 270.5, 290.5, 310.5]
    active = [60.0, 65.0, 70.0, 76.0, 78.0, 82.0, 90.0, 95.0]
    wait = [110.0, 125.0, 140.0, 149.0, 151.0, 165.0, 180.0, 195.0]
    records = [
        _rec(
            f"PR-{idx + 1}",
            assigned_to_merge_seconds=assigned[idx] + offset,
            active_seconds=active[idx] + offset,
            wait_seconds=wait[idx] + offset,
            merge_to_accept_seconds=None,
        )
        for idx in range(8)
    ]
    return {
        "window_id": window_id,
        "start": start,
        "end": end,
        "records": records,
    }


class MatchedCohortComparisonTests(unittest.TestCase):
    def test_exact_match_reactor_like_metrics_and_no_imputation(self) -> None:
        left = _reactor_like_window("r73", "2026-12-29T10:00:00Z", "2026-12-29T12:00:00Z", offset=0.0)
        right = _reactor_like_window("r74", "2026-12-29T12:00:00Z", "2026-12-29T14:00:00Z", offset=10.0)

        res = compare_matched_cohorts(left_window=left, right_window=right)
        self.assertEqual(res["schema"], MATCHED_COHORT_COMPARISON_SCHEMA)
        self.assertTrue(res["valid"])
        self.assertEqual(res["status"], "COMPARED")
        self.assertEqual(res["comparability"], "EXACT_MATCH")
        self.assertEqual(res["findings"], [])
        self.assertEqual(res["matched_comparison"]["matched_count"], 8)
        self.assertEqual(res["matched_comparison"]["left_only_count"], 0)
        self.assertEqual(res["matched_comparison"]["right_only_count"], 0)

        lm = res["matched_comparison"]["left_matched"]
        self.assertEqual(lm["assigned_to_merge"], {"n": 8, "p50_seconds": 250.5})
        self.assertEqual(lm["active"], {"n": 8, "p50_seconds": 77.0})
        self.assertEqual(lm["wait"], {"n": 8, "p50_seconds": 150.0})
        self.assertEqual(lm["merge_to_accept"], {"n": 0, "p50_seconds": None})

        deltas = res["matched_comparison"]["deltas"]
        self.assertEqual(deltas["assigned_to_merge_p50_delta_seconds"], 10.0)
        self.assertEqual(deltas["active_p50_delta_seconds"], 10.0)
        self.assertEqual(deltas["wait_p50_delta_seconds"], 10.0)
        self.assertIsNone(deltas["merge_to_accept_p50_delta_seconds"])

        self.assertRegex(res["report_digest"], r"^sha256:[0-9a-f]{64}$")
        self.assertEqual(res["authority"], "advisory_only")
        self.assertIs(res["executionAuthorized"], False)
        self.assertIs(res["grants_execution_authority"], False)
        self.assertIs(res["auto_import"], False)
        self.assertIs(res["acceptance_granted"], False)
        self.assertEqual(res["production_gate"], "HOLD")

    def test_partial_match_excludes_unmatched_items_from_deltas(self) -> None:
        left = {
            "window_id": "w1",
            "start": "2026-12-29T10:00:00Z",
            "end": "2026-12-29T11:00:00Z",
            "records": [
                _rec("shared-1", assigned_to_merge_seconds=100.0),
                _rec("left-only", assigned_to_merge_seconds=9999.0),
            ],
        }
        right = {
            "window_id": "w2",
            "start": "2026-12-29T11:00:00Z",
            "end": "2026-12-29T12:00:00Z",
            "records": [
                _rec("shared-1", assigned_to_merge_seconds=120.0),
                _rec("right-only", assigned_to_merge_seconds=1.0),
            ],
        }
        res = compare_matched_cohorts(left_window=left, right_window=right)
        self.assertTrue(res["valid"])
        self.assertEqual(res["comparability"], "PARTIAL_MATCH")
        self.assertEqual(res["matched_comparison"]["matched_count"], 1)
        self.assertEqual(res["matched_comparison"]["left_only_count"], 1)
        self.assertEqual(res["matched_comparison"]["right_only_count"], 1)
        self.assertEqual(
            res["matched_comparison"]["deltas"]["assigned_to_merge_p50_delta_seconds"],
            20.0,
        )

    def test_overlapping_windows_with_no_common_keys_fail_closed(self) -> None:
        left = {
            "window_id": "overlap-a",
            "start": "2026-12-29T10:00:00Z",
            "end": "2026-12-29T13:00:00Z",
            "records": [_rec("a-1"), _rec("a-2"), _rec("a-3")],
        }
        right = {
            "window_id": "overlap-b",
            "start": "2026-12-29T12:00:00Z",
            "end": "2026-12-29T15:00:00Z",
            "records": [_rec("b-1"), _rec("b-2"), _rec("b-3"), _rec("b-4")],
        }
        res = compare_matched_cohorts(left_window=left, right_window=right)
        self.assertFalse(res["valid"])
        self.assertEqual(res["status"], "HOLD")
        self.assertEqual(res["comparability"], "NOT_COMPARABLE")
        self.assertIn("overlapping_windows", res["findings"])
        self.assertIn("no_common_keys", res["findings"])
        self.assertIsNone(res["matched_comparison"]["deltas"])

    def test_non_overlapping_windows_with_no_common_keys_fail_closed(self) -> None:
        left = {
            "window_id": "w1",
            "start": "2026-12-29T10:00:00Z",
            "end": "2026-12-29T11:00:00Z",
            "records": [_rec("a-1")],
        }
        right = {
            "window_id": "w2",
            "start": "2026-12-29T11:00:00Z",
            "end": "2026-12-29T12:00:00Z",
            "records": [_rec("b-1")],
        }
        res = compare_matched_cohorts(left_window=left, right_window=right)
        self.assertFalse(res["valid"])
        self.assertEqual(res["comparability"], "NOT_COMPARABLE")
        self.assertIn("no_common_keys", res["findings"])
        self.assertIsNone(res["matched_comparison"]["deltas"])

    def test_duplicate_item_in_window_fails_closed(self) -> None:
        left = {
            "window_id": "w1",
            "start": "2026-12-29T10:00:00Z",
            "end": "2026-12-29T11:00:00Z",
            "records": [_rec("dup-1"), _rec("dup-1")],
        }
        right = {
            "window_id": "w2",
            "start": "2026-12-29T11:00:00Z",
            "end": "2026-12-29T12:00:00Z",
            "records": [_rec("dup-1")],
        }
        res = compare_matched_cohorts(left_window=left, right_window=right)
        self.assertFalse(res["valid"])
        self.assertIn("duplicate_item_in_window", res["findings"])

    def test_invalid_window_and_negative_or_nan_duration_fail_closed(self) -> None:
        left = {
            "window_id": "w1",
            "start": "2026-12-29T12:00:00Z",
            "end": "2026-12-29T10:00:00Z",
            "records": [],
        }
        right = {
            "window_id": "w2",
            "start": "2026-12-29T12:00:00Z",
            "end": "2026-12-29T13:00:00Z",
            "records": [
                _rec("bad-neg", active_seconds=-1.0),
                _rec("bad-nan", wait_seconds=math.nan),
            ],
        }
        res = compare_matched_cohorts(left_window=left, right_window=right)
        self.assertFalse(res["valid"])
        self.assertEqual(res["comparability"], "NOT_COMPARABLE")
        self.assertIn("invalid_left_window", res["findings"])
        self.assertIn("invalid_record", res["findings"])

    def test_rejects_secret_host_path_and_luhn_pan_allows_non_luhn_id(self) -> None:
        fake_tok = "gh" + "p_" + ("A1b2" * 6)
        fake_host = "/h" + "ome/alice/project/file.json"
        luhn_pan = "4111" + (" 1111" * 3)
        left = {
            "window_id": f"w1 {fake_tok}",
            "start": "2026-12-29T10:00:00Z",
            "end": "2026-12-29T11:00:00Z",
            "records": [_rec(f"id-{fake_host}-{luhn_pan}")],
        }
        right = {
            "window_id": "w2",
            "start": "2026-12-29T11:00:00Z",
            "end": "2026-12-29T12:00:00Z",
            "records": [_rec("x")],
        }
        bad = compare_matched_cohorts(left_window=left, right_window=right)
        self.assertFalse(bad["valid"])
        self.assertIn("secret_pattern_detected", bad["findings"])
        self.assertIn("host_path_leak", bad["findings"])
        self.assertIn("payment_card_pan_forbidden", bad["findings"])

        ok_left = {
            "window_id": "2026-1229-1506-57",
            "start": "2026-12-29T10:00:00Z",
            "end": "2026-12-29T11:00:00Z",
            "records": [_rec("item-1")],
        }
        ok_right = {
            "window_id": "w2",
            "start": "2026-12-29T11:00:00Z",
            "end": "2026-12-29T12:00:00Z",
            "records": [_rec("item-1")],
        }
        ok = compare_matched_cohorts(left_window=ok_left, right_window=ok_right)
        self.assertTrue(ok["valid"], ok["findings"])

    def test_allow_overlapping_windows_still_requires_common_keys(self) -> None:
        left = {
            "window_id": "w1",
            "start": "2026-12-29T10:00:00Z",
            "end": "2026-12-29T13:00:00Z",
            "records": [_rec("a-1")],
        }
        right_disjoint = {
            "window_id": "w2",
            "start": "2026-12-29T12:00:00Z",
            "end": "2026-12-29T15:00:00Z",
            "records": [_rec("b-1")],
        }
        disjoint = compare_matched_cohorts(
            left_window=left,
            right_window=right_disjoint,
            allow_overlapping_windows=True,
        )
        self.assertFalse(disjoint["valid"])
        self.assertIn("no_common_keys", disjoint["findings"])
        self.assertNotIn("overlapping_windows", disjoint["findings"])

        right_shared = {
            "window_id": "w2",
            "start": "2026-12-29T12:00:00Z",
            "end": "2026-12-29T15:00:00Z",
            "records": [_rec("a-1", active_seconds=87.0)],
        }
        shared = compare_matched_cohorts(
            left_window=left,
            right_window=right_shared,
            allow_overlapping_windows=True,
        )
        self.assertTrue(shared["valid"], shared["findings"])
        self.assertEqual(shared["comparability"], "EXACT_MATCH")
        self.assertEqual(shared["matched_comparison"]["deltas"]["active_p50_delta_seconds"], 10.0)


if __name__ == "__main__":
    unittest.main()
