"""Tests of the risk record (ol-03)."""

from __future__ import annotations

import copy
import itertools
import json
import subprocess
import sys
import unittest
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "standard"))

from matrix_check import check_successor, load
from risk_check import at_least_one, probability, summarize, validate, wilson

EXAMPLE = ROOT / "examples/bicycle-risk.json"
DIGEST = "sha256:" + "0" * 64


class RiskTests(unittest.TestCase):
    def setUp(self) -> None:
        self.record = load(EXAMPLE)

    def codes(self) -> set[str]:
        return {item["code"] for item in validate(self.record)}

    def option(self) -> dict:
        return summarize(self.record)["options"][0]

    def test_example_is_valid(self) -> None:
        self.assertEqual(validate(self.record), [])

    def test_wilson_matches_published_values(self) -> None:
        for successes, total, low, high in ((2, 8, "0.0715", "0.5907"), (0, 10, "0", "0.2775"), (10, 10, "0.7225", "1"), (5, 10, "0.2366", "0.7634")):
            values = wilson(successes, total)
            self.assertAlmostEqual(values[0], D(low), 4)
            self.assertAlmostEqual(values[1], D(high), 4)

    def test_no_data_is_unknown_and_not_zero(self) -> None:
        event = summarize(self.record)["events"][1]
        self.assertIsNone(event["probability"])
        self.assertIsNone(event["priorityReading"])

    def test_an_unknown_outcome_is_neither_success_nor_failure(self) -> None:
        def chance(*outcomes: str) -> tuple:
            return probability({"method": "wilson_95", "outcomes": [{"occurred": o} for o in outcomes]})

        low, high = chance("yes", "no", "unknown")
        self.assertEqual(low, chance("yes", "no", "no")[0])
        self.assertEqual(high, chance("yes", "no", "yes")[1])
        self.assertEqual(chance("unknown", "unknown"), (0, 1))

    def test_without_proven_independence_only_bounds_are_given(self) -> None:
        self.assertEqual(at_least_one([(D("0.1"), D("0.3")), (D("0.2"), D("0.4"))], False), (D("0.2"), D("0.7")))
        self.assertEqual(at_least_one([(D("0.2"),) * 2, (D("0.3"),) * 2], True), (D("0.44"), D("0.44")))
        self.assertEqual(at_least_one([None, None], False), (0, 1))
        self.assertIsNone(at_least_one([], False))

    def test_the_bounds_hold_for_every_possible_dependence(self) -> None:
        steps = [D(i) / 10 for i in range(11)]
        for a, b in itertools.product(steps, repeat=2):
            low, high = at_least_one([(a, a), (b, b)], False)
            for both in steps:
                if max(0, a + b - 1) <= both <= min(a, b):
                    self.assertTrue(low <= a + b - both <= high)

    def test_a_common_cause_excludes_independence(self) -> None:
        self.record["independence"] = {"reason": "Claimed.", "evidence": ["https://claim.example"]}
        self.assertEqual(self.codes(), {"OPL-106"})
        self.record["commonCauses"] = []
        self.assertEqual(self.codes(), set())
        self.record["independence"]["evidence"] = []
        self.assertEqual(self.codes(), {"OPL-101"})

    def test_a_common_cause_names_what_is_lost_and_what_remains(self) -> None:
        self.record["commonCauses"][0]["prevents"] = ["visit_paid"]
        cause = summarize(self.record)["commonCauses"][0]
        self.assertEqual((cause["lost"], cause["remaining"]), (["visit_paid"], ["course_paid"]))

    def test_expected_loss_needs_both_a_range_and_a_loss(self) -> None:
        harm = self.record["events"][2]
        self.assertEqual(summarize(self.record)["events"][2]["expectedLoss"], {"unit": "PLN", "low": "2.000000", "high": "24.000000"})
        harm["estimate"] = {"method": "unknown", "reason": "No logbook."}
        event = summarize(self.record)["events"][2]
        self.assertIsNone(event["expectedLoss"])
        self.assertEqual(event["largestLoss"], {"unit": "PLN", "amount": "120"})

    def test_a_prohibited_option_stays_prohibited_whatever_the_numbers_are(self) -> None:
        option = self.record["options"][0]
        option["constraints"].append({"reference": "https://law.example/1", "state": "prohibited"})
        option["gaps"] = []
        self.record["events"][2]["loss"].update(low="0", high="0")
        self.assertEqual(self.option()["state"], "prohibited")
        self.assertEqual(self.option()["prohibitedBy"], ["https://law.example/1"])

    def test_open_gaps_and_unknown_constraints_block(self) -> None:
        option = self.record["options"][0]
        for state in ("unknown", "access_denied", "partial", "contradicted"):
            option["gaps"][0]["state"] = state
            self.assertEqual(self.option()["state"], "blocked")
        option["gaps"][0].update(state="resolved", assessment=DIGEST)
        self.assertEqual(self.option()["state"], "ready_for_review")
        option["constraints"][0]["state"] = "unknown"
        self.assertEqual(self.option()["state"], "blocked")
        option["constraints"] = []
        self.assertEqual(self.option()["state"], "blocked")

    def test_a_resolved_gap_needs_its_assessment(self) -> None:
        self.record["options"][0]["gaps"][0]["state"] = "resolved"
        self.assertEqual(self.codes(), {"OPL-107"})

    def test_wrong_records_are_refused(self) -> None:
        def event_loss(r: dict) -> None:
            r["events"][0]["loss"] = r["events"][2]["loss"]

        def repeat(r: dict) -> None:
            r["events"][0]["estimate"]["outcomes"].append({"evidence": "urn:example:visit:1", "occurred": "no"})

        cases = {
            "OPL-101": lambda r: r.update(executionAuthorized=True),
            "OPL-102": lambda r: r["options"][0]["events"].append("nothing"),
            "OPL-103": lambda r: r["events"][2]["estimate"].update(high="1.5"),
            "OPL-104": event_loss,
            "OPL-105": repeat,
        }
        original = self.record
        for code, change in cases.items():
            self.record = copy.deepcopy(original)
            change(self.record)
            self.assertEqual(self.codes(), {code})
        self.record = copy.deepcopy(original)
        self.record["events"][2]["estimate"].update(low="0.3")
        self.assertEqual(self.codes(), {"OPL-103"})

    def test_a_change_needs_the_next_revision(self) -> None:
        new = copy.deepcopy(self.record)
        new["options"] = []
        with self.assertRaisesRegex(ValueError, "OPL-007"):
            check_successor(self.record, new, "riskId", validate)
        new["revision"] = 2
        check_successor(self.record, new, "riskId", validate)

    def test_the_command_gives_the_same_answer(self) -> None:
        run = subprocess.run([sys.executable, str(ROOT / "standard/risk_check.py"), str(EXAMPLE)], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(run.stdout), summarize(self.record))


if __name__ == "__main__":
    unittest.main()
