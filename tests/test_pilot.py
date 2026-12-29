"""Tests of the portfolio pilot verification contract (ol-07)."""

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

from matrix_check import check_successor, load
from pilot_check import summarize, validate

EXAMPLE = ROOT / "examples/bicycle-pilot.json"


class PilotTests(unittest.TestCase):
    def setUp(self) -> None:
        self.record = load(EXAMPLE)
        self.synth, self.real_hold, self.overrun = self.record["pilots"]

    def codes(self) -> set[str]:
        return {item["code"] for item in validate(self.record)}

    def summary(self) -> dict:
        return summarize(self.record)

    def test_example_portfolio_separates_synthetic_and_real(self) -> None:
        self.assertEqual(self.codes(), set())
        summary = self.summary()
        self.assertFalse(summary["executionAuthorized"])
        self.assertEqual(summary["taxBasis"], "net")

        synth, hold, overrun = summary["pilots"]
        self.assertEqual(synth["status"], "synthetic_verified")
        self.assertEqual(synth["totalCost"], "235.00")
        self.assertEqual(synth["trueMargin"], "64.00")
        self.assertEqual(synth["daysToCash"], 3)
        self.assertTrue(synth["hasIndependentReceipt"])
        self.assertEqual(synth["qualifiedAlternatives"], 1)

        self.assertEqual(hold["status"], "hold")
        self.assertIsNone(hold["totalCost"])
        self.assertIsNone(hold["trueMargin"])
        self.assertIn("no_independent_payment_receipt", hold["blockingReasons"])
        self.assertIn("missing_qualified_alternative", hold["blockingReasons"])
        self.assertIn("critical_cost_unknown", hold["blockingReasons"])
        self.assertIn("open_gaps", hold["blockingReasons"])

        self.assertEqual(overrun["status"], "blocked")
        self.assertEqual(overrun["totalCost"], "265.00")
        self.assertEqual(overrun["trueMargin"], "-15.00")
        self.assertIn("non_positive_true_margin", overrun["blockingReasons"])

        self.assertEqual(
            summary["portfolio"],
            {
                "realPilotsTotal": 2,
                "realPilotsVerified": 0,
                "realPilotsHold": 1,
                "realPilotsBlocked": 1,
                "syntheticPilotsTotal": 1,
                "syntheticPilotsVerified": 1,
                "syntheticPilotsIncomplete": 0,
                "syntheticPilotsBlocked": 0,
                "confirmedRepeatDemandReal": 0,
                "openGapsCount": 1,
                "hasVerifiedRealPilotWithRepeatDemand": False,
            },
        )

    def test_real_pilot_verified_and_repeat_demand_rollup(self) -> None:
        promoted = copy.deepcopy(self.synth)
        promoted.update(id="brake_bracket_real_hold", outcomeKind="real")
        promoted["orderIdempotency"]["orderKey"] = "pilot-brake-bracket-real-001"
        promoted["repeatDemand"] = {
            "observed": "confirmed_repeat_order",
            "evidence": "urn:example:repeat_order:001",
        }
        self.record["pilots"][1] = promoted
        summary = self.summary()
        self.assertFalse(summary["executionAuthorized"])
        self.assertEqual(summary["pilots"][1]["status"], "real_pilot_verified")
        self.assertEqual(summary["portfolio"]["realPilotsVerified"], 1)
        self.assertEqual(summary["portfolio"]["confirmedRepeatDemandReal"], 1)
        self.assertTrue(summary["portfolio"]["hasVerifiedRealPilotWithRepeatDemand"])

    def test_payment_receipt_independence_and_demo_payment_refused(self) -> None:
        self.synth["payment"]["receipt"] = self.synth["payment"]["uiExecutionRef"]
        self.assertEqual(self.codes(), {"OPL-505"})

        self.record = load(EXAMPLE)
        self.record["pilots"][2]["payment"]["receiptSource"] = "ui_demo_only"
        self.assertEqual(self.codes(), {"OPL-505"})

        self.record = load(EXAMPLE)
        self.record["pilots"][2]["payment"]["receipt"] = None
        self.assertEqual(self.codes(), {"OPL-505"})

    def test_technical_validation_self_attestation_and_missing_evidence_refused(self) -> None:
        self.synth["technicalValidation"]["validatorActor"] = "workshop_alpha"
        self.assertEqual(self.codes(), {"OPL-506"})

        self.record = load(EXAMPLE)
        self.record["pilots"][0]["technicalValidation"]["evidence"] = None
        self.assertEqual(self.codes(), {"OPL-506"})

        self.record = load(EXAMPLE)
        self.record["pilots"][0]["technicalValidation"]["matchesSpecRevision"] = False
        row = self.summary()["pilots"][0]
        self.assertEqual(row["status"], "synthetic_incomplete")
        self.assertIn("technical_validation_incomplete", row["blockingReasons"])

    def test_duplicate_order_key_and_duplicate_orders_executed(self) -> None:
        self.real_hold["orderIdempotency"]["orderKey"] = self.synth["orderIdempotency"]["orderKey"]
        self.assertEqual(self.codes(), {"OPL-502"})

        self.record = load(EXAMPLE)
        self.record["pilots"][0]["orderIdempotency"]["duplicateOrdersExecuted"] = 1
        row = self.summary()["pilots"][0]
        self.assertEqual(row["status"], "blocked")
        self.assertIn("duplicate_order_executed", row["blockingReasons"])

    def test_spec_quote_revision_drift_and_date_order_refused(self) -> None:
        original = self.record
        self.record = copy.deepcopy(original)
        self.record["pilots"][0]["specification"]["acceptedQuoteRevision"] = 2
        self.assertEqual(self.codes(), {"OPL-504"})

        self.record = copy.deepcopy(original)
        self.record["pilots"][0]["specification"]["acceptedAt"] = None
        self.assertEqual(self.codes(), {"OPL-504"})

        self.record = copy.deepcopy(original)
        self.record["pilots"][0]["payment"]["paidAt"] = "2026-12-20"
        self.assertEqual(self.codes(), {"OPL-503"})

        self.record = copy.deepcopy(original)
        self.record["pilots"][0]["payment"]["paidAt"] = "2026-02-30"
        self.assertEqual(self.codes(), {"OPL-503"})

    def test_unknown_cost_missing_alternative_and_repeat_demand_evidence(self) -> None:
        self.synth["costs"]["aiCost"] = None
        row = self.summary()["pilots"][0]
        self.assertIsNone(row["trueMargin"])
        self.assertEqual(row["status"], "synthetic_incomplete")
        self.assertIn("critical_cost_unknown", row["blockingReasons"])

        self.synth["repeatDemand"]["observed"] = "confirmed_repeat_order"
        self.assertEqual(self.codes(), {"OPL-507"})

    def test_schema_rejects_authority_and_unsupported_automation(self) -> None:
        original = self.record
        changes = [
            lambda r: r.update(executionAuthorized=True),
            lambda r: r["pilots"][0]["automation"].update(autoOrder=True),
            lambda r: r["pilots"][0]["automation"].update(autoPayment=True),
            lambda r: r["pilots"][0]["automation"].update(standaloneMarketplace=True),
            lambda r: r["pilots"][0].update(extraFlag=True),
        ]
        for change in changes:
            self.record = copy.deepcopy(original)
            change(self.record)
            self.assertEqual(self.codes(), {"OPL-501"})

    def test_a_change_needs_the_next_revision(self) -> None:
        old = copy.deepcopy(self.record)
        self.synth["openGaps"] = ["urg:example:new_gap"]
        with self.assertRaisesRegex(ValueError, "OPL-007"):
            check_successor(old, self.record, "pilotId", validate)
        self.record["revision"] = 2
        check_successor(old, self.record, "pilotId", validate)

    def test_cli_matches_summarize_and_rejects_duplicate_json_keys(self) -> None:
        command = [sys.executable, str(ROOT / "standard/pilot_check.py"), str(EXAMPLE)]
        run = subprocess.run(command, check=True, capture_output=True, text=True)
        self.assertEqual(json.loads(run.stdout), summarize(self.record))

        with tempfile.TemporaryDirectory() as folder:
            dup = Path(folder, "dup.json")
            dup.write_text('{"schema": 1, "schema": 2}', encoding="utf-8")
            bad = subprocess.run(
                [sys.executable, str(ROOT / "standard/pilot_check.py"), str(dup)],
                check=False,
                capture_output=True,
                text=True,
            )
        self.assertEqual(bad.returncode, 1)
        self.assertIn("duplicate JSON key", bad.stderr)


if __name__ == "__main__":
    unittest.main()
