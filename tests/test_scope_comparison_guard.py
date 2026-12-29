# SPDX-License-Identifier: Apache-2.0
"""Tests for standard/scope_comparison_guard.py."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STANDARD_DIR = ROOT / "standard"
if str(STANDARD_DIR) not in sys.path:
    sys.path.insert(0, str(STANDARD_DIR))

from scope_comparison_guard import (
    SCOPE_COMPARISON_GUARD_SCHEMA,
    evaluate_scope_comparison_guard,
)


def _reactor_vs_expanded() -> list[dict]:
    return [
        {
            "snapshot_id": "reactor-canonical",
            "scope_kind": "canonical_native",
            "metric_unit": "criteria",
            "numerator": 14,
            "denominator": 564,
        },
        {
            "snapshot_id": "multi-repo-expanded",
            "scope_kind": "expanded_multi_repo",
            "metric_unit": "criteria",
            "numerator": 29,
            "denominator": 564,
        },
    ]


class ScopeComparisonGuardTests(unittest.TestCase):
    def test_separate_scopes_preserved_without_invalid_claim(self) -> None:
        res = evaluate_scope_comparison_guard(_reactor_vs_expanded())
        self.assertEqual(res["schema"], SCOPE_COMPARISON_GUARD_SCHEMA)
        self.assertTrue(res["valid"])
        self.assertEqual(res["status"], "SEPARATE_SCOPES_PRESERVED")
        self.assertEqual(res["snapshot_count"], 2)
        pair = res["pairwise_compatibility"][0]
        self.assertFalse(pair["comparable_for_regression"])
        self.assertFalse(pair["summable_without_overlap"])
        self.assertIn("different_scope_kind", pair["blocking_reasons"])
        self.assertEqual(res["authority"], "advisory_only")
        self.assertIs(res["grants_execution_authority"], False)
        self.assertIs(res["executionAuthorized"], False)
        self.assertIs(res["auto_import"], False)
        self.assertIs(res["acceptance_granted"], False)
        self.assertEqual(res["production_gate"], "HOLD")

    def test_sum_and_regression_claims_across_scopes_blocked(self) -> None:
        res = evaluate_scope_comparison_guard(
            _reactor_vs_expanded(),
            claimed_comparisons=[
                {
                    "claim_id": "bad-sum",
                    "kind": "sum",
                    "left_snapshot_id": "reactor-canonical",
                    "right_snapshot_id": "multi-repo-expanded",
                },
                {
                    "claim_id": "bad-reg",
                    "kind": "regression",
                    "left_snapshot_id": "reactor-canonical",
                    "right_snapshot_id": "multi-repo-expanded",
                },
            ],
        )
        self.assertFalse(res["valid"])
        self.assertEqual(res["status"], "HOLD")
        self.assertEqual(res["blocked_claim_count"], 2)
        self.assertEqual(res["allowed_claim_count"], 0)
        self.assertIn("different_scope_kind", res["findings"])

    def test_disjoint_vs_overlapping_entity_sums(self) -> None:
        disjoint = [
            {
                "snapshot_id": "part-a",
                "scope_kind": "canonical_native",
                "metric_unit": "criteria",
                "numerator": 2,
                "denominator": 10,
                "entity_ids": ["c1", "c2"],
            },
            {
                "snapshot_id": "part-b",
                "scope_kind": "canonical_native",
                "metric_unit": "criteria",
                "numerator": 2,
                "denominator": 10,
                "entity_ids": ["c3", "c4"],
            },
        ]
        ok = evaluate_scope_comparison_guard(
            disjoint,
            claimed_comparisons=[
                {
                    "claim_id": "ok-sum",
                    "kind": "sum",
                    "left_snapshot_id": "part-a",
                    "right_snapshot_id": "part-b",
                }
            ],
        )
        self.assertTrue(ok["valid"])
        self.assertEqual(ok["status"], "SEPARATE_SCOPES_PRESERVED")
        self.assertEqual(ok["allowed_claim_count"], 1)
        self.assertTrue(ok["pairwise_compatibility"][0]["summable_without_overlap"])

        overlap = [disjoint[0], dict(disjoint[1], entity_ids=["c2", "c3"])]
        bad = evaluate_scope_comparison_guard(
            overlap,
            claimed_comparisons=[
                {
                    "claim_id": "overlap-sum",
                    "kind": "sum",
                    "left_snapshot_id": "part-a",
                    "right_snapshot_id": "part-b",
                }
            ],
        )
        self.assertFalse(bad["valid"])
        self.assertEqual(bad["status"], "HOLD")
        self.assertIn("overlapping_or_unproven_disjoint_entities", bad["findings"])

    def test_lead_time_missing_stage_and_imputed_median_guard(self) -> None:
        snaps = [
            {
                "snapshot_id": "lt-open-to-merge",
                "scope_kind": "lead_time_cohort",
                "metric_unit": "seconds",
                "numerator": 12,
                "denominator": 12,
                "stage_pair": "pr_open_to_merge",
                "sample_count": 12,
                "p50_seconds": 142.5,
            },
            {
                "snapshot_id": "lt-merge-to-accept",
                "scope_kind": "lead_time_cohort",
                "metric_unit": "seconds",
                "numerator": 0,
                "denominator": 12,
                "stage_pair": "merge_to_accepted",
                "sample_count": 0,
                "p50_seconds": None,
            },
        ]
        ok = evaluate_scope_comparison_guard(
            snaps, required_stages=["pr_open_to_merge", "merge_to_accepted"]
        )
        self.assertTrue(ok["valid"])
        self.assertEqual(ok["status"], "SEPARATE_SCOPES_PRESERVED")
        self.assertEqual(ok["missing_stages"], ["merge_to_accepted"])
        self.assertIn("missing_stage_sample", ok["findings"])

        extrap = evaluate_scope_comparison_guard(
            snaps,
            required_stages=["pr_open_to_merge", "merge_to_accepted"],
            claimed_comparisons=[
                {
                    "claim_id": "bad-extrap",
                    "kind": "stage_extrapolation",
                    "left_snapshot_id": "lt-open-to-merge",
                    "right_snapshot_id": "lt-merge-to-accept",
                }
            ],
        )
        self.assertFalse(extrap["valid"])
        self.assertEqual(extrap["status"], "HOLD")
        self.assertEqual(extrap["blocked_claim_count"], 1)

        imputed = [snaps[0], dict(snaps[1], p50_seconds=142.5)]
        bad_imp = evaluate_scope_comparison_guard(imputed)
        self.assertFalse(bad_imp["valid"])
        self.assertEqual(bad_imp["status"], "HOLD")
        self.assertIn("imputed_empty_stage_median", bad_imp["findings"])

    def test_security_scans_and_non_luhn_id_allowed(self) -> None:
        secret_val = "s" + "k-" + ("A" * 24)
        host_val = "/h" + "ome/alice/work"
        pan_val = "4111" + (" 1111" * 3)
        non_luhn = "12345678901234"

        for bad_kind, expected in (
            (secret_val, "secret_pattern_detected"),
            (host_val, "host_path_leak"),
            (pan_val, "payment_card_pan_forbidden"),
        ):
            res = evaluate_scope_comparison_guard(
                [
                    {
                        "snapshot_id": "s1",
                        "scope_kind": bad_kind,
                        "metric_unit": "criteria",
                        "numerator": 1,
                        "denominator": 1,
                    }
                ]
            )
            self.assertFalse(res["valid"])
            self.assertEqual(res["status"], "HOLD")
            self.assertIn(expected, res["findings"])

        ok = evaluate_scope_comparison_guard(
            [
                {
                    "snapshot_id": f"snap-{non_luhn}",
                    "scope_kind": "canonical_native",
                    "metric_unit": "criteria",
                    "numerator": 1,
                    "denominator": 1,
                }
            ]
        )
        self.assertTrue(ok["valid"])
        self.assertEqual(ok["status"], "SEPARATE_SCOPES_PRESERVED")

    def test_determinism_and_empty_input(self) -> None:
        r1 = evaluate_scope_comparison_guard(_reactor_vs_expanded())
        r2 = evaluate_scope_comparison_guard(_reactor_vs_expanded())
        self.assertEqual(r1["report_digest"], r2["report_digest"])

        empty = evaluate_scope_comparison_guard([])
        self.assertFalse(empty["valid"])
        self.assertEqual(empty["status"], "HOLD")
        self.assertIn("empty_or_invalid_snapshots", empty["findings"])


if __name__ == "__main__":
    unittest.main()
