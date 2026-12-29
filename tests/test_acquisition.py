"""Tests of the free-value acquisition and settlement contract (ol-06)."""

from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "standard"))

from acquisition_check import summarize, validate
from matrix_check import check_successor, load

EXAMPLE = ROOT / "examples/bicycle-acquisition.json"


def _make_conversion(
    conv_id: str,
    customer_id: str,
    offer_revision: int = 1,
    status: str = "paid",
    attribution: str = "verified",
    receipt: str | None = "urn:example:receipt:extra",
    days_to_cash: int | None = 4,
    revenue_net: str | None = "299",
    human_minutes: str | None = "30",
) -> dict:
    return {
        "id": conv_id,
        "customerId": customer_id,
        "offerRef": "urn:example:offer:brake_adjust",
        "offerRevision": offer_revision,
        "providerId": "workshop_alpha",
        "attribution": attribution,
        "status": status,
        "receipt": receipt,
        "daysToCash": days_to_cash,
        "revenueNet": revenue_net,
        "costs": {
            "fulfillment": "90",
            "logistics": "25",
            "humanMinutes": human_minutes,
            "humanRatePerHour": "120",
            "aiCost": "5",
            "commissionAndPaymentFee": "0",
            "reworkReserve": "20",
        },
    }


class AcquisitionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.record = load(EXAMPLE)
        self.inbound, self.zero_paid, self.expensive = self.record["cohorts"]

    def codes(self) -> set[str]:
        return {item["code"] for item in validate(self.record)}

    def cohort_summary(self, index: int = 0) -> dict:
        return summarize(self.record)["cohorts"][index]

    def test_example_cohorts(self) -> None:
        self.assertEqual(self.codes(), set())
        summary = summarize(self.record)
        self.assertFalse(summary["executionAuthorized"])
        self.assertEqual(summary["taxBasis"], "net")

        inbound = summary["cohorts"][0]
        self.assertEqual(inbound["status"], "economically_admissible")
        self.assertEqual(inbound["blockingReasons"], [])
        self.assertEqual(inbound["totalSpend"], "70.00")
        self.assertEqual(inbound["costPerAttempt"], "7.00")
        self.assertEqual(inbound["sunkSpend"], "0.00")
        self.assertEqual(inbound["uniquePaidCustomers"], 2)
        self.assertEqual(inbound["verifiedPaidConversions"], 2)
        self.assertEqual(inbound["excludedConversions"]["demo"], 1)
        self.assertEqual(inbound["conversionRate"], "0.2000")
        self.assertEqual(inbound["cac"], "35.00")
        self.assertEqual(inbound["averageDaysToCash"], "4.00")
        self.assertEqual(inbound["averageUnitMarginBeforeCac"], "99.00")
        self.assertEqual(inbound["realizedMarginPerCustomer"], "99.00")
        self.assertEqual(inbound["netContributionPerCustomer"], "64.00")
        self.assertEqual(inbound["minimumFloorPrice"], "295.00")
        self.assertEqual(inbound["breakEven"], "above_break_even")
        self.assertEqual(inbound["confirmedMakers"], 2)

        zero = summary["cohorts"][1]
        self.assertEqual(zero["status"], "hold")
        self.assertIsNone(zero["cac"])
        self.assertEqual(zero["sunkSpend"], "45.00")
        self.assertEqual(zero["conversionRate"], "0.0000")
        self.assertEqual(zero["breakEven"], "unknown")
        self.assertIn("no_verified_paid_customer", zero["blockingReasons"])
        self.assertIn("open_gaps", zero["blockingReasons"])

        expensive = summary["cohorts"][2]
        self.assertEqual(expensive["status"], "blocked")
        self.assertEqual(expensive["cac"], "103.60")
        self.assertEqual(expensive["netContributionPerCustomer"], "-4.60")
        self.assertEqual(expensive["breakEven"], "below_break_even")
        self.assertIn("cac_exceeds_limit", expensive["blockingReasons"])
        self.assertIn("below_break_even", expensive["blockingReasons"])
        self.assertIn("margin_below_target", expensive["blockingReasons"])

    def test_zero_paid_customers_makes_cac_unknown_not_zero(self) -> None:
        self.zero_paid["attempts"].update(count=0, freeAttemptCost="0", campaignCost="15", qualificationCost="10")
        row = self.cohort_summary(1)
        self.assertIsNone(row["cac"])
        self.assertIsNone(row["conversionRate"])
        self.assertIsNone(row["costPerAttempt"])
        self.assertEqual(row["sunkSpend"], "25.00")
        self.assertEqual(row["breakEven"], "unknown")

    def test_demo_refunded_cancelled_pending_and_ambiguous_never_count_as_paid(self) -> None:
        self.inbound["conversions"].extend(
            [
                _make_conversion("conv_ambig", "cust_ambig", attribution="ambiguous"),
                _make_conversion("conv_unattr", "cust_unattr", attribution="unattributed"),
                _make_conversion("conv_refund", "cust_ref", status="refunded"),
                _make_conversion("conv_cancel", "cust_can", status="cancelled"),
                _make_conversion("conv_pending", "cust_pen", status="pending", receipt=None, days_to_cash=None, revenue_net=None),
            ]
        )
        row = self.cohort_summary(0)
        self.assertEqual(row["uniquePaidCustomers"], 2)
        self.assertEqual(row["verifiedPaidConversions"], 2)
        self.assertEqual(
            row["excludedConversions"],
            {
                "ambiguousOrUnattributed": 2,
                "refunded": 1,
                "cancelled": 1,
                "demo": 1,
                "pending": 1,
            },
        )

    def test_unique_paid_customers_deduplicated_and_duplicate_revision_rejected(self) -> None:
        self.inbound["conversions"].append(_make_conversion("conv_cust_a_v2", "cust_a", offer_revision=2))
        self.assertEqual(self.codes(), set())
        row = self.cohort_summary(0)
        self.assertEqual(row["verifiedPaidConversions"], 3)
        self.assertEqual(row["uniquePaidCustomers"], 2)
        self.assertEqual(row["cac"], "35.00")
        self.assertEqual(row["realizedMarginPerCustomer"], "148.50")
        self.assertEqual(row["netContributionPerCustomer"], "113.50")

        self.inbound["conversions"].append(_make_conversion("conv_cust_a_v2_dup", "cust_a", offer_revision=2))
        self.assertEqual(self.codes(), {"OPL-405"})

    def test_unknown_critical_cost_marks_margin_unknown_and_holds(self) -> None:
        self.inbound["conversions"][0]["costs"]["fulfillment"] = None
        row = self.cohort_summary(0)
        self.assertEqual(row["status"], "hold")
        self.assertIsNone(row["averageUnitMarginBeforeCac"])
        self.assertIsNone(row["realizedMarginPerCustomer"])
        self.assertIsNone(row["netContributionPerCustomer"])
        self.assertIsNone(row["minimumFloorPrice"])
        self.assertEqual(row["breakEven"], "unknown")
        self.assertIn("critical_cost_unknown", row["blockingReasons"])

    def test_manual_handling_time_doubling_blocks_below_target_margin(self) -> None:
        for conv in self.inbound["conversions"][:2]:
            conv["costs"]["humanMinutes"] = "60"
        row = self.cohort_summary(0)
        self.assertEqual(row["averageUnitMarginBeforeCac"], "39.00")
        self.assertEqual(row["netContributionPerCustomer"], "4.00")
        self.assertEqual(row["status"], "blocked")
        self.assertIn("margin_below_target", row["blockingReasons"])

    def test_channel_authorization_rights_and_consent_gates(self) -> None:
        self.inbound["channel"]["authorization"]["state"] = "prohibited"
        self.assertEqual(self.cohort_summary(0)["status"], "blocked")
        self.assertIn("channel_not_allowed", self.cohort_summary(0)["blockingReasons"])

        self.inbound["channel"]["authorization"]["state"] = "unknown"
        self.assertEqual(self.cohort_summary(0)["status"], "hold")

        self.inbound["channel"]["authorization"]["state"] = "allowed"
        self.inbound["channel"]["authorization"]["terms"] = None
        self.assertEqual(self.codes(), {"OPL-403"})

        self.inbound["channel"]["authorization"]["terms"] = "https://own-form.example/terms"
        self.inbound["freeDeliverable"]["rightsAndConsent"]["evidence"] = None
        self.assertEqual(self.codes(), {"OPL-403"})

        self.inbound["freeDeliverable"]["rightsAndConsent"].update(dataRights="missing", contactConsent="unknown")
        self.assertEqual(self.codes(), set())
        self.assertEqual(self.cohort_summary(0)["status"], "blocked")

    def test_budget_cap_per_attempt_cap_and_truthful_framing_refused(self) -> None:
        original = self.record
        changes = [
            lambda r: r["cohorts"][0]["freeDeliverable"].update(truthfulFraming=False),
            lambda r: r["cohorts"][0]["attempts"].update(campaignCost="100"),
            lambda r: r["cohorts"][0]["attempts"].update(freeAttemptCost="51"),
            lambda r: r["cohorts"][1]["attempts"].update(count=0, freeAttemptCost="1"),
        ]
        for change in changes:
            self.record = copy.deepcopy(original)
            change(self.record)
            self.assertEqual(self.codes(), {"OPL-404"})

    def test_client_calibration_supply_alternative_maker_and_measured_quality_gates(self) -> None:
        self.inbound["clientCalibration"]["evidenceCalibration"] = "refused"
        self.assertEqual(self.cohort_summary(0)["status"], "blocked")
        self.assertIn("client_evidence_refused", self.cohort_summary(0)["blockingReasons"])

        self.inbound["clientCalibration"]["evidenceCalibration"] = "observed"
        self.inbound["clientCalibration"]["budgetAndUrgencyConfirmed"] = "unconfirmed"
        self.assertEqual(self.cohort_summary(0)["status"], "hold")
        self.assertIn("budget_not_confirmed", self.cohort_summary(0)["blockingReasons"])

        self.inbound["clientCalibration"]["budgetAndUrgencyConfirmed"] = "confirmed"
        self.inbound["supplyReadiness"]["qualifiedMakers"][1]["availability"] = "unavailable"
        row = self.cohort_summary(0)
        self.assertEqual(row["status"], "hold")
        self.assertIn("missing_alternative_maker", row["blockingReasons"])

        self.inbound["supplyReadiness"]["qualifiedMakers"][0]["availability"] = "unknown"
        self.assertIn("no_confirmed_maker", self.cohort_summary(0)["blockingReasons"])

        self.inbound["supplyReadiness"]["qualifiedMakers"][0]["availability"] = "confirmed"
        self.inbound["supplyReadiness"]["qualifiedMakers"][1]["availability"] = "confirmed"
        self.inbound["supplyReadiness"]["qualityCheck"]["matchesRevision"] = False
        row = self.cohort_summary(0)
        self.assertEqual(row["status"], "hold")
        self.assertIn("quality_unverified", row["blockingReasons"])

        self.inbound["supplyReadiness"]["qualityCheck"]["evidence"] = None
        self.assertEqual(self.codes(), {"OPL-406"})

    def test_schema_rejects_authority_auto_outreach_auto_scale_and_personality_score(self) -> None:
        original = self.record
        changes = [
            lambda r: r.update(executionAuthorized=True),
            lambda r: r["cohorts"][0]["channel"].update(autoOutreach=True),
            lambda r: r["cohorts"][0]["freeDeliverable"].update(autoScaleBudget=True),
            lambda r: r["cohorts"][0]["clientCalibration"].update(personalityScore=9),
        ]
        for change in changes:
            self.record = copy.deepcopy(original)
            change(self.record)
            self.assertEqual(self.codes(), {"OPL-401"})

    def test_duplicate_ids_and_paid_without_receipt_refused(self) -> None:
        original = self.record
        self.record = copy.deepcopy(original)
        self.record["cohorts"].append(copy.deepcopy(self.record["cohorts"][0]))
        self.assertEqual(self.codes(), {"OPL-402"})

        self.record = copy.deepcopy(original)
        self.record["cohorts"][0]["conversions"][1]["id"] = self.record["cohorts"][0]["conversions"][0]["id"]
        self.assertEqual(self.codes(), {"OPL-402"})

        self.record = copy.deepcopy(original)
        self.record["cohorts"][0]["supplyReadiness"]["qualifiedMakers"][1]["id"] = "workshop_alpha"
        self.assertEqual(self.codes(), {"OPL-402"})

        self.record = copy.deepcopy(original)
        self.record["cohorts"][0]["conversions"][0]["receipt"] = None
        self.assertEqual(self.codes(), {"OPL-405"})

    def test_a_change_needs_the_next_revision(self) -> None:
        old = copy.deepcopy(self.record)
        self.inbound["openGaps"] = ["urg:example:new_gap"]
        with self.assertRaisesRegex(ValueError, "OPL-007"):
            check_successor(old, self.record, "acquisitionId", validate)
        self.record["revision"] = 2
        check_successor(old, self.record, "acquisitionId", validate)

    def test_cli_matches_summarize_and_rejects_duplicate_json_keys(self) -> None:
        command = [sys.executable, str(ROOT / "standard/acquisition_check.py"), str(EXAMPLE)]
        run = subprocess.run(command, check=True, capture_output=True, text=True)
        self.assertEqual(json.loads(run.stdout), summarize(self.record))

        with tempfile.TemporaryDirectory() as folder:
            dup = Path(folder, "dup.json")
            dup.write_text('{"schema": 1, "schema": 2}', encoding="utf-8")
            bad = subprocess.run(
                [sys.executable, str(ROOT / "standard/acquisition_check.py"), str(dup)],
                check=False,
                capture_output=True,
                text=True,
            )
        self.assertEqual(bad.returncode, 1)
        self.assertIn("duplicate JSON key", bad.stderr)


if __name__ == "__main__":
    unittest.main()
